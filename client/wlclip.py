import subprocess

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"]   # in order of preference
TEXT_ATOMS = {"UTF8_STRING", "STRING", "TEXT"}                          # names used by X11 apps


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
