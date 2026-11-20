import json
import os
import sys
from pathlib import Path

CONFIG_PATH = Path.home() / ".config" / "clipbridge" / "client.json"
DEFAULT_SERVER = "https://localhost:8000"


def load_config():
    data = {}
    try:
        with open(CONFIG_PATH) as f:
            text = f.read()
        if text.strip():
            data = json.loads(text)
    except FileNotFoundError:
        pass
    except json.JSONDecodeError:
        print(f"ClipBridge: {CONFIG_PATH} is not valid JSON; ignoring it", file=sys.stderr)
    if not isinstance(data, dict):
        data = {}
    data.setdefault("server", DEFAULT_SERVER)
    return data


def save_config(data):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(CONFIG_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(CONFIG_PATH, 0o600)
