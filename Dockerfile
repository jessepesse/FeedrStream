FROM node:20-slim

# Install dependencies for yt-dlp, FFmpeg, and Python backend
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-full \
    curl \
    xz-utils \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install latest FFmpeg from BtbN (includes modern protocols and codecs)
RUN curl -L https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz -o /tmp/ffmpeg.tar.xz && \
    tar xf /tmp/ffmpeg.tar.xz -C /tmp && \
    cp /tmp/ffmpeg-master-latest-linux64-gpl/bin/ffmpeg /usr/local/bin/ffmpeg && \
    cp /tmp/ffmpeg-master-latest-linux64-gpl/bin/ffprobe /usr/local/bin/ffprobe && \
    rm -rf /tmp/ffmpeg*

# Install yt-dlp
RUN curl -L https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp -o /usr/local/bin/yt-dlp && \
    chmod a+rx /usr/local/bin/yt-dlp

WORKDIR /app

# Install Python backend dependencies
COPY backend/requirements.txt ./backend/
RUN pip3 install --break-system-packages -r backend/requirements.txt

# Install Node.js dependencies and build frontend
COPY package*.json ./
RUN npm install

COPY . .

# Build Vite frontend for production
RUN npm run build

# Ensure the data directory exists for SQLite
RUN mkdir -p /app/data

EXPOSE 8000

# Start FastAPI directly (cron is in its own container)
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
