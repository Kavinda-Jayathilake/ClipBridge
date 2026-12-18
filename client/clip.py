"""Clipboard access for ClipBridge.

The parts that talk to the system live in a backend file (backend_wayland.py,
later backend_x11.py and backend_windows.py). This file picks the backend and
holds everything that does not depend on the system.
"""
import hashlib
import importlib
import io
import json
import os
import sys
import time
from pathlib import Path

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"]   # in order of preference
TEXT_ATOMS = {"UTF8_STRING", "STRING", "TEXT"}                          # names used by X11 apps

APPLIED_PATH = Path.home() / ".cache" / "clipbridge" / "applied.json"
APPLIED_TTL = 60    # seconds

KNOWN_BACKENDS = ("wayland", "x11", "windows")


def _choose_backend():
    """Which backend to use: a setting wins, otherwise look at the session."""
    name = os.environ.get("CLIPBRIDGE_BACKEND", "").strip().lower()
    if not name:
        try:
            from config import load_config
            name = str(load_config().get("backend", "")).strip().lower()
        except Exception:
            name = ""
    if name:
        return name
    if sys.platform == "win32":
        return "windows"
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "x11":
        return "x11"
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "wayland"


BACKEND_NAME = _choose_backend()
if BACKEND_NAME not in KNOWN_BACKENDS:
    raise RuntimeError(
        f"ClipBridge: unknown clipboard backend '{BACKEND_NAME}' "
        f"(known: {', '.join(KNOWN_BACKENDS)})"
    )
try:
    _backend = importlib.import_module("backend_" + BACKEND_NAME)
except ImportError as e:
    raise RuntimeError(
        f"ClipBridge: the '{BACKEND_NAME}' clipboard backend is not available here ({e})"
    ) from e


# ---- the five functions that touch the system (provided by the backend) ----

def list_types():
    """What formats does the clipboard currently offer?"""
    return _backend.list_types()


def read_text():
    return _backend.read_text()


def read_image(mime):
    """Return the image bytes, or None if there are none or they are too large."""
    return _backend.read_image(mime, MAX_IMAGE_BYTES)


def write_text(text):
    _backend.write_text(text)


def write_image(mime, data):
    _backend.write_image(mime, data)


# ---- everything below is the same on every system ----

def has_text(types):
    return any(t.startswith("text/plain") or t in TEXT_ATOMS for t in types)


def pick_image_type(types):
    for t in IMAGE_TYPES:
        if t in types:
            return t
    return None


def to_png(mime, data):
    """Convert JPEG, WebP or GIF bytes to PNG, because many apps only paste image/png.

    Returns (mime, data). If Pillow is missing or the conversion fails, the
    original is returned unchanged.
    """
    if mime == "image/png":
        return mime, data
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return mime, data
    try:
        Image.MAX_IMAGE_PIXELS = 100_000_000          # refuse decompression bombs
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            im = ImageOps.exif_transpose(im)          # apply the camera's rotation
            if im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                im = im.convert("RGB")                # for example CMYK JPEGs
            out = io.BytesIO()
            im.save(out, format="PNG")                # animated images: first frame only
        return "image/png", out.getvalue()
    except Exception:
        return mime, data


def remember_applied(data):
    """Note the bytes we are about to put into the clipboard, so post.py will not
    send them straight back to the server."""
    APPLIED_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(APPLIED_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"sha256": hashlib.sha256(data).hexdigest(), "time": time.time()}, f)


def just_applied(data):
    try:
        with open(APPLIED_PATH) as f:
            info = json.load(f)
        return (
            info["sha256"] == hashlib.sha256(data).hexdigest()
            and time.time() - info["time"] < APPLIED_TTL
        )
    except Exception:
        return False
