"""Clipboard backend for Wayland, using wl-clipboard (wl-paste and wl-copy).

Every backend offers the same five functions; clip.py chooses which one to use.
"""
import subprocess


def list_types():
    """What formats does the clipboard currently offer?"""
    try:
        r = subprocess.run(["wl-paste", "--list-types"], capture_output=True, timeout=10)
    except Exception:
        return []
    if r.returncode != 0:
        return []
    return r.stdout.decode(errors="replace").split()


def read_text():
    r = subprocess.run(
        ["wl-paste", "--no-newline", "--type", "text"],
        capture_output=True, timeout=10,
    )
    return r.stdout.decode(errors="replace") if r.returncode == 0 else ""


def read_image(mime, limit):
    """Return the image bytes, or None if there are none or they are larger than limit."""
    p = subprocess.Popen(
        ["wl-paste", "--type", mime],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        data = p.stdout.read(limit + 1)               # never read more than the limit
    finally:
        p.stdout.close()
    if len(data) > limit:
        p.kill()
        p.wait()
        return None
    p.wait(timeout=10)
    return data if p.returncode == 0 and data else None


def write_text(text):
    subprocess.run(["wl-copy"], input=text.encode(), check=False, timeout=10)


def write_image(mime, data):
    subprocess.run(["wl-copy", "--type", mime], input=data, check=False, timeout=10)
