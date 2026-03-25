#!/bin/sh
# Ensure the data volume is writable
echo "Setting volume permissions..."
chown -R node:node /app/data || true

# Update yt-dlp to latest version on container start
echo "Updating yt-dlp..."
yt-dlp -U || true

# Start the FastAPI backend
echo "Starting FeedrStream on port 8000..."
exec uvicorn backend.main:app --host 0.0.0.0 --port 8000
