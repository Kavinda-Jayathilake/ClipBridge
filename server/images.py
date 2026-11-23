import os
from pathlib import Path

MAX_IMAGE_BYTES = 10 * 1024 * 1024          # per image
MAX_TOTAL_IMAGE_BYTES = 200 * 1024 * 1024   # all stored images together

IMAGE_DIR = Path(__file__).parent / "data" / "images"
IMAGE_TMP = IMAGE_DIR / "tmp"

MIME_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
}


def init_image_dirs():
    for d in (IMAGE_DIR, IMAGE_TMP):
        d.mkdir(parents=True, exist_ok=True)
    for d in (IMAGE_DIR.parent, IMAGE_DIR, IMAGE_TMP):
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass
    for p in IMAGE_TMP.iterdir():            # leftovers of interrupted uploads
        if p.is_file():
            p.unlink(missing_ok=True)


def detect_image_type(head: bytes):
    """Look at the first bytes of the file. Returns (mime, extension) or None."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif", "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def image_path(sha256: str, mime: str) -> Path:
    return IMAGE_DIR / f"{sha256}.{MIME_EXT[mime]}"
