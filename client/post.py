import json
import sys
import urllib.request

import clip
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


def send_current(cfg):
    """Send what the clipboard holds now: text if there is any, otherwise an image."""
    types = clip.list_types()
    if clip.has_text(types):
        text = clip.read_text()
        if text.strip():
            send(cfg, "/api/v1/text", json.dumps({"text": text}).encode(),
                 "application/json", 5)
    else:
        mime = clip.pick_image_type(types)
        if mime:
            data = clip.read_image(mime)
            if data is None:
                print("ClipBridge: image missing or larger than 10 MB, not sent",
                      file=sys.stderr)
            elif clip.just_applied(data):            # do not echo what the receiver just wrote
                return
            else:
                send(cfg, "/api/v1/image", data, mime, 30)


def main():
    drain_stdin()
    send_current(load_config())


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ClipBridge:", e, file=sys.stderr)
