"""
FeedrStream API integration tests.

Uses FastAPI TestClient with an in-memory SQLite database.
Run: pytest backend/tests/ -v
"""
import os
import pytest
from unittest.mock import patch, AsyncMock

# Use temp DB before importing the app
os.environ["DATABASE_PATH"] = "/tmp/feedrstream_test.db"

from fastapi.testclient import TestClient
from backend.main import app, _validate_video_id, _db, _ensure_db, _error_buffer
from fastapi import HTTPException


@pytest.fixture(autouse=True)
def clean_db(tmp_path):
    """Use a fresh temp database for each test."""
    db_path = str(tmp_path / "test.db")
    os.environ["DATABASE_PATH"] = db_path
    # Re-patch the module-level variable
    import backend.main as mod
    mod.DATABASE_PATH = db_path
    _ensure_db()
    yield
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture
def client():
    return TestClient(app)


# ===================================================================
#  Health & error endpoints
# ===================================================================

class TestHealth:
    def test_health_returns_ok(self, client):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] in ("ok", "degraded")
        assert "ytdlp_version" in data
        assert "uptime" in data
        assert "active_hls_streams" in data

    def test_errors_returns_list(self, client):
        resp = client.get("/api/errors")
        assert resp.status_code == 200
        data = resp.json()
        assert "errors" in data
        assert "total" in data
        assert isinstance(data["errors"], list)

    def test_errors_respects_limit(self, client):
        resp = client.get("/api/errors?limit=5")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["errors"]) <= 5


# ===================================================================
#  Video ID validation
# ===================================================================

class TestVideoIdValidation:
    def test_valid_id(self):
        assert _validate_video_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"

    def test_valid_id_with_dashes(self):
        assert _validate_video_id("abc-_1AbCde") == "abc-_1AbCde"

    def test_too_short(self):
        with pytest.raises(HTTPException) as exc:
            _validate_video_id("short")
        assert exc.value.status_code == 400

    def test_too_long(self):
        with pytest.raises(HTTPException) as exc:
            _validate_video_id("thisIsWayTooLongForAVideoId")
        assert exc.value.status_code == 400

    def test_invalid_chars(self):
        with pytest.raises(HTTPException) as exc:
            _validate_video_id("../../../etc")
        assert exc.value.status_code == 400

    def test_path_traversal(self):
        with pytest.raises(HTTPException) as exc:
            _validate_video_id("../etc/pass")
        assert exc.value.status_code == 400


# ===================================================================
#  Channel CRUD
# ===================================================================

class TestChannels:
    def test_list_empty(self, client):
        resp = client.get("/api/channels")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_add_channel(self, client):
        resp = client.post("/api/channels", json={
            "id": "UCtest123456",
            "name": "Test Channel",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["id"] == "UCtest123456"
        assert data["name"] == "Test Channel"

    def test_list_after_add(self, client):
        client.post("/api/channels", json={"id": "UCtest1", "name": "Ch1"})
        client.post("/api/channels", json={"id": "UCtest2", "name": "Ch2"})
        resp = client.get("/api/channels")
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    def test_delete_channel(self, client):
        client.post("/api/channels", json={"id": "UCdel", "name": "Delete Me"})
        resp = client.delete("/api/channels/UCdel")
        assert resp.status_code == 200
        # Verify it's gone
        resp = client.get("/api/channels")
        assert len(resp.json()) == 0

    def test_delete_channel_cascades_videos(self, client):
        """Deleting a channel should also delete its videos (ON DELETE CASCADE)."""
        client.post("/api/channels", json={"id": "UCcasc", "name": "Cascade"})
        # Insert a video directly
        with _db() as conn:
            conn.execute(
                "INSERT INTO Video (id, channelId, title, publishedAt) VALUES (?, ?, ?, ?)",
                ("dQw4w9WgXcQ", "UCcasc", "Test Video", "2026-01-01T00:00:00Z"),
            )
        # Delete channel
        resp = client.delete("/api/channels/UCcasc")
        assert resp.status_code == 200
        # Video should be gone too
        with _db() as conn:
            row = conn.execute("SELECT * FROM Video WHERE id = 'dQw4w9WgXcQ'").fetchone()
        assert row is None

    def test_delete_nonexistent_channel(self, client):
        resp = client.delete("/api/channels/UCnonexistent")
        assert resp.status_code == 404


# ===================================================================
#  Proxy domain whitelist
# ===================================================================

class TestProxy:
    def test_allows_googlevideo(self, client):
        # We just check it doesn't return 403 —
        # it'll fail with 502 (can't connect) but that's past the whitelist
        resp = client.get("/api/proxy", params={"url": "https://rr1---sn-abc.googlevideo.com/videoplayback"})
        assert resp.status_code != 403

    def test_allows_youtube(self, client):
        resp = client.get("/api/proxy", params={"url": "https://www.youtube.com/test"})
        assert resp.status_code != 403

    def test_blocks_random_domain(self, client):
        resp = client.get("/api/proxy", params={"url": "https://evil.example.com/steal"})
        assert resp.status_code == 403

    def test_blocks_internal_network(self, client):
        resp = client.get("/api/proxy", params={"url": "https://192.168.1.1/admin"})
        assert resp.status_code == 403

    def test_requires_https(self, client):
        resp = client.get("/api/proxy", params={"url": "http://www.youtube.com/test"})
        assert resp.status_code == 400

    def test_blocks_googlevideo_lookalike(self, client):
        resp = client.get("/api/proxy", params={"url": "https://fake-googlevideo.com/x"})
        assert resp.status_code == 403


# ===================================================================
#  Videos
# ===================================================================

class TestVideos:
    def _add_channel_and_video(self, client):
        client.post("/api/channels", json={"id": "UCvid", "name": "VidCh"})
        with _db() as conn:
            conn.execute(
                "INSERT INTO Video (id, channelId, title, publishedAt) VALUES (?, ?, ?, ?)",
                ("v1234567890a", "UCvid", "Test Video", "2026-01-15T12:00:00Z"),
            )

    def test_list_videos(self, client):
        self._add_channel_and_video(client)
        resp = client.get("/api/videos")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["videos"][0]["id"] == "v1234567890a"

    def test_get_video(self, client):
        self._add_channel_and_video(client)
        resp = client.get("/api/videos/v1234567890a")
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "Test Video"
        assert data["channel"]["name"] == "VidCh"

    def test_get_nonexistent_video(self, client):
        resp = client.get("/api/videos/nonexistent1")
        assert resp.status_code == 404

    def test_mark_watched(self, client):
        self._add_channel_and_video(client)
        resp = client.patch("/api/videos/v1234567890a", json={"isWatched": True})
        assert resp.status_code == 200
        # Verify
        resp = client.get("/api/videos/v1234567890a")
        assert resp.json()["isWatched"] is True

    def test_update_progress(self, client):
        self._add_channel_and_video(client)
        resp = client.patch("/api/videos/v1234567890a", json={"watchProgress": 120})
        assert resp.status_code == 200
        resp = client.get("/api/videos/v1234567890a")
        assert resp.json()["watchProgress"] == 120
