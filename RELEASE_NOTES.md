# FeedrStream v0.1.0

Welcome to the first public release of **FeedrStream** — a lightweight, self-hosted YouTube subscription manager and player.

## What is FeedrStream?

FeedrStream fetches your YouTube subscriptions via RSS and plays videos directly using `yt-dlp`, with no ads, no tracking, and no pre-downloading. It runs entirely on your own hardware via Docker Compose.

## Key Features

**Player & Streaming**
- Ad-free, tracking-free playback via `yt-dlp` stream proxy
- HLS transcoding for iOS and Apple TV (FFmpeg) with format fallback
- Universal MP4 stream endpoint for broad device compatibility
- Backend tracks watched status; manual toggle in player

**Subscription Management**
- Add channels by `@handle`, full YouTube URL, or channel ID
- Import all subscriptions at once from Google Takeout (CSV or JSON)
- Videos sync automatically every 15 minutes via background cron
- Manual sync button on the Videos page

**Reliability & Observability**
- Retry logic and format fallback chains for resilient streaming
- `/api/health` endpoint with yt-dlp version and uptime
- `/api/errors` endpoint with recent warning/error log
- `yt-dlp` updates automatically every night

## Installation

```bash
git clone https://github.com/jessepesse/FeedrStream.git
cd FeedrStream
docker compose up -d
```

Open `http://localhost:8000` and add your first channel on the `/channels` page.

## Architecture

| Service | Description |
|---------|-------------|
| `app` | FastAPI backend + Vite SPA (port 8000) |
| `cron` | RSS sync (15 min) + yt-dlp update (nightly) |
| `player` | yt-dlp web player proxy |

## License

GPL-2.0 — see [LICENSE](LICENSE).
