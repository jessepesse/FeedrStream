import subprocess
import json

cmd_base = [
    "docker", "compose", "exec", "app",
    "yt-dlp", "--js-runtimes", "node", "-J", "--no-warnings", "--no-playlist"
]

clients = [
    "default",
    "android",
    "ios",
    "mweb",
    "tv",
    "web"
]

for client in clients:
    try:
        if client == "default":
            cmd = cmd_base + ["https://www.youtube.com/watch?v=1WyLqiuSCJk"]
        else:
            cmd = cmd_base + ["--extractor-args", f"youtube:player_client={client}", "https://www.youtube.com/watch?v=1WyLqiuSCJk"]
            
        print(f"Testing client: {client}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            data = json.loads(result.stdout)
            print(f"  Manifest: {data.get('manifest_url')}")
            for f in data.get('formats', []):
                 if 'm3u8' in f.get('protocol', ''):
                      print(f"    M3U8 Format: {f.get('format_id')}")
                      break
        else:
            print("  Failed or no data")
    except Exception as e:
        print(f"  Error: {e}")
