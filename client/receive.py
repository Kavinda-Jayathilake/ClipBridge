import json
import subprocess
import sys
import time
import urllib.request

from websockets.sync.client import connect

from config import load_config


def get_latest(cfg):
    headers = {}
    if cfg.get("token"):
        headers["Authorization"] = "Bearer " + cfg["token"]
    req = urllib.request.Request(cfg["server"] + "/api/v1/text/latest", headers=headers)
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.load(r)


def current_clipboard():
    r = subprocess.run(
        ["wl-paste", "--no-newline", "--type", "text"],
        capture_output=True, text=True,
    )
    return r.stdout if r.returncode == 0 else ""


def apply(text):
    subprocess.run(["wl-copy"], input=text, text=True, check=False)


def handle(state, cfg):
    data = get_latest(cfg)
    if state["seq"] is None:
        state["seq"] = data["seq"]      # first contact: just remember, don't overwrite
    elif data["seq"] != state["seq"]:
        state["seq"] = data["seq"]
        if data["text"] and data["text"] != current_clipboard():
            apply(data["text"])


def main():
    state = {"seq": None}
    delay = 1
    while True:
        try:
            cfg = load_config()         # re-read each time, so a new pairing is picked up
            ws_url = cfg["server"].replace("http", "ws", 1) + "/api/v1/sync"
            with connect(ws_url, open_timeout=5) as ws:
                if cfg.get("token"):
                    # Browsers cannot set headers on a WebSocket, so the token goes in
                    # the first message (and never in the URL, where it would be logged).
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
