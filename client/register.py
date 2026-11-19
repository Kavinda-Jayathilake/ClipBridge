import json
import socket
import sys
import urllib.error
import urllib.request

from config import load_config, save_config

cfg = load_config()
server = sys.argv[1] if len(sys.argv) > 1 else cfg["server"]

code = input("Pairing code: ").strip()
payload = json.dumps({"code": code, "device_name": socket.gethostname()}).encode()
req = urllib.request.Request(
    server + "/api/v1/devices/pair",
    data=payload,
    headers={"Content-Type": "application/json"},
)
try:
    with urllib.request.urlopen(req, timeout=5) as r:
        data = json.load(r)
except urllib.error.HTTPError as e:
    sys.exit(f"Pairing failed ({e.code}): wrong or expired code?")
except Exception as e:
    sys.exit(f"Could not reach the server: {e}")

cfg.update({"server": server, "device_id": data["device_id"], "token": data["token"]})
save_config(cfg)
print("Paired. Saved to ~/.config/clipbridge/client.json")
