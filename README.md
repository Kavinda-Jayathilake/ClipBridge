# ClipBridge

Copy on your Linux laptop, paste on your Android tablet or phone, and the other way round.
Text and pictures, over your own Wi-Fi. No cloud, no account, nothing leaves your network.

ClipBridge is a personal project. It works well for me and I share it in case it helps you.
It comes with no promise of support (see [Project status](#project-status)).

## What works today

| | |
|---|---|
| **Laptop** | Linux with a **Wayland** desktop that supports the *wlroots* clipboard protocol (Hyprland, Sway and similar). The installer supports **Arch** and **Fedora**. |
| **Phone / tablet** | **Android 13 or newer** (tested on one Samsung tablet). |
| **Content** | Text and images (PNG, JPEG, WebP, GIF, up to 10 MB). The last 50 items are kept. |
| **Direction** | Laptop → Android is automatic. Android → laptop is one tap on a Quick Settings tile (Android only lets the app on screen read the clipboard). |

**Not supported yet:** GNOME (the default on Fedora Workstation and Ubuntu), X11 sessions, KDE Plasma 6.5+,
Debian/Ubuntu/Kali packages. X11 and Debian-family support come next; see [the roadmap](docs/DESIGN.md#9-roadmap-one-step-at-a-time).
**Not planned:** Windows and macOS (the clipboard code is split into backends, so you can add one yourself).

## Install on the laptop

```sh
git clone https://github.com/Kavinda-Jayathilake/ClipBridge.git
cd clipbridge
scripts/install.sh
```

The folder must not have spaces in its path. The script runs as your normal user and explains each step.
It shows the exact command for missing packages (`wl-clipboard`, `mkcert`, Python, `nss`) and **asks before it uses `sudo`**.
It also asks before it installs the local certificate authority. Nothing starts at login.

Then:

```sh
clipbridge start      # start ClipBridge
clipbridge stop       # stop it again
```

Your laptop is already paired with itself. Copy some text and check `clipbridge status`.

## Install on the Android device

1. Get the APK. Download `app-release.apk` from the project's [Releases page](https://github.com/Kavinda-Jayathilake/ClipBridge/releases), or build it yourself (see below).
   Android will ask you to allow installing from this source.
2. Run `clipbridge start` on the laptop, then open the app. It guides you through four steps:
   1. **Welcome:** tapping *Get started* also adds the *Send clipboard* tile to your quick panel.
   2. **Find your laptop:** it appears in the list (both devices on the same Wi-Fi). If not, type its address.
   3. **Is this your laptop?** On the laptop run `clipbridge pair`. It prints a fingerprint; check it is the same as the one on the screen.
      This is what stops someone else on the network from pretending to be your laptop.
   4. **Pairing code:** type the 6-digit code that `clipbridge pair` printed (valid for 2 minutes).
3. Drag the *Send clipboard* tile to the first page of the quick panel. Copy something on the tablet, tap the tile, and it arrives on the laptop.

To check that an APK really is mine, compare its signing certificate:
`apksigner verify --print-certs app-release.apk` should show the SHA-256
`d3f58e4496abae0abd56a46bfe7e310c69a2b88883e50b6c4a5a59f07bea3fdc`.

## Commands

| Command | What it does |
|---|---|
| `clipbridge start` / `stop` / `restart` | Turn ClipBridge on, off or restart it. |
| `clipbridge status` | Show what is running. |
| `clipbridge pair` | Print a pairing code and the certificate fingerprint for a new device. |
| `clipbridge logs` | Follow the logs. |
| `clipbridge autostart on` / `off` | Start ClipBridge at every login (off by default). |
| `scripts/uninstall.sh` | Remove ClipBridge. It asks four plain questions; Enter means No. |

## If something does not work

- **The tablet cannot find the laptop.** Check `clipbridge status`, and that both are on the same Wi-Fi. Some networks (campus and public Wi-Fi) stop devices from seeing each other.
  A phone hotspot, or USB tethering from the tablet, works around that. You can also type the laptop's IP address in the app.
- **A certificate error after the laptop's address changed.** Run `clipbridge start` (or `clipbridge pair`). It notices the change and refreshes the certificate.
- **Copying on the laptop does nothing.** Run `clipbridge logs`. The watcher needs a Wayland session with the wlroots clipboard protocol; on GNOME it cannot work yet.
- **Firewall.** The laptop needs to accept connections on TCP port 8000 (and UDP 5353 for discovery). Arch and Fedora Workstation allow this by default; on other setups open them yourself.

## Safety, in short

- Everything stays on your local network and is encrypted (HTTPS with a private certificate authority made by [mkcert](https://github.com/FiloSottile/mkcert)).
- A new device needs a 6-digit code from the laptop and a fingerprint check by you. Codes work once, for 2 minutes.
- **Every paired device can read your recent clipboard history and write to the laptop clipboard.** Do not copy secrets you would not want on the other device, and remove devices you no longer use.
- The certificate authority's private key (in the folder shown by `mkcert -CAROOT`) lets whoever holds it impersonate sites to your devices. Never share it, copy it to cloud storage or commit it.
- History and pictures are stored on the laptop, unencrypted, readable only by you.

The full list of decisions, tests and known limitations is in [docs/DESIGN.md](docs/DESIGN.md). Changes are in [CHANGELOG.md](CHANGELOG.md).

## Build the Android app

Open `android/` in Android Studio, or run `./gradlew assembleDebug` in that folder. A signed release build
(`./gradlew assembleRelease`) needs your own signing key in `~/.config/clipbridge-signing/` (see section 4.9 of the design document).
A debug and a release build have different keys, so uninstall one before installing the other.

## How it works

A small server (FastAPI) runs on the laptop. A watcher sends the laptop clipboard to it, and a receiver writes new items into the laptop clipboard.
The Android app keeps a connection open and writes new items into the tablet clipboard. The laptop announces itself with mDNS, so the app can find it again when its address changes.

## Project status

This is a personal project made step by step. I use it every day, but I can only test it on my own laptop (Arch, Hyprland) and tablet.
Issues are welcome, but I cannot promise answers or fixes for other systems. If you need another system, the backends in `client/` are small:
adding one means a `backend_<name>.py` with five functions and a watcher branch in `client/watch.py`.

## Licence

[MIT](LICENSE), © 2026 Kavinda Jayathilake.
The icons drawn in `HomeScreen.kt` come from the Material Icons path data (Apache License 2.0).
Dependencies (listed in the `requirements.txt` files and the Gradle files) keep their own licences.
