"""
FeedrStream Backend — All-in-one FastAPI server.
Replaces both Next.js API routes and the original FastAPI backend.

Routes:
  - /api/channels          GET, POST
  - /api/channels/{id}     DELETE
  - /api/channels/import   POST
  - /api/videos            GET
  - /api/videos/{id}       GET, PATCH
  - /api/videos/sync       POST
  - /api/stream            GET (format: dash, json, best, hls-hevc)
  - /api/stream/mp4        GET (fragmented MP4 remux, auto-redirects iOS to HLS)
  - /api/stream/live/{id}/{file}  GET (HEVC HLS for iOS/Apple TV)
  - /api/proxy             GET, OPTIONS
  - /api/player/video      GET
  - /api/player/meta       GET
  - /api/player/thumb      GET
  - /api/player/subtitle   GET
  - /api/player/sb         GET
  - /api/m3u               GET
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
import time
from urllib.parse import quote, urlencode

import httpx
import yt_dlp
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# App — lifespan handles startup + graceful shutdown
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle for the FastAPI app."""
    # --- Startup ---
    _ensure_db()
    cleanup_task = asyncio.create_task(_cleanup_stale_hls_processes())
    logger.info("FeedrStream started")

    yield

    # --- Shutdown (triggered by SIGTERM / Ctrl+C) ---
    logger.info("Shutting down — cleaning up HLS processes...")
    cleanup_task.cancel()
    for video_id, (process, _) in _active_hls_streams.items():
        try:
            process.kill()
            logger.info("Killed HLS process for %s", video_id)
        except Exception:
            pass
        stream_dir = f"/tmp/feedrstream_hls/{video_id}"
        if os.path.exists(stream_dir):
            try:
                shutil.rmtree(stream_dir)
            except Exception:
                pass
        log_path = f"/tmp/ffmpeg_hls_{video_id}.log"
        if os.path.exists(log_path):
            try:
                os.remove(log_path)
            except Exception:
                pass
    _active_hls_streams.clear()
    logger.info("Shutdown complete")

app = FastAPI(title="FeedrStream", lifespan=lifespan)

app.add_middleware(
    GZipMiddleware,
    minimum_size=1000,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Structured JSON logging + error tracking
# ---------------------------------------------------------------------------

class _JSONFormatter(logging.Formatter):
    """Outputs log records as single-line JSON for structured log aggregation."""
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info and record.exc_info[1]:
            entry["exception"] = str(record.exc_info[1])
        return json.dumps(entry, ensure_ascii=False)

# Recent errors ring buffer (last 50 errors/warnings for /api/errors)
_error_buffer: list[dict] = []
_ERROR_BUFFER_MAX = 50

class _ErrorBufferHandler(logging.Handler):
    """Captures WARNING+ log records into an in-memory ring buffer."""
    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.WARNING:
            entry = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": record.levelname,
                "message": record.getMessage(),
            }
            if record.exc_info and record.exc_info[1]:
                entry["exception"] = str(record.exc_info[1])
            _error_buffer.append(entry)
            # Trim to max size
            while len(_error_buffer) > _ERROR_BUFFER_MAX:
                _error_buffer.pop(0)

# Configure root logger
_handler = logging.StreamHandler()
_handler.setFormatter(_JSONFormatter())
logging.root.handlers = [_handler, _ErrorBufferHandler()]
logging.root.setLevel(logging.INFO)
logger = logging.getLogger("feedrstream")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DATABASE_PATH = os.environ.get("DATABASE_PATH", "/app/data/feedrstream.db")
PLAYER_URL = os.environ.get("PLAYER_URL", "http://localhost:5000")
FEEDRSTREAM_BASE_URL = os.environ.get("FEEDRSTREAM_BASE_URL", "")

# Configurable cleanup / sync thresholds (days)
CLEANUP_WATCHED_DAYS = int(os.environ.get("CLEANUP_WATCHED_DAYS", "3"))
CLEANUP_OLD_DAYS = int(os.environ.get("CLEANUP_OLD_DAYS", "90"))
SYNC_WINDOW_DAYS = int(os.environ.get("SYNC_WINDOW_DAYS", "14"))

# ---------------------------------------------------------------------------
# yt-dlp health tracking & resilience
# ---------------------------------------------------------------------------

_app_start_time = time.time()

# Health tracking state
_ytdlp_version: str = "unknown"
_ytdlp_last_success: float = 0.0
_ytdlp_last_error: str = ""
_ytdlp_last_error_time: float = 0.0
_ytdlp_consecutive_failures: int = 0

# Fallback format chains — progressively simpler selectors
_FORMAT_FALLBACKS_DEFAULT = [
    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
    "bestvideo+bestaudio/best",
    "best",
]
_FORMAT_FALLBACKS_APPLE = [
    "bestvideo[ext=mp4][vcodec^=hvc1]+bestaudio[ext=m4a]/bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/best[ext=mp4]",
    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]",
    "best",
]


