"""Start the clipboard watcher for this system.

On Wayland this runs `wl-paste --watch`, which starts post.py once for every
clipboard change. Other systems get their own watcher later.
"""
import os
import shutil
import sys
from pathlib import Path

import clip

POST = str(Path(__file__).resolve().parent / "post.py")


def main():
    if clip.BACKEND_NAME == "wayland":
        wl_paste = shutil.which("wl-paste")
        if not wl_paste:
            sys.exit("ClipBridge: wl-paste was not found. Install wl-clipboard.")
        os.execv(wl_paste, [wl_paste, "--watch", sys.executable, POST])
    sys.exit(f"ClipBridge: there is no watcher for the '{clip.BACKEND_NAME}' backend yet.")


if __name__ == "__main__":
    main()
