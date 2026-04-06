# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-04-06

### Added
- **M3U Playlist Endpoint**: `GET /api/m3u` generates an M3U playlist for Infuse, VLC, and other IPTV players. Supports `?channel_id=X` and `?days=N` filters. Apple TV devices automatically receive HLS HEVC via the existing redirect.
- **`FEEDRSTREAM_BASE_URL` env var**: Configures the base URL used in M3U stream entries. Falls back to the request host if not set.
- **Copy Stream URL**: Button in the video player (left of "Mark as watched") copies the direct `/api/stream/mp4` URL to clipboard — paste into MPV, Infuse, or any external player.

### Changed
- **Mobile-friendly UI**: Player page buttons stack vertically on small screens and wrap correctly. Home page navigation links stack on mobile. Videos page header condensed — sync shows icon-only on mobile.

### Maintenance
- Updated all npm dependencies to latest versions, including major bumps: TypeScript 6, Vite 8 (`@vitejs/plugin-react` 6), jsdom 29.

## [0.1.0] - 2026-03-25

### Added
- **Initial Public Release**: Lightweight, locally hosted YouTube subscription manager and player.
- **Native Video Player**: React-based video player with direct yt-dlp stream proxy and HLS transcoding for Apple devices.
- **yt-dlp Web Player**: `matszwe02/ytdlp_web_player` as a dedicated Docker service for ad-free, tracking-free stream resolution.
- **Background Sync Cron**: Dedicated cron service syncs new RSS videos every 15 minutes and updates `yt-dlp` nightly.
- **HLS HEVC Transcoding**: On-the-fly FFmpeg transcoding for Apple device streaming (iOS, Apple TV).
- **Google Takeout Import**: Import YouTube subscriptions from Google Takeout CSV or JSON.
- **@Handle Support**: Add channels by YouTube handle (e.g. `@veritasium`) or full URL — channel ID resolved automatically.
- **Manual Sync Button**: Trigger a video sync directly from the Videos page without using the API.
- **Resilient Streaming**: Format fallback chains and retry logic when YouTube changes stream APIs.
- **Health Monitoring**: `/api/health` endpoint exposing yt-dlp version, uptime, and active HLS streams.
- **Error Tracking**: `/api/errors` endpoint with an in-memory ring buffer of recent warnings and errors.
- **Proxy Endpoint**: Domain-whitelisted `/api/proxy` for secure client-side stream fetching.
- **Infinite Scroll**: Video grid with IntersectionObserver-based pagination.
- **Watch State**: Backend tracks watched status; manual toggle available in player.

### Community & Governance
- `CONTRIBUTING.md` with code of conduct and PR process.
- `SECURITY.md` with supported versions and vulnerability reporting process.
- GitHub Actions workflows for Docker image publishing and GitHub releases.

### Security
- Video ID validation prevents path traversal attacks.
- Proxy endpoint blocks non-whitelisted and internal network domains.
- Parameterized SQL queries throughout.
- GPL-2.0 licensed to comply with upstream copyleft dependencies.
