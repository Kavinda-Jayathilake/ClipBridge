import hashlib
import io
import json
import os
import subprocess
import time
from pathlib import Path

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"]   # in order of preference
TEXT_ATOMS = {"UTF8_STRING", "STRING", "TEXT"}                          # names used by X11 apps

APPLIED_PATH = Path.home() / ".cache" / "clipbridge" / "applied.json"
APPLIED_TTL = 60    # seconds


def list_types():
    """What formats does the clipboard currently offer?"""
    try:
        r = subprocess.run(["wl-paste", "--list-types"], capture_output=True, timeout=10)
    except Exception:
        return []
    if r.returncode != 0:
        return []
    return r.stdout.decode(errors="replace").split()


def has_text(types):
    return any(t.startswith("text/plain") or t in TEXT_ATOMS for t in types)


def pick_image_type(types):
    for t in IMAGE_TYPES:
        if t in types:
            return t
    return None


def read_text():
    r = subprocess.run(
        ["wl-paste", "--no-newline", "--type", "text"],
        capture_output=True, timeout=10,
    )
    return r.stdout.decode(errors="replace") if r.returncode == 0 else ""


def read_image(mime):
    """Return the image bytes, or None if there are none or they are too large."""
    p = subprocess.Popen(
        ["wl-paste", "--type", mime],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        data = p.stdout.read(MAX_IMAGE_BYTES + 1)     # never read more than the limit
    finally:
        p.stdout.close()
    if len(data) > MAX_IMAGE_BYTES:
        p.kill()
        p.wait()
        return None
    p.wait(timeout=10)
    return data if p.returncode == 0 and data else None


def write_text(text):
    subprocess.run(["wl-copy"], input=text.encode(), check=False, timeout=10)


def write_image(mime, data):
    subprocess.run(["wl-copy", "--type", mime], input=data, check=False, timeout=10)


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
