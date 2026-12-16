"""Pair this laptop's own client with the server running on this laptop.

No code to type: the script runs as the same user as the server, so it may create
a pairing code itself (the same thing server/pair.py does) and redeem it at once.
The code is never printed. Safe to run again: a token that still works is kept.
"""
import json
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from config import load_config, save_config

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from auth import create_pairing_code, init_auth_tables  # noqa: E402

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def token_works(server, token):
    """True or False for a clear answer; any other failure is raised."""
    req = urllib.request.Request(
        server + "/api/v1/latest", headers={"Authorization": "Bearer " + token}
    )
    try:
        urllib.request.urlopen(req, timeout=5).close()
        return True
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False
        raise


def pair(server):
    init_auth_tables()
    code = create_pairing_code()      # replaces any code that is still waiting
    name = (socket.gethostname() or "laptop")[:50]
    req = urllib.request.Request(
        server + "/api/v1/devices/pair",
        data=json.dumps({"code": code, "device_name": name}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def main():
    cfg = load_config()
    server = cfg["server"].rstrip("/")
    if urlsplit(server).hostname not in LOCAL_HOSTS:
        sys.exit(f"client.json points to {server}, which is not this laptop. "
                 "Use client/register.py to pair with another machine.")
    try:
        if cfg.get("token") and token_works(server, cfg["token"]):
            print("This laptop's client is already paired.")
            return
        data = pair(server)
        cfg.update(server=server, device_id=data["device_id"], token=data["token"])
        save_config(cfg)
        if not token_works(server, data["token"]):
            sys.exit("Paired, but the server rejects the new token.")
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"Auto-pairing failed: {e}\nIs the server running? (clipbridge start)")
    print("Paired this laptop's client. Saved to ~/.config/clipbridge/client.json")


if __name__ == "__main__":
    main()