def _get_ytdlp_version() -> str:
    """Get installed yt-dlp version string."""
    try:
        result = subprocess.run(
            ["yt-dlp", "--version"], capture_output=True, text=True, timeout=10
        )
        return result.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _resolve_stream(video_id: str, format_selector: str, *, fallbacks: list[str] | None = None) -> dict:
    """
    Resolve stream URLs via yt-dlp with retry + format fallback.

    Returns the yt-dlp info dict on success.
    Raises HTTPException on final failure.

    Strategy:
      1. Try the preferred format_selector up to 2 times (with 1s delay on retry)
      2. If that fails, try each fallback format once
      3. Track health metrics for /api/health
    """
    global _ytdlp_last_success, _ytdlp_last_error, _ytdlp_last_error_time, _ytdlp_consecutive_failures

    url = f"https://www.youtube.com/watch?v={video_id}"
    base_opts: dict[str, Any] = {
        "simulate": True,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }

    # Build attempt list: primary format x2, then fallbacks x1
    attempts: list[tuple[str, str]] = [
        (format_selector, "primary"),
        (format_selector, "retry"),
    ]
    if fallbacks:
        for fb in fallbacks:
            if fb != format_selector:
                attempts.append((fb, "fallback"))

    last_error: Exception | None = None

    for i, (fmt, attempt_type) in enumerate(attempts):
        if i > 0:
            # Wait before retrying (1s for retry, 0.5s for fallback)
            time.sleep(1.0 if attempt_type == "retry" else 0.5)

        try:
            opts = {**base_opts, "format": fmt}
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)

            # Success — update health metrics
            _ytdlp_last_success = time.time()
            _ytdlp_consecutive_failures = 0
            if attempt_type != "primary":
                logger.info(
                    "yt-dlp resolved %s on %s (format: %s)",
                    video_id, attempt_type, fmt[:60],
                )
            return info

        except yt_dlp.utils.DownloadError as e:
            last_error = e
            error_str = str(e)

            # Video genuinely not available — don't retry
            if any(msg in error_str.lower() for msg in [
                "video unavailable", "private video", "removed",
                "this video is not available", "sign in to confirm your age",
            ]):
                _ytdlp_last_error = error_str[:200]
                _ytdlp_last_error_time = time.time()
                logger.warning("Video %s not available: %s", video_id, error_str[:100])
                raise HTTPException(404, "Video not available")

            # yt-dlp extraction error — may be transient, try next
            logger.warning(
                "yt-dlp %s failed for %s (format: %s): %s",
                attempt_type, video_id, fmt[:40], error_str[:100],
            )

        except Exception as e:
            last_error = e
            logger.warning(
                "yt-dlp %s unexpected error for %s: %s",
                attempt_type, video_id, str(e)[:100],
            )

    # All attempts exhausted
    _ytdlp_consecutive_failures += 1
    _ytdlp_last_error = str(last_error)[:200] if last_error else "unknown"
    _ytdlp_last_error_time = time.time()
    logger.error(
        "yt-dlp ALL attempts failed for %s (%d consecutive failures): %s",
        video_id, _ytdlp_consecutive_failures, _ytdlp_last_error[:100],
    )
    raise HTTPException(502, "Failed to resolve stream — YouTube may have changed its API")


def _extract_stream_urls(info: dict) -> dict[str, str]:
    """Extract video/audio URLs from yt-dlp info dict. Returns {video, audio?}."""
    fmts = info.get("requested_formats")
    if fmts and len(fmts) >= 2:
        return {"video": fmts[0]["url"], "audio": fmts[1]["url"]}
    elif fmts and len(fmts) == 1:
        return {"video": fmts[0]["url"]}
    else:
        single = info.get("url")
        if not single:
            raise HTTPException(404, "No stream found in resolved info")
        return {"video": single}


def _extract_format_meta(info: dict) -> dict[str, Any]:
    """Extract codec/quality metadata from yt-dlp info dict."""
    fmts = info.get("requested_formats")
    if fmts and len(fmts) >= 2:
        return {
            "vcodec": fmts[0].get("vcodec", "?"),
            "acodec": fmts[1].get("acodec", "?"),
            "height": fmts[0].get("height"),
            "width": fmts[0].get("width"),
        }
    elif fmts and len(fmts) == 1:
        return {
            "vcodec": fmts[0].get("vcodec", "?"),
            "height": fmts[0].get("height"),
        }
    return {
        "vcodec": info.get("vcodec", "?"),
        "height": info.get("height"),
    }


@app.get("/api/health")
def health_check():
    """Health check endpoint — shows yt-dlp status and system health."""
    global _ytdlp_version
    now = time.time()

    # Lazy-load version on first call
    if _ytdlp_version == "unknown":
        _ytdlp_version = _get_ytdlp_version()

    # Human-readable time deltas
    def _ago(ts: float) -> str:
        if ts == 0:
            return "never"
        delta = int(now - ts)
        if delta < 60:
            return f"{delta}s ago"
        if delta < 3600:
            return f"{delta // 60}m ago"
        if delta < 86400:
            return f"{delta // 3600}h {(delta % 3600) // 60}m ago"
        return f"{delta // 86400}d ago"

    uptime_s = int(now - _app_start_time)
    uptime_str = f"{uptime_s // 86400}d {(uptime_s % 86400) // 3600}h {(uptime_s % 3600) // 60}m"

    status = "degraded" if _ytdlp_consecutive_failures >= 3 else "ok"

    result = {
        "status": status,
        "uptime": uptime_str,
        "ytdlp_version": _ytdlp_version,
        "ytdlp_last_success": _ago(_ytdlp_last_success),
        "ytdlp_consecutive_failures": _ytdlp_consecutive_failures,
        "active_hls_streams": len(_active_hls_streams),
    }

    if _ytdlp_last_error and _ytdlp_consecutive_failures > 0:
        result["ytdlp_last_error"] = _ytdlp_last_error[:200]
        result["ytdlp_last_error_time"] = _ago(_ytdlp_last_error_time)

    return result


@app.get("/api/errors")
def get_recent_errors(limit: int = 20):
    """Returns recent errors/warnings for frontend notifications."""
    limit = min(limit, _ERROR_BUFFER_MAX)
    return {
        "errors": list(reversed(_error_buffer[-limit:])),
        "total": len(_error_buffer),
    }


# ---------------------------------------------------------------------------
# Database helpers  (plain sqlite3 — replaces Prisma)
# ---------------------------------------------------------------------------

