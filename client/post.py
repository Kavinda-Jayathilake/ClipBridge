import json
import sys
import urllib.request

SERVER = "http://localhost:8000"

text = sys.stdin.read()
if text.strip():
    req = urllib.request.Request(
        SERVER + "/api/v1/text",
        data=json.dumps({"text": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=3)
    except Exception as e:
        print("ClipBridge:", e, file=sys.stderr)
