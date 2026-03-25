# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-02-27

### Added
- **Initial Public Release**: Welcome to FeedrStream, a lightweight, locally hosted YouTube subscription manager and player.
- **Native Video Player**: Robust native React video player component integrating direct media control.
- **yt-dlp Web Player proxy**: Leveraging `matszwe02/ytdlp_web_player` as a dedicated background proxy service for resolving complex streams without ads.
- **Background Sync Cron**: Dedicated Docker cron service that syncs new RSS videos every 15 minutes and updates `yt-dlp` nightly.
- **Hardware Acceleration**: Optimized FFmpeg NVENC HLS transcoding for on-the-fly Apple device streaming (iOS/Apple TV).
- **Automated Downloads**: One-click background processing to send 4K videos directly to your local media server archive.
- **Google Takeout Support**: Import YouTube subscriptions directly from a Google Takeout CSV.

### Security
- **GPL-2.0 Licensed**: Open-sourced under the GPL-2.0 license to comply with upstream copyleft dependencies.
