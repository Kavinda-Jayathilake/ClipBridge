import json
import sys
import urllib.request

from config import load_config

cfg = load_config()
text = sys.stdin.read()
if text.strip():
    headers = {"Content-Type": "application/json"}
    if cfg.get("token"):
        headers["Authorization"] = "Bearer " + cfg["token"]
    req = urllib.request.Request(
        cfg["server"] + "/api/v1/text",
        data=json.dumps({"text": text}).encode(),
        headers=headers,
    )
    try:
        urllib.request.urlopen(req, timeout=3)
    except Exception as e:
        print("ClipBridge:", e, file=sys.stderr)
