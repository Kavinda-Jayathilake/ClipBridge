import json
import subprocess
import sys
import time
import urllib.request

from websockets.sync.client import connect

HTTP = "http://localhost:8000"
WS = "ws://localhost:8000/api/v1/sync"


def get_latest():
    with urllib.request.urlopen(HTTP + "/api/v1/text/latest", timeout=3) as r:
        return json.load(r)


def current_clipboard():
    r = subprocess.run(
        ["wl-paste", "--no-newline", "--type", "text"],
        capture_output=True, text=True,
    )
    return r.stdout if r.returncode == 0 else ""


def apply(text):
    subprocess.run(["wl-copy"], input=text, text=True, check=False)


def handle(state):
    data = get_latest()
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
            with connect(WS, open_timeout=5) as ws:
                delay = 1
                handle(state)           # catch up right after (re)connecting
                while True:
                    ws.recv()           # blocks until the server sends a notification
                    handle(state)
        except Exception as e:
            print("ClipBridge receiver:", e, file=sys.stderr)
        time.sleep(delay)
        delay = min(delay * 2, 15)      # exponential backoff, capped


main()
