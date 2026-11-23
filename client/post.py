import json
import sys
import urllib.request

import wlclip
from config import load_config


def drain_stdin():
    """wl-paste --watch pipes the clipboard into us; we fetch what we need ourselves."""
    try:
        while sys.stdin.buffer.read(65536):
            pass
    except Exception:
        pass


def send(cfg, path, body, content_type, timeout):
    headers = {"Content-Type": content_type}
    if cfg.get("token"):
        headers["Authorization"] = "Bearer " + cfg["token"]
    req = urllib.request.Request(cfg["server"] + path, data=body, headers=headers)
    urllib.request.urlopen(req, timeout=timeout).close()


def main():
    drain_stdin()
    cfg = load_config()
    types = wlclip.list_types()
    if wlclip.has_text(types):
        text = wlclip.read_text()
        if text.strip():
            send(cfg, "/api/v1/text", json.dumps({"text": text}).encode(),
                 "application/json", 5)
    else:
        mime = wlclip.pick_image_type(types)
        if mime:
            data = wlclip.read_image(mime)
            if data is None:
                print("ClipBridge: image missing or larger than 10 MB, not sent",
                      file=sys.stderr)
            elif wlclip.just_applied(data):          # NEW: do not echo what the receiver just wrote
                return
            else:
                send(cfg, "/api/v1/image", data, mime, 30)


try:
    main()
except Exception as e:
    print("ClipBridge:", e, file=sys.stderr)
