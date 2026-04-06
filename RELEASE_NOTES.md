# FeedrStream v0.2.0

## What's New

### M3U Playlist for Infuse and IPTV Players

A new `GET /api/m3u` endpoint generates an M3U playlist that can be added directly to Infuse, VLC, or any IPTV-compatible player.

```
http://<your-host>:8000/api/m3u
http://<your-host>:8000/api/m3u?days=7
http://<your-host>:8000/api/m3u?channel_id=UCxxxxxxx
```

Apple TV devices automatically receive native HLS HEVC playback — no extra configuration needed.

A new `FEEDRSTREAM_BASE_URL` environment variable lets you set the host used in playlist stream entries (useful when accessing from other devices on your network).

### Copy Stream URL

The video player now has a **Copy stream URL** button (left of "Mark as watched"). It copies the direct `/api/stream/mp4` URL for that video to your clipboard — paste it into MPV, Infuse, or any external player to watch a single video without going through the full playlist.

### Mobile-Friendly UI

The player page, home page, and videos header have been updated to work properly on small screens:
- Player action buttons stack vertically on mobile and wrap when needed
- Home page navigation links stack on mobile
- Videos header sync button shows icon-only on small screens

## Upgrade

```bash
docker compose pull
docker compose up -d
```

## Full Changelog

See [CHANGELOG.md](CHANGELOG.md) for the complete list of changes.

## License

GPL-2.0 — see [LICENSE](LICENSE).
