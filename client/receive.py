import hashlib
import json
import sys
import time
import urllib.request

from websockets.sync.client import connect

import wlclip
from config import load_config


def api_get(cfg, path, limit=None):
    headers = {}
    if cfg.get("token"):
        headers["Authorization"] = "Bearer " + cfg["token"]
    req = urllib.request.Request(cfg["server"] + path, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(limit) if limit else r.read()


def handle(state, cfg):
    item = json.loads(api_get(cfg, "/api/v1/latest"))
    if state["seq"] is None:
        state["seq"] = item["seq"]          # first contact: just remember, don't overwrite
        return
    if item["seq"] == state["seq"]:
        return
    state["seq"] = item["seq"]

    if item["kind"] == "text":
        text = item.get("text", "")
        if text and text != wlclip.read_text():
            wlclip.write_text(text)
    elif item["kind"] == "image":
        current = wlclip.pick_image_type(wlclip.list_types())
        if current:
            existing = wlclip.read_image(current)
            if existing and hashlib.sha256(existing).hexdigest() == item.get("sha256"):
                return                      # the clipboard already holds this image
        data = api_get(cfg, f"/api/v1/history/{item['seq']}/content",
                       wlclip.MAX_IMAGE_BYTES + 1)
        if len(data) <= wlclip.MAX_IMAGE_BYTES:
            mime, data = wlclip.to_png(item["mime"], data)   # many apps only paste PNG
            wlclip.remember_applied(data)   # before writing: the watcher fires immediately
            wlclip.write_image(mime, data)


def main():
    state = {"seq": None}
    delay = 1
    while True:
        try:
            cfg = load_config()         # re-read each time, so a new pairing is picked up
            ws_url = cfg["server"].replace("http", "ws", 1) + "/api/v1/sync"
            with connect(ws_url, open_timeout=5) as ws:
                if cfg.get("token"):
                    ws.send(json.dumps({"token": cfg["token"]}))
                delay = 1
                handle(state, cfg)
                while True:
                    ws.recv()
                    handle(state, cfg)
        except Exception as e:
            print("ClipBridge receiver:", e, file=sys.stderr)
        time.sleep(delay)
        delay = min(delay * 2, 15)      # exponential backoff, capped


main()
