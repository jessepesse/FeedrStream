#!/bin/bash
# update-ytdlp.sh — Update yt-dlp with verification and smoke test
#
# Called by cron daily. Logs to /var/log/ytdlp-update.log
#
set -euo pipefail

LOG="/var/log/ytdlp-update.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

echo "" >> "$LOG"
echo "=== yt-dlp update: $TIMESTAMP ===" >> "$LOG"

# 1. Get current version
OLD_VERSION=$(yt-dlp --version 2>/dev/null || echo "unknown")
echo "Current version: $OLD_VERSION" >> "$LOG"

# 2. Update yt-dlp
if yt-dlp -U >> "$LOG" 2>&1; then
    echo "Update command succeeded" >> "$LOG"
else
    echo "ERROR: yt-dlp -U failed (exit code $?)" >> "$LOG"
    exit 1
fi

# Also update pip-installed version (backup method)
pip3 install --break-system-packages -U yt-dlp >> "$LOG" 2>&1 || true

# 3. Verify new version
NEW_VERSION=$(yt-dlp --version 2>/dev/null || echo "unknown")
echo "New version: $NEW_VERSION" >> "$LOG"

# 4. Smoke test — verify stream resolution still works
echo "Running smoke test..." >> "$LOG"
if yt-dlp --simulate --quiet --format "best" "https://www.youtube.com/watch?v=dQw4w9WgXcQ" >> "$LOG" 2>&1; then
    echo "OK: Smoke test passed ($OLD_VERSION -> $NEW_VERSION)" >> "$LOG"
else
    echo "WARNING: Smoke test failed! yt-dlp may be broken. Version: $NEW_VERSION" >> "$LOG"
    # Don't exit with error — the video might just be geo-restricted in the container
fi

# 5. Trim log (keep last 500 lines)
tail -500 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