def _ensure_db():
    """Create tables if they don't exist."""
    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)
    with _db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS Channel (
                id           TEXT PRIMARY KEY,
                name         TEXT NOT NULL,
                thumbnailUrl TEXT,
                addedAt      TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS Video (
                id            TEXT PRIMARY KEY,
                channelId     TEXT NOT NULL REFERENCES Channel(id) ON DELETE CASCADE,
                title         TEXT NOT NULL,
                publishedAt   TEXT NOT NULL,
                thumbnailUrl  TEXT,
                isWatched     INTEGER NOT NULL DEFAULT 0,
                watchedAt     TEXT,
                watchProgress INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS StreamCache (
                id        TEXT PRIMARY KEY REFERENCES Video(id) ON DELETE CASCADE,
                url       TEXT NOT NULL,
                createdAt TEXT NOT NULL DEFAULT (datetime('now')),
                expiresAt TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_video_channelId ON Video(channelId);
            CREATE INDEX IF NOT EXISTS idx_video_publishedAt ON Video(publishedAt DESC);
            CREATE INDEX IF NOT EXISTS idx_video_isWatched ON Video(isWatched);
            CREATE INDEX IF NOT EXISTS idx_video_channel_published ON Video(channelId, publishedAt DESC);
            CREATE INDEX IF NOT EXISTS idx_video_watched_published ON Video(isWatched, publishedAt DESC);
        """)

@contextmanager
def _db():
    conn = sqlite3.connect(DATABASE_PATH, timeout=10)  # 10s busy_timeout
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def _validate_video_id(video_id: str) -> str:
    """Validate and return a YouTube video ID (exactly 11 chars, alphanumeric + - _)."""
    if not re.fullmatch(r'[a-zA-Z0-9_-]{11}', video_id):
        raise HTTPException(400, "Invalid video ID format")
    return video_id



async def _cleanup_stale_hls_processes():
    """Background task that periodically cleans up stale HLS processes and temp files."""
    while True:
        await asyncio.sleep(HLS_CLEANUP_INTERVAL)
        now = time.time()
        stale_ids = []
        
        for video_id, (process, started_at) in list(_active_hls_streams.items()):
            age = now - started_at
            # Kill processes that are too old or already dead
            if process.poll() is not None:
                logger.info("Removing dead HLS process for %s", video_id)
                stale_ids.append(video_id)
            elif age > HLS_MAX_LIFETIME_SECONDS:
                logger.warning("Killing stale HLS process for %s (age: %.0fs)", video_id, age)
                try:
                    process.kill()
                except Exception:
                    pass
                stale_ids.append(video_id)
        
        for video_id in stale_ids:
            _active_hls_streams.pop(video_id, None)
            # Clean up temp directory
            stream_dir = f"/tmp/feedrstream_hls/{video_id}"
            if os.path.exists(stream_dir):
                try:
                    shutil.rmtree(stream_dir)
                    logger.info("Cleaned up HLS temp dir for %s", video_id)
                except Exception:
                    pass
            # Clean up log file
            log_path = f"/tmp/ffmpeg_hls_{video_id}.log"
            if os.path.exists(log_path):
                try:
                    os.remove(log_path)
                except Exception:
                    pass
        
        if stale_ids:
            logger.info("Cleaned up %d stale HLS processes, %d active remain", 
                       len(stale_ids), len(_active_hls_streams))

# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def _sanitize_filename(name: str) -> str:
    return re.sub(r'[/\\?%*:|"<>]', "-", name).strip()

def _escape_xml(s: str) -> str:
    if not s:
        return ""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&apos;").replace('"', "&quot;")

# ---------------------------------------------------------------------------
# YouTube RSS helpers  (replaces src/lib/youtube-rss.ts)
# ---------------------------------------------------------------------------

async def _fetch_channel_videos(channel_id: str, channel_name: str | None = None) -> list[dict]:
    """Fetch recent videos via YouTube RSS feed."""
    # Use UULF prefix to get only regular videos (no Shorts/Lives)
    if channel_id.startswith("UC"):
        playlist_id = f"UULF{channel_id[2:]}"
        feed_url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={playlist_id}"
    elif channel_id.startswith("UU") or channel_id.startswith("PL"):
        feed_url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={channel_id}"
    else:
        feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(feed_url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            })
            r.raise_for_status()

        root = ET.fromstring(r.text)
        ns = {
            "atom": "http://www.w3.org/2005/Atom",
            "yt": "http://www.youtube.com/xml/schemas/2015",
            "media": "http://search.yahoo.com/mrss/",
        }

        fourteen_days_ago = datetime.now(timezone.utc) - timedelta(days=SYNC_WINDOW_DAYS)
        videos: list[dict] = []

        for entry in root.findall("atom:entry", ns):
            vid_id_el = entry.find("yt:videoId", ns)
            if vid_id_el is None:
                continue
            vid_id = vid_id_el.text or ""

            title_el = entry.find("atom:title", ns)
            title = title_el.text if title_el is not None else ""

            pub_el = entry.find("atom:published", ns)
            published = pub_el.text if pub_el is not None else ""

            media_group = entry.find("media:group", ns)
            thumb_url = ""
            thumb_w = thumb_h = 0
            description = ""
            if media_group is not None:
                thumb_el = media_group.find("media:thumbnail", ns)
                if thumb_el is not None:
                    thumb_url = thumb_el.get("url", "")
                    thumb_w = int(thumb_el.get("width", "0") or "0")
                    thumb_h = int(thumb_el.get("height", "0") or "0")
                desc_el = media_group.find("media:description", ns)
                if desc_el is not None and desc_el.text:
                    description = desc_el.text

            # Filter Shorts
            is_shorts = "#Shorts" in title or "SHORTS" in title.upper()
            is_vertical = thumb_w > 0 and thumb_h > 0 and thumb_h >= thumb_w
            if is_shorts or is_vertical or "vertical" in thumb_url:
                continue

            # Filter old
            try:
                pub_dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
                if pub_dt < fourteen_days_ago:
                    continue
            except Exception:
                pass

            videos.append({
                "id": vid_id,
                "title": title,
                "publishedAt": published,
                "thumbnailUrl": thumb_url,
                "description": description,
            })

        return videos

    except Exception as e:
        logger.error("Error fetching RSS for %s: %s", channel_id, e)
        return []

# ---------------------------------------------------------------------------
# Takeout parser helpers  (replaces src/lib/takeout-parser.ts)
# ---------------------------------------------------------------------------

def _parse_takeout_csv(content: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(content))
    results = []
    for row in reader:
        ch_id = row.get("Channel Id") or row.get("Channel ID") or row.get("Kanavatunnus") or ""
        ch_name = row.get("Channel Title") or row.get("Channel Name") or row.get("Kanavan nimi") or ""
        if ch_id and ch_name:
            results.append({"id": ch_id.strip(), "name": ch_name.strip()})
    return results

def _parse_takeout_json(content: str) -> list[dict]:
    data = json.loads(content)
    if not isinstance(data, list):
        raise ValueError("Expected JSON array")
    results = []
    for item in data:
        snippet = item.get("snippet", {})
        ch_id = snippet.get("resourceId", {}).get("channelId", "")
        ch_name = snippet.get("title", "")
        if ch_id and ch_name:
            results.append({"id": ch_id, "name": ch_name})
    return results

# ===================================================================
#  API ROUTES — Channels
# ===================================================================

@app.get("/api/channels")
def list_channels():
    with _db() as conn:
        rows = conn.execute("SELECT * FROM Channel ORDER BY addedAt DESC").fetchall()
    return [dict(r) for r in rows]

async def _resolve_channel_handle(handle: str) -> tuple[str, str] | None:
    """
    Resolve a YouTube @handle or full URL to (channel_id, channel_name).
    Fetches the channel page and extracts the UC-prefixed channel ID from HTML.
    Returns None if resolution fails.
    """
    handle = handle.strip().rstrip("/")
    # Normalize to full URL
    if handle.startswith("http"):
        url = handle
    elif handle.startswith("@"):
        url = f"https://www.youtube.com/{handle}"
    else:
        url = f"https://www.youtube.com/@{handle}"

    try:
        # SOCS=CAI bypasses YouTube's EU GDPR consent page
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            r = await client.get(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            }, cookies={"SOCS": "CAI"})
        html = r.text

        # Try to find externalId / channelId in the page data
        for pattern in [
            r'"externalId"\s*:\s*"(UC[^"]{20,})"',
            r'"browseId"\s*:\s*"(UC[^"]{20,})"',
            r'feeds/videos\.xml\?channel_id=(UC[A-Za-z0-9_-]+)',
        ]:
            m = re.search(pattern, html)
            if m:
                channel_id = m.group(1)
                # og:title is the most reliable source for the channel name
                name_match = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
                name = name_match.group(1) if name_match else handle.lstrip("@")
                return channel_id, name
    except Exception as e:
        logger.warning("Handle resolution failed for %s: %s", handle, e)
    return None


@app.post("/api/channels", status_code=201)
async def create_channel(body: dict):
    ch_id = body.get("id", "").strip()
    name = body.get("name", "").strip()
    thumb = body.get("thumbnailUrl")

    # Resolve @handle or youtube.com URL to a UC channel ID
    if ch_id.startswith("@") or ch_id.startswith("http") or "youtube.com" in ch_id:
        resolved = await _resolve_channel_handle(ch_id)
        if not resolved:
            raise HTTPException(400, f"Could not resolve channel handle: {ch_id}")
        ch_id, resolved_name = resolved
        if not name:
            name = resolved_name

    if not ch_id or not name:
        raise HTTPException(400, "ID and Name are required")
    with _db() as conn:
        conn.execute(
            "INSERT INTO Channel (id, name, thumbnailUrl) VALUES (?, ?, ?)",
            (ch_id, name, thumb),
        )
    return {"id": ch_id, "name": name, "thumbnailUrl": thumb}

@app.delete("/api/channels/{channel_id}")
def delete_channel(channel_id: str):
    with _db() as conn:
        cur = conn.execute("DELETE FROM Channel WHERE id = ?", (channel_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "Channel not found")
    return {"id": channel_id, "deleted": True}

@app.post("/api/channels/import")
def import_channels(body: dict):
    content = body.get("content", "")
    type_ = body.get("type", "")
    if not content or not type_:
        raise HTTPException(400, "Content and Type are required")

    if type_ == "csv":
        channels = _parse_takeout_csv(content)
    elif type_ == "json":
        channels = _parse_takeout_json(content)
    else:
        raise HTTPException(400, "Invalid type. Must be csv or json")

    imported = 0
    with _db() as conn:
        for ch in channels:
            try:
                conn.execute(
                    """INSERT INTO Channel (id, name) VALUES (?, ?)
                       ON CONFLICT(id) DO UPDATE SET name = excluded.name""",
                    (ch["id"], ch["name"]),
                )
                imported += 1
            except Exception as e:
                logger.error("Upsert channel %s failed: %s", ch["id"], e)
    return {"count": imported}

# ===================================================================
#  API ROUTES — Videos
# ===================================================================

@app.get("/api/videos")
def list_videos(
    channel: str = "",
    watched: str = "",
    limit: int = Query(default=48, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    clauses = []
    params: list[Any] = []

    if channel:
        clauses.append("v.channelId = ?")
        params.append(channel)
    if watched == "true":
        clauses.append("v.isWatched = 1")
    elif watched == "false":
        clauses.append("v.isWatched = 0")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with _db() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM Video v {where}", params
        ).fetchone()[0]

        sql = f"""
            SELECT v.*, c.name AS channel_name, c.thumbnailUrl AS channel_thumb
            FROM Video v
            JOIN Channel c ON v.channelId = c.id
            {where}
            ORDER BY v.publishedAt DESC
            LIMIT ? OFFSET ?
        """
        rows = conn.execute(sql, params + [limit, offset]).fetchall()

    results = []
    for r in rows:
        d = dict(r)
        d["isWatched"] = bool(d["isWatched"])
        d["channel"] = {"id": d.pop("channelId"), "name": d.pop("channel_name"), "thumbnailUrl": d.pop("channel_thumb")}
        d["channelId"] = d["channel"]["id"]
        results.append(d)
    return {"videos": results, "total": total, "limit": limit, "offset": offset}

# IMPORTANT: specific paths before {video_id} wildcard
@app.post("/api/videos/sync")
async def sync_videos():
    with _db() as conn:
        channels = conn.execute("SELECT * FROM Channel").fetchall()
    channels = [dict(c) for c in channels]

    if not channels:
        return {"synced": 0, "errors": 0, "channels": 0, "deleted": 0}

    total_synced = 0
    total_errors = 0

    for i, ch in enumerate(channels):
        # Rate limit: wait 1s between channels to avoid YouTube IP blocks
        if i > 0:
            await asyncio.sleep(1)

        try:
            videos = await _fetch_channel_videos(ch["id"], ch["name"])
            if videos:
                with _db() as conn:
                    conn.executemany(
                        """INSERT INTO Video (id, channelId, title, publishedAt, thumbnailUrl, isWatched, watchProgress)
                           VALUES (?, ?, ?, ?, ?, 0, 0)
                           ON CONFLICT(id) DO UPDATE SET title = excluded.title, thumbnailUrl = excluded.thumbnailUrl""",
                        [(v["id"], ch["id"], v["title"], v["publishedAt"], v["thumbnailUrl"]) for v in videos],
                    )
                    total_synced += len(videos)
        except Exception as e:
            total_errors += 1
            logger.error("Channel sync %s failed: %s", ch["id"], e)

    # Cleanup old / watched videos
    watched_cutoff = (datetime.now(timezone.utc) - timedelta(days=CLEANUP_WATCHED_DAYS)).isoformat()
    old_cutoff = (datetime.now(timezone.utc) - timedelta(days=CLEANUP_OLD_DAYS)).isoformat()

    total_deleted = 0
    with _db() as conn:
        rows = conn.execute(
            """SELECT v.*, c.name AS channel_name FROM Video v
               JOIN Channel c ON v.channelId = c.id
               WHERE (v.isWatched = 1 AND v.watchedAt < ?)
                  OR v.publishedAt < ?""",
            (watched_cutoff, old_cutoff),
        ).fetchall()
        for r in rows:
            try:
                conn.execute("DELETE FROM Video WHERE id = ?", (r["id"],))
                total_deleted += 1
            except Exception as e:
                logger.error("Delete video %s: %s", r["id"], e)

    return {
        "synced": total_synced,
        "errors": total_errors,
        "channels": len(channels),
        "deleted": total_deleted,
    }

@app.get("/api/videos/{video_id}")
def get_video(video_id: str):
    with _db() as conn:
        row = conn.execute(
            """SELECT v.*, c.name AS channel_name, c.thumbnailUrl AS channel_thumb
               FROM Video v JOIN Channel c ON v.channelId = c.id
               WHERE v.id = ?""",
            (video_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Video not found")
    d = dict(row)
    d["isWatched"] = bool(d["isWatched"])
    d["channel"] = {"id": d.pop("channelId"), "name": d.pop("channel_name"), "thumbnailUrl": d.pop("channel_thumb")}
    d["channelId"] = d["channel"]["id"]
    return d

@app.patch("/api/videos/{video_id}")
def update_video(video_id: str, body: dict):
    sets = []
    params: list[Any] = []

    if "isWatched" in body and isinstance(body["isWatched"], bool):
        sets.append("isWatched = ?")
        params.append(1 if body["isWatched"] else 0)
        sets.append("watchedAt = ?")
        params.append(datetime.now(timezone.utc).isoformat() if body["isWatched"] else None)

    if "watchProgress" in body and isinstance(body["watchProgress"], (int, float)) and body["watchProgress"] >= 0:
        sets.append("watchProgress = ?")
        params.append(int(body["watchProgress"]))

    if not sets:
        raise HTTPException(400, "No valid fields to update")

    params.append(video_id)
    with _db() as conn:
        conn.execute(f"UPDATE Video SET {', '.join(sets)} WHERE id = ?", params)
        row = conn.execute(
            """SELECT v.*, c.name AS channel_name, c.thumbnailUrl AS channel_thumb
               FROM Video v JOIN Channel c ON v.channelId = c.id
               WHERE v.id = ?""",
            (video_id,),
        ).fetchone()

    if not row:
        raise HTTPException(404, "Video not found")

    d = dict(row)
    d["isWatched"] = bool(d["isWatched"])
    d["channel"] = {"id": d.pop("channelId"), "name": d.pop("channel_name"), "thumbnailUrl": d.pop("channel_thumb")}
    d["channelId"] = d["channel"]["id"]

    return d

# ===================================================================
#  API ROUTES — Stream (yt-dlp)
# ===================================================================

@app.get("/api/stream")
async def stream_video(request: Request, v: str = Query(..., alias="v", min_length=11, max_length=11), format: str = "dash"):
    """
    Resolves the best available streams for a YouTube video.
    
    Formats:
      - dash: DASH manifest or best MP4
      - json: Proxied stream URLs for dual-player frontend
      - hls-hevc: On-the-fly HEVC transcoded HLS for iOS/Apple TV (redirects to /api/stream/live/)
      - best: Best single stream URL
    """
    video_id = _validate_video_id(v)
    
    # --- Detect Apple devices from User-Agent ---
    ua_header = request.headers.get("user-agent", "")
    is_iphone = "iPhone" in ua_header
    is_ipad_legacy = "iPad" in ua_header
    is_appletv = "AppleTV" in ua_header
    is_safari = "Safari" in ua_header and "Chrome" not in ua_header and "Edg" not in ua_header
    is_ios = is_iphone or is_ipad_legacy
    is_apple_device = is_ios or is_appletv or is_safari
    
    # Support Apple HLS HEVC format — redirect to live transcoder
    if format == "hls-hevc":
        return RedirectResponse(url=f"/api/stream/live/{video_id}/playlist.m3u8")
    
    # *** CRITICAL: Apple devices requesting JSON → return HLS URL instead ***
    # Safari cannot play dual-stream (separate video+audio), it needs HLS
    if format == "json" and is_apple_device:
        logger.info("Apple device detected for %s, returning HLS URL", video_id)
        return {
            "useHLS": True,
            "hlsUrl": f"/api/stream/live/{video_id}/playlist.m3u8",
            "video": f"/api/stream/live/{video_id}/playlist.m3u8",  # Fallback for old frontend
        }
    
    if format not in ("dash", "best", "json"):
        raise HTTPException(400, "Invalid format requested.")

    # Select format based on device capability
    if is_apple_device:
        # Apple devices: MUST use H.264 or HEVC - no AV1 support
        yt_format_selector = (
            "bestvideo[ext=mp4][vcodec^=hvc1]+bestaudio[ext=m4a]/"
            "bestvideo[ext=mp4][vcodec^=hev1]+bestaudio[ext=m4a]/"
            "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/"
            "best[ext=mp4][vcodec^=avc1]/best[ext=mp4]"
        )
    else:
        yt_format_selector = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best"

    # Determine fallback chain based on device type
    fallbacks = _FORMAT_FALLBACKS_APPLE if is_apple_device else _FORMAT_FALLBACKS_DEFAULT
    fmt_to_resolve = "best" if format == "best" else yt_format_selector

    try:
        # JSON format: return proxied stream URLs + codec/quality metadata
        # The frontend dual-stream player uses these to load video+audio via
        # our /api/proxy (CORS bypass) and play them natively in <video>+<audio>.
        if format == "json":
            # Use device-specific cache key to separate Apple vs non-Apple
            cache_suffix = "apple" if is_apple_device else "default"
            cache_key = f"{video_id}:json:{cache_suffix}"
            cached = _stream_json_cache.get(cache_key)
            if cached and cached["expires"] > time.time():
                return cached["data"]

            info = _resolve_stream(video_id, fmt_to_resolve, fallbacks=fallbacks)
            urls = _extract_stream_urls(info)
            meta = _extract_format_meta(info)

            result = {
                "video": f"/api/proxy?url={quote(urls['video'], safe='')}",
                **{k: v for k, v in meta.items() if v is not None},
            }
            if "audio" in urls:
                result["audio"] = f"/api/proxy?url={quote(urls['audio'], safe='')}"

            logger.info(
                "Stream JSON %s: %sp %s + %s",
                video_id,
                result.get("height", "?"),
                result.get("vcodec", "?"),
                result.get("acodec", "?"),
            )
            _stream_json_cache[cache_key] = {"data": result, "expires": time.time() + 5 * 3600}
            return result

        # DASH / best format
        info = _resolve_stream(video_id, fmt_to_resolve, fallbacks=fallbacks)

        manifest_url = info.get("manifest_url")
        if manifest_url:
            async with httpx.AsyncClient() as client:
                resp = await client.get(manifest_url)
                ct = "application/vnd.apple.mpegurl" if format == "hls" else "application/dash+xml"
                return Response(content=resp.text, media_type=ct)

        stream_url = info.get("url")
        if stream_url:
            return RedirectResponse(url=stream_url)

        raise HTTPException(404, "No suitable stream found.")

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error for %s: %s", video_id, e)
        raise HTTPException(500, "Internal server error")

# ===================================================================
#  API ROUTES — Universal 4K MP4 stream (ffmpeg remux, no re-encoding)
# ===================================================================

# Cache for format=json responses (key = "video_id:json" -> {data, expires})
_stream_json_cache: dict[str, dict[str, Any]] = {}

# Cache resolved stream URLs  (key = "video_id:codec_pref" -> ({urls}, expiry))
_mp4_url_cache: dict[str, tuple[dict[str, str], float]] = {}

@app.get("/api/stream/mp4")
async def stream_mp4(request: Request, v: str = Query(..., min_length=11, max_length=11)):
    """
    Universal 4K MP4 streaming endpoint.
    Resolves best video + audio via yt-dlp and remuxes on-the-fly with ffmpeg
    into fragmented MP4.  No re‑encoding — just container change.

    Codec selection:
      - iOS/Safari (without explicit codec param) → redirects to HLS HEVC for native playback
      - iOS/Safari with codec=h264 → best H.264 in fragmented MP4
      - All others → best MP4 video (may be AV1) + best M4A audio
    """
    video_id = _validate_video_id(v)

    # Codec preference can be forced via query param (used by frontend fallback)
    codec_param = request.query_params.get("codec", "")

    # --- Detect iOS / Safari / Apple devices ---
    # NOTE: iPadOS 13+ no longer sends "iPad" in User-Agent (reports as Mac)
    # We detect Apple ecosystem via Safari without Chrome
    ua_header = request.headers.get("user-agent", "")
    is_iphone = "iPhone" in ua_header
    is_ipad_legacy = "iPad" in ua_header  # iOS 12 and earlier
    is_appletv = "AppleTV" in ua_header
    # Safari on Mac/iPad (iPadOS 13+) - "Safari" present but not "Chrome"
    is_safari = "Safari" in ua_header and "Chrome" not in ua_header and "Edg" not in ua_header
    # Combined iOS detection
    is_ios = is_iphone or is_ipad_legacy
    # All Apple devices that can't play AV1 natively via HTML5 video
    is_apple_device = is_ios or is_appletv or is_safari

    # Log User-Agent for debugging
    logger.debug("MP4 stream request UA: %s | is_apple=%s is_ios=%s", ua_header[:80], is_apple_device, is_ios)

    # Redirect iPhone/legacy iPad/Apple TV to HLS HEVC for native hardware-accelerated playback
    # Unless user explicitly requested a specific codec (frontend fallback)
    if (is_ios or is_appletv) and not codec_param:
        logger.info("Redirecting iOS/Apple TV device to HLS HEVC for %s", video_id)
        return RedirectResponse(url=f"/api/stream/live/{video_id}/playlist.m3u8")

    if codec_param == "h264":
        # Explicit H.264 request (frontend fallback for old devices)
        codec_pref = "h264"
        yt_format = "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/best[ext=mp4][vcodec^=avc1]"
        needs_transcode = False
    elif is_apple_device:
        # Safari/Mac/iPad/AppleTV: get BEST quality (VP9/AV1) and transcode to HEVC
        # YouTube doesn't offer HEVC, so we download VP9/AV1 4K and transcode
        codec_pref = "apple_4k"
        yt_format = "bestvideo+bestaudio/best"  # Get absolute best (VP9 4K, AV1 4K, etc.)
        needs_transcode = True  # FFmpeg will transcode VP9/AV1 → HEVC
    else:
        codec_pref = "default"
        yt_format = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
        needs_transcode = False

    cache_key = f"{video_id}:{codec_pref}"

    # --- Resolve stream URLs (cached for 5 h) ---
    cached = _mp4_url_cache.get(cache_key)
    if cached and cached[1] > time.time():
        urls = cached[0]
    else:
        fallbacks = _FORMAT_FALLBACKS_APPLE if is_apple_device else _FORMAT_FALLBACKS_DEFAULT
        info = _resolve_stream(video_id, yt_format, fallbacks=fallbacks)
        urls = _extract_stream_urls(info)
        meta = _extract_format_meta(info)
        logger.info("Resolved %s (%s): %sp %s", video_id, codec_pref, meta.get('height', '?'), meta.get('vcodec', '?'))
        _mp4_url_cache[cache_key] = (urls, time.time() + 5 * 3600)

    video_url = urls["video"]
    audio_url = urls.get("audio")

    # --- Build ffmpeg command: remux to fragmented MP4 (no re-encoding) ---
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
    referer = "https://www.youtube.com/"

    cmd = [
        "ffmpeg",
        "-hide_banner", "-loglevel", "error",
        "-headers", f"Referer: {referer}\r\nUser-Agent: {ua}\r\n",
        "-i", video_url,
    ]
    if audio_url:
        cmd += [
            "-headers", f"Referer: {referer}\r\nUser-Agent: {ua}\r\n",
            "-i", audio_url,
        ]
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        cmd += ["-map", "0"]

    if needs_transcode:
        # Apple devices: transcode VP9/AV1 → HEVC (hvc1 tag for Apple compatibility)
        cmd += [
            "-c:v", "libx265",
            "-tag:v", "hvc1",
            "-preset", "fast",
            "-crf", "23",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "frag_keyframe+empty_moov+default_base_moof",
            "-f", "mp4",
            "pipe:1",
        ]
        logger.info("Transcoding %s to HEVC for Apple device", video_id)
    else:
        # Non-Apple: just remux (no re-encoding)
        cmd += [
            "-c", "copy",
            "-movflags", "frag_keyframe+empty_moov+default_base_moof",
            "-f", "mp4",
            "pipe:1",
        ]

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        async def stream_body():
            assert process.stdout
            while True:
                chunk = await process.stdout.read(65536)
                if not chunk:
                    break
                yield chunk
            await process.wait()

        return StreamingResponse(
            stream_body(),
            status_code=200,
            headers={
                "Content-Type": "video/mp4",
                "Cache-Control": "public, max-age=3600",
                "Access-Control-Allow-Origin": "*",
            },
        )
    except Exception as e:
        logger.error("MP4 remux error: %s", e)
        raise HTTPException(502, "Failed to stream MP4")

# ===================================================================
#  API ROUTES — HLS HEVC Live Transcoding for iOS/Apple TV
# ===================================================================

# Track active HLS transcoding processes with start times for cleanup
# Format: {video_id: (process, started_at)}
_active_hls_streams: dict[str, tuple[subprocess.Popen, float]] = {}

# Maximum HLS process lifetime in seconds (2 hours)
HLS_MAX_LIFETIME_SECONDS = 2 * 60 * 60
# Cleanup interval in seconds (5 minutes)
HLS_CLEANUP_INTERVAL = 5 * 60


@app.get("/api/stream/live/{video_id}/{filename}")
async def stream_hls_hevc(request: Request, video_id: str, filename: str):
    _validate_video_id(video_id)
    """
    Serves native HLS fMP4 segments for iOS / Apple TV 4K HEVC playback.
    Dynamically spawns ffmpeg to transcode YouTube streams to HEVC HLS on demand.
    
    iOS Safari natively supports HLS with fMP4 segments + HEVC (hvc1 tag).
    This eliminates MSE restrictions and enables hardware-accelerated decoding.
    """
    # Security check on filename
    if not re.match(r'^[\w\-\.]+$', filename):
        raise HTTPException(400, "Invalid filename")

    stream_dir = f"/tmp/feedrstream_hls/{video_id}"
    file_path = os.path.join(stream_dir, filename)

    # 1. Serve segments immediately if they exist
    if filename.endswith(".m4s") or filename.endswith(".mp4"):
        if not os.path.exists(file_path):
            raise HTTPException(404, "Segment not found or not generated yet")
        media_type = "video/mp4" if filename.endswith(".mp4") else "video/iso.segment"
        return FileResponse(file_path, media_type=media_type, headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "public, max-age=31536000",
        })

    # 2. Handle playlist request — ensure transcoder is running
    if filename == "playlist.m3u8":
        # Check if process is alive
        if video_id in _active_hls_streams:
            process, _started_at = _active_hls_streams[video_id]
            if process.poll() is not None:
                logger.warning("HLS transcode for %s died (code %s), restarting...", 
                               video_id, process.returncode)
                del _active_hls_streams[video_id]

        # Start transcoder if not running
        if video_id not in _active_hls_streams:
            logger.info("Starting HLS HEVC transcode for %s", video_id)

            # Clean up old chunks
            if os.path.exists(stream_dir):
                shutil.rmtree(stream_dir)
            os.makedirs(stream_dir, exist_ok=True)

            # Resolve stream URLs via yt-dlp (with retry + fallback)
            info = _resolve_stream(
                video_id,
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best",
                fallbacks=_FORMAT_FALLBACKS_DEFAULT,
            )
            stream_urls = _extract_stream_urls(info)
            meta = _extract_format_meta(info)
            video_url = stream_urls["video"]
            audio_url = stream_urls.get("audio")

            logger.info("HLS source for %s: %sp %s", video_id, meta.get('height', '?'), meta.get('vcodec', '?'))

            # HTTP headers for YouTube CDN
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
            referer = "https://www.youtube.com/"

            # Build ffmpeg command for HLS HEVC output
            # Using libx265 (software) for compatibility — switch to hevc_nvenc if GPU available
            m3u8_out = os.path.join(stream_dir, "playlist.m3u8")
            
            cmd = [
                "ffmpeg",
                "-hide_banner", "-loglevel", "warning",
                "-headers", f"Referer: {referer}\r\nUser-Agent: {ua}\r\n",
                "-i", video_url,
            ]

            if audio_url:
                cmd += [
                    "-headers", f"Referer: {referer}\r\nUser-Agent: {ua}\r\n",
                    "-i", audio_url,
                ]
                cmd += ["-map", "0:v:0", "-map", "1:a:0"]
            else:
                cmd += ["-map", "0:v:0", "-map", "0:a:0?"]

            # HEVC encoding with hvc1 tag for Apple compatibility
            # Added profile/level for HDR10 and 4K@60fps support per spec
            cmd += [
                "-c:v", "libx265",
                "-tag:v", "hvc1",           # Critical for iOS/Safari native playback
                "-preset", "fast",
                "-crf", "23",
                "-profile:v", "main10",     # HDR10 content support
                "-level:v", "5.1",          # 4K @ 60fps support
                "-c:a", "aac",
                "-b:a", "192k",
                "-f", "hls",
                "-hls_time", "4",                                   # Faster first frame
                "-hls_segment_type", "fmp4",                        # fMP4 required for HEVC on iOS
                "-hls_flags", "independent_segments",               # Critical for iOS seeking!
                "-hls_list_size", "0",                              # Keep all segments for seeking
                "-hls_segment_filename", os.path.join(stream_dir, "segment_%03d.m4s"),
                m3u8_out,
            ]

            # Start ffmpeg in background
            log_path = f"/tmp/ffmpeg_hls_{video_id}.log"
            log_file = open(log_path, "w")  # noqa: SIM115 — kept open for subprocess lifetime
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=log_file,
            )
            # Close our handle — the subprocess has its own fd copy
            log_file.close()
            _active_hls_streams[video_id] = (process, time.time())

            # Wait for playlist to be generated (max 30 seconds)
            retries = 0
            while not os.path.exists(file_path):
                if process.poll() is not None:
                    del _active_hls_streams[video_id]
                    try:
                        with open(log_path, "r") as f:
                            error_lines = f.readlines()[-10:]
                    except Exception:
                        error_lines = ["No error log available"]
                    logger.error("FFmpeg HLS crashed: %s", "".join(error_lines))
                    raise HTTPException(500, f"FFmpeg crashed: {''.join(error_lines)}")
                
                if retries > 60:  # 30 seconds
                    process.kill()
                    del _active_hls_streams[video_id]
                    raise HTTPException(504, "FFmpeg failed to generate HLS playlist in time")
                
                await asyncio.sleep(0.5)
                retries += 1

        # Serve the M3U8 playlist
        return FileResponse(file_path, media_type="application/vnd.apple.mpegurl", headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "no-cache",
        })

    raise HTTPException(404, "Unknown file requested")



# ===================================================================\n#  API ROUTES — CORS Proxy (replaces Next.js proxy route)\n# ===================================================================

@app.options("/api/proxy")
def proxy_options():
    return Response(status_code=204, headers={
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Access-Control-Allow-Headers": "Range, Content-Type, Accept-Ranges",
        "Access-Control-Max-Age": "86400",
    })

@app.get("/api/proxy")
async def proxy_stream(request: Request, url: str = Query(...)):
    """
    HTTP pass-through proxy for YouTube media streams via curl.
    Forwards Range headers for byte-range seeking.
    """
    if not url.startswith("https://"):
        raise HTTPException(400, "Valid HTTPS URL required")

    # Domain whitelist — only allow YouTube CDN domains
    from urllib.parse import urlparse
    hostname = urlparse(url).hostname or ""
    allowed_domains = (".googlevideo.com", ".youtube.com", ".ytimg.com", ".ggpht.com")
    if not any(hostname == d.lstrip(".") or hostname.endswith(d) for d in allowed_domains):
        raise HTTPException(403, f"Domain not allowed: {hostname}")

    curl_headers = {
        "Referer": "https://www.youtube.com/",
        "Origin": "https://www.youtube.com",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-us,en;q=0.5",
        "Cookie": "CONSENT=YES+; SOCS=CAI;",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    }

    range_header = request.headers.get("range")
    if range_header:
        curl_headers["Range"] = range_header

    curl_args = [
        "curl", "-s", "-S",
        "--url", url,
    ]
    for k, v in curl_headers.items():
        curl_args += ["-H", f"{k}: {v}"]

    try:
        process = await asyncio.create_subprocess_exec(
            *curl_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        async def stream_body():
            assert process.stdout
            while True:
                chunk = await process.stdout.read(65536)
                if not chunk:
                    break
                yield chunk

        status = 206 if range_header else 200
        return StreamingResponse(
            stream_body(),
            status_code=status,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Cache-Control": "public, max-age=31536000",
            },
        )
    except Exception as e:
        logger.error("Proxy error: %s", e)
        raise HTTPException(502, "Failed to proxy request")

# ===================================================================
#  API ROUTES — Player proxies (ytdlp_web_player)
# ===================================================================

@app.get("/api/player/video")
async def player_video(request: Request, v: str = Query(...), quality: str = "2160"):
    """Proxy to ytdlp_web_player /download endpoint with streaming."""
    headers: dict[str, str] = {}
    rng = request.headers.get("range")
    if rng:
        headers["Range"] = rng

    target = f"{PLAYER_URL}/download?url={quote(v, safe='')}&quality={quality}"
    try:
        client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=300.0))
        req = client.build_request("GET", target, headers=headers)
        resp = await client.send(req, stream=True)

        if resp.status_code not in (200, 206):
            await resp.aclose()
            await client.aclose()
            raise HTTPException(resp.status_code, "Failed to fetch video")

        resp_headers: dict[str, str] = {"Cache-Control": "public, max-age=3600"}
        for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
            val = resp.headers.get(h)
            if val:
                resp_headers[h] = val

        async def stream_body():
            try:
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        return StreamingResponse(
            stream_body(),
            status_code=resp.status_code,
            headers=resp_headers,
        )
    except httpx.HTTPError as e:
        logger.error("Player video proxy: %s", e)
        raise HTTPException(502, "Failed to stream video")

@app.get("/api/player/meta")
async def player_meta(v: str = Query(...)):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{PLAYER_URL}/meta?v={quote(v, safe='')}")
        return resp.json()
    except Exception as e:
        logger.error("Player meta proxy: %s", e)
        raise HTTPException(502, "Failed to fetch video metadata")

@app.get("/api/player/thumb")
async def player_thumb(v: str = Query(...)):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{PLAYER_URL}/thumb?v={quote(v, safe='')}")
        if resp.status_code != 200:
            raise HTTPException(404, "Thumbnail not found")
        ct = resp.headers.get("Content-Type", "image/jpeg")
        return Response(content=resp.content, media_type=ct, headers={"Cache-Control": "public, max-age=86400"})
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Thumbnail fetch failed")

@app.get("/api/player/subtitle")
async def player_subtitle(v: str = Query(...), lang: str = Query(...)):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{PLAYER_URL}/subtitle?v={quote(v, safe='')}&lang={quote(lang, safe='')}")
        if resp.status_code != 200:
            raise HTTPException(404, "Subtitle not found")
        return Response(content=resp.text, media_type="text/vtt; charset=utf-8", headers={"Cache-Control": "public, max-age=3600"})
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Subtitle fetch failed")

@app.get("/api/player/sb")
async def player_sb(v: str = Query(...)):
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(f"{PLAYER_URL}/sb?v={quote(v, safe='')}")
        if resp.status_code != 200:
            return []
        return resp.json()
    except Exception:
        return []

# ===================================================================
#  M3U playlist endpoint (Infuse / IPTV)
# ===================================================================

@app.get("/api/m3u")
def generate_m3u(
    request: Request,
    channel_id: str = "",
    days: Optional[int] = Query(default=None, ge=1),
):
    """Generate an M3U playlist for use with Infuse or any IPTV player."""
    base_url = FEEDRSTREAM_BASE_URL.rstrip("/") if FEEDRSTREAM_BASE_URL else str(request.base_url).rstrip("/")

    clauses: list[str] = []
    params: list[Any] = []

    if channel_id:
        clauses.append("v.channelId = ?")
        params.append(channel_id)
    if days is not None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        clauses.append("v.publishedAt >= ?")
        params.append(cutoff)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with _db() as conn:
        sql = f"""
            SELECT v.id, v.title, c.name AS channel_name
            FROM Video v
            JOIN Channel c ON v.channelId = c.id
            {where}
            ORDER BY v.publishedAt DESC
        """
        rows = conn.execute(sql, params).fetchall()

    lines = ["#EXTM3U"]
    for r in rows:
        lines.append(f'#EXTINF:-1,{r["channel_name"]} - {r["title"]}')
        lines.append(f'{base_url}/api/stream/mp4?v={r["id"]}')

    return Response(content="\n".join(lines) + "\n", media_type="audio/x-mpegurl")


# ===================================================================
#  Static file serving for Vite production build
# ===================================================================

# Mount the Vite dist/ folder as a catch-all for the SPA in production.
# In development, Vite dev server proxies /api to here.
_dist = os.path.join(os.path.dirname(os.path.dirname(__file__)), "dist")
if os.path.isdir(_dist):
    # Serve static assets
    app.mount("/assets", StaticFiles(directory=os.path.join(_dist, "assets")), name="assets")

    # SPA fallback: serve index.html for any non-API route
    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        # Don't serve SPA for API routes
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        index = os.path.join(_dist, "index.html")
        if os.path.exists(index):
            return FileResponse(index, media_type="text/html")
        raise HTTPException(404, "Frontend not built")
