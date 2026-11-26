import os
import struct
from pathlib import Path

MAX_IMAGE_BYTES = 10 * 1024 * 1024          # per image
MAX_TOTAL_IMAGE_BYTES = 200 * 1024 * 1024   # all stored images together
MAX_PIXELS = 40_000_000                     # width x height, about 40 megapixels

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


def image_dimensions(path, mime):
    """Read (width, height) from the file header without decoding the picture.

    Returns None if the header is missing or does not look valid.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(262144)      # real headers are far smaller than this
    except OSError:
        return None
    try:
        if mime == "image/png":
            if head[12:16] != b"IHDR":
                return None
            return struct.unpack(">II", head[16:24])
        if mime == "image/gif":
            return struct.unpack("<HH", head[6:10])
        if mime == "image/webp":
            kind = head[12:16]
            if kind == b"VP8X":
                w = int.from_bytes(head[24:27], "little") + 1
                h = int.from_bytes(head[27:30], "little") + 1
                return w, h
            if kind == b"VP8L":
                bits = int.from_bytes(head[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b"VP8 ":
                w = int.from_bytes(head[26:28], "little") & 0x3FFF
                h = int.from_bytes(head[28:30], "little") & 0x3FFF
                return w, h
            return None
        if mime == "image/jpeg":
            i = 2
            while i + 9 <= len(head):
                if head[i] != 0xFF:
                    i += 1
                    continue
                marker = head[i + 1]
                if marker == 0xFF:                       # padding byte
                    i += 1
                    continue
                if marker == 0xDA:                       # start of scan: no size found
                    return None
                if marker == 0x01 or 0xD0 <= marker <= 0xD9:   # markers without a length
                    i += 2
                    continue
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", head[i + 5:i + 9])
                    return w, h
                length = int.from_bytes(head[i + 2:i + 4], "big")
                i += 2 + max(length, 2)
            return None
    except Exception:
        return None
    return None
