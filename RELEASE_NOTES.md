# FeedrStream v1.0.0

## 🎉 Overview

Welcome to the initial public release of **FeedrStream v1.0.0**! 

FeedrStream is a lightweight, self-hosted YouTube subscription manager and player. It marries seamless YouTube RSS syncing with direct, ad-free, and tracking-free playback via a robust backend `yt-dlp` proxy. It is designed to be deployed effortlessly via Docker Compose.

## 🚀 Key Features

### ✨ Player & Proxy
- **Cinematic Native Player**: A highly customizable, native video player designed for a distraction-free "Cinema Mode" experience.
- **Ad-Free Proxy Streaming**: Integrates `matszwe02/ytdlp_web_player` as an encapsulated Docker service, ensuring streaming completely bypasses standard tracking parameters.

### ⚙️ Backend & Automation
- **Automated Sync**: A dedicated cron service fetches your subscriptions via YouTube RSS every 15 minutes.
- **Self-Healing**: The cron service automatically updates `yt-dlp` nightly, preventing breaking changes from upstream YouTube APIs.
- **Local Media Server Integration**: Send 4K video downloads directly to your local media library for offline archiving with a single click.

### 🔧 Performance
- **Hardware Transcoding**: NVENC HLS is fully optimized for smooth, stutter-free streaming on Apple devices (iOS/Apple TV).
- **Vite SPA Frontend**: Extremely fast and responsive React frontend leveraging Vite.

## 🛠️ Installation

```bash
git clone https://github.com/yourusername/FeedrStream.git
cd FeedrStream
docker compose up -d --build
```

Access the web interface at `http://localhost:8000`. Set up your subscriptions by uploading your Google Takeout `subscriptions.csv` on the `/channels` page.

## 📄 Licensing

FeedrStream relies heavily on open-source libraries, most notably `ytdlp_web_player`, and is publicly released under the **GNU General Public License v2.0 (GPL-2.0)**.
