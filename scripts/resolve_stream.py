#!/usr/bin/env python3
"""
Helper script to resolve YouTube stream URLs using yt-dlp.
Outputs JSON with video/audio URLs and required HTTP headers.

Usage: python3 resolve_stream.py <youtube_url>
"""

import sys
import json
from yt_dlp import YoutubeDL

def resolve_stream(url: str) -> dict:
    ydl_opts = {
        'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best',
        'quiet': True,
        'no_warnings': True,
        'noplaylist': True,
    }

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        info = ydl.sanitize_info(info)

    result = {
        'title': info.get('title', ''),
        'duration': info.get('duration', 0),
        'streams': [],
    }

    # Check for separate video+audio formats
    requested_formats = info.get('requested_formats', [])
    if requested_formats:
        for fmt in requested_formats:
            stream = {
                'url': fmt['url'],
                'ext': fmt.get('ext', 'mp4'),
                'height': fmt.get('height'),
                'vcodec': fmt.get('vcodec', 'none'),
                'acodec': fmt.get('acodec', 'none'),
                'headers': fmt.get('http_headers', {}),
            }
            result['streams'].append(stream)
    else:
        # Single pre-merged format
        result['streams'].append({
            'url': info['url'],
            'ext': info.get('ext', 'mp4'),
            'height': info.get('height'),
            'vcodec': info.get('vcodec', 'none'),
            'acodec': info.get('acodec', 'none'),
            'headers': info.get('http_headers', {}),
        })

    return result

if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(json.dumps({'error': 'Usage: resolve_stream.py <url>'}))
        sys.exit(1)

    try:
        result = resolve_stream(sys.argv[1])
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({'error': str(e)}))
        sys.exit(1)
