# FeedrStream

FeedrStream is a lightweight, locally hosted (Docker) YouTube subscription manager and player. It fetches channel updates via RSS feeds and plays videos directly using `yt-dlp` without pre-downloading them to disk.

## Features

- **Cinema Mode**: Distraction-free viewing experience without algorithms
- **RSS Sync**: Automatic background fetching of new videos (every 15 min)
- **Video Proxy**: Stream directly via backend `yt-dlp` proxy (no ads, no tracking)
- **Subscription Management**: Import subscriptions from Google Takeout
- **HLS HEVC Transcoding**: On-the-fly transcoding for Apple devices (iOS, Apple TV)
- **M3U Playlist**: `/api/m3u` endpoint for Infuse, VLC, and other IPTV players
- **Copy Stream URL**: Copy a direct stream URL for any video from the player page
- **Health Monitoring**: `/api/health` endpoint with yt-dlp status tracking
- **Resilient Streaming**: Retry + format fallback when YouTube changes APIs
- **Mobile-friendly UI**: Responsive layout across all pages

## Architecture

Three Docker Compose services:

| Service | Description |
|---------|-------------|
| `app` | FastAPI backend + Vite SPA + FFmpeg transcoding |
| `cron` | Scheduled video sync (15 min) + yt-dlp updates (daily 03:00) |
| `player` | yt-dlp web player ([matszwe02/ytdlp_web_player](https://github.com/Matszwe02/ytdlp_web_player)) |

## Credits & Licensing

This project heavily utilizes the excellent **[yt-dlp-web-player](https://github.com/Matszwe02/ytdlp_web_player)** by Matszwe02 for its core video playback capabilities. 

FeedrStream packages `ytdlp_web_player` as an independent Docker service and embeds its UI for playback. Due to this integration and in accordance with copyleft principles, FeedrStream is also licensed under the **GNU General Public License v2.0 (GPL-2.0)**. 

## Installation

**Requirements:** Docker and Docker Compose.

1. Clone the repository and start via Docker Compose:
   ```bash
   git clone https://github.com/jessepesse/FeedrStream.git
   cd FeedrStream
   docker compose up -d
   ```

2. Open `http://localhost:8000`

> **Security note:** FeedrStream has no built-in authentication. It is intended for use on a local network or behind a VPN (e.g. Tailscale). Do not expose port 8000 directly to the internet without adding authentication (e.g. a reverse proxy with Basic Auth or Authelia).

## Data Persistence

All data is stored in the `./data` directory (mounted as a Docker volume). To back up your subscriptions and watch history, back up this folder. To reset FeedrStream, delete `./data/feedrstream.db`.

## Configuration

Environment variables (set in `docker-compose.yml`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_PATH` | `/app/data/feedrstream.db` | SQLite database path |
| `PLAYER_URL` | `http://player:5000` | yt-dlp web player URL |
| `CLEANUP_WATCHED_DAYS` | `3` | Days before watched videos are removed |
| `CLEANUP_OLD_DAYS` | `90` | Days before old unwatched videos are removed |
| `SYNC_WINDOW_DAYS` | `14` | How many days back to sync from RSS feeds |
| `FEEDRSTREAM_BASE_URL` | _(request host)_ | Base URL used in M3U stream entries (e.g. `http://192.168.1.10:8000`) |

## Usage

### Add Channels
Go to `/channels` and add channels in any of these formats:
- YouTube handle: `@veritasium`
- Full URL: `https://www.youtube.com/@veritasium`
- Channel ID: `UCHnyfMqiRRG1u-2MsSQLbXA`

The channel name is resolved automatically when using a handle or URL.

### Import Subscriptions
1. Download YouTube subscriptions from Google Takeout (`subscriptions.csv` or `subscriptions.json`)
2. Go to `/channels` page
3. Upload the file using the form

### Video Sync
Videos sync automatically every 15 minutes. You can also trigger a sync manually:
- Click the **Sync** button on the Videos page
- Or via API: `curl -X POST http://localhost:8000/api/videos/sync`

### M3U Playlist (Infuse / VLC)

Point your IPTV player to:
```
http://<your-host>:8000/api/m3u
```

Optional filters:
- `?channel_id=UCxxxxxxx` — limit to one channel
- `?days=7` — limit to videos published in the last N days

> **Tip:** If accessing from another device (e.g. Apple TV), set `FEEDRSTREAM_BASE_URL=http://192.168.x.x:8000` in `docker-compose.yml` so the stream URLs in the playlist point to the correct host. Alternatively, just open the web UI via your IP address — the Copy Stream URL button in the player will automatically use the right host.

### API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | System health + yt-dlp status |
| `GET /api/errors` | Recent errors for monitoring |
| `GET /api/channels` | List subscribed channels |
| `POST /api/channels` | Add a channel (ID, @handle, or URL) |
| `DELETE /api/channels/{id}` | Remove a channel |
| `GET /api/videos` | List videos (pagination, filters) |
| `POST /api/videos/sync` | Trigger video sync |
| `GET /api/stream?v=ID` | Resolve video stream |
| `GET /api/stream/mp4?v=ID` | Universal MP4 stream (remuxed) |
| `GET /api/m3u` | M3U playlist for IPTV players |


## Development

**Requirements:** Node.js 20+, Python 3.11+, Docker.

```bash
# Build Docker images locally
docker compose up -d --build

# Run natively (without Docker)
npm install
pip install -r backend/requirements.txt

# Run backend dev server (port 8000)
uvicorn backend.main:app --reload --port 8000

# Run frontend dev server (port 3000, proxies /api to 8000)
npm run dev

# Run backend tests
PYTHONPATH=. pytest backend/tests/ -v
```

## Community & Governance

- Please see [CONTRIBUTING.md](CONTRIBUTING.md) for details on our code of conduct, and the process for submitting pull requests.
- For security vulnerabilities, please refer to [SECURITY.md](SECURITY.md).
