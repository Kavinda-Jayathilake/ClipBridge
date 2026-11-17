import json
import subprocess
import sys
import time
import urllib.request

SERVER = "http://localhost:8000"
INTERVAL = 1.0  # seconds between checks


def get_latest():
    with urllib.request.urlopen(SERVER + "/api/v1/text/latest", timeout=3) as r:
        return json.load(r)


def current_clipboard():
    r = subprocess.run(
        ["wl-paste", "--no-newline", "--type", "text"],
        capture_output=True, text=True,
    )
    return r.stdout if r.returncode == 0 else ""


def apply(text):
    subprocess.run(["wl-copy"], input=text, text=True, check=False)


def main():
    last_seq = None
    while True:
        try:
            data = get_latest()
            if last_seq is None:
                last_seq = data["seq"]          # first contact: just remember, don't overwrite
            elif data["seq"] != last_seq:
                last_seq = data["seq"]
                if data["text"] and data["text"] != current_clipboard():
                    apply(data["text"])
        except Exception as e:
            print("ClipBridge receiver:", e, file=sys.stderr)
        time.sleep(INTERVAL)


main()
