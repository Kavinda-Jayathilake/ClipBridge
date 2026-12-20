# Changelog

## [0.10.0] - 2026-12-20

### Added
- Laptop installer (`scripts/install.sh`) and uninstaller (`scripts/uninstall.sh`) for Arch and Fedora; they ask before using `sudo`
- `clipbridge` command: start, stop, restart, status, logs, pair, autostart on/off
- Android: step-by-step setup guide, simple home screen with a sync indicator, fixed teal theme, new launcher icon
- Android: the "Send clipboard" tile is offered on the first start

### Changed
- Services are installed but no longer start at login (turn on with `clipbridge autostart on`)
- Clipboard code split into `clip.py`, `backend_wayland.py` and `watch.py` (behaviour unchanged); `wlclip.py` removed
- `clipbridge start` and `clipbridge pair` refresh the server certificate when the laptop's address has changed
- Android: downloading the CA no longer fails when the laptop's address changed since the certificate was made
- Unit files are templates filled in by the installer
- Version 0.10.0 (versionCode 10)

### Removed
- Plans for a Windows port

## [0.9.0] - 2026-12-16

### Added
- The laptop announces itself on the local network (mDNS, `_clipbridge._tcp`) and re-announces when its addresses change (`server/discovery.py`, `scripts/browse.py`).
- Android app: "Find laptops" lists the laptops on the network; choosing one fills in its address and remembers its name.
- Android app: when the saved address stops working, it searches for the laptop by name, saves the new address and reconnects by itself.
- Signed release APK (`versionName` 0.9.0, `versionCode` 9), with the key and its passwords kept outside the repository.

### Changed
- The server certificate also lists `<host>.local`, and `scripts/make-cert.sh` copies the CA's public certificate to `ca.pem` on every start (it used to be copied by hand).
- For a laptop chosen from the list, the app checks the laptop's name in the certificate instead of the IP address in the URL. The pinned CA is still the root of trust.
- R8 shrinking is off in the release build (`optimization { enable = false }`), because the default setting crashed the app at startup.

### Security
- A wrong name in the announcement is refused at pairing. An announcement is only a hint; the certificate and the pinned CA decide.

### Not done
- Windows adapter (no machine to test on).
- Workaround for networks that isolate devices (researched, not tested; see DESIGN.md section 8).

## [0.8.0] - 2026-12-12

### Added
- Android app (`android/`, Kotlin, Jetpack Compose, Android 13+):
  - pairing with a 6-digit code;
  - foreground service that receives text and images from the laptop in the background;
  - Quick Settings tile "Send clipboard" that sends text and images to the laptop;
  - the app can add its own tile; the notification opens the app.
- Server: `GET /api/v1/ca` serves the CA's public certificate (no token needed).
- `server/cainfo.py`; `server/pair.py` now prints the CA fingerprint.

### Security
- The app trusts only the CA it downloaded during pairing, after the user compares its
  fingerprint with the one printed on the laptop. It refuses to pair before that.
- No CA needs to be installed on the tablet for the app.
- The app's data is excluded from backups.

### Notes
- One-time setup: copy `rootCA.pem` from `mkcert -CAROOT` to `~/.config/clipbridge/certs/ca.pem`.
- Known limits are listed in DESIGN.md section 8 (for example: pinning not yet tested against a wrong CA).

## [Unreleased] - 0.8.0 in progress

### Added
- `android/` project (Kotlin, Jetpack Compose): clipboard prototype app used for experiments on Android 16.

### Documentation
- DESIGN.md 0.8.0-dev: Android clipboard findings and app design (section 4.7).
  Tablet to laptop will be one tap through a Quick Settings tile; laptop to tablet stays automatic.

## [0.7.0] - 2026-11-26
### Added
- Images (PNG, JPEG, WebP, GIF) in both directions, next to text, in the same 50-item history
- `POST /api/v1/image` (raw bytes, streamed to disk), `GET /api/v1/latest` and `GET /api/v1/history/{seq}/content`
- Image limits: 10 MB per image, 40 megapixels, 200 MB in total; the type is decided from the file's bytes; SVG is refused
- Images stored as files named by their SHA-256 hash in `server/data/images/`, with cleanup of files no item refers to
- `client/wlclip.py` (Wayland clipboard adapter); the laptop sends copied images and writes received ones to the clipboard
- Tablet page: image panel, "Copy image", "Save", "Send an image…", pasting an image, and image entries in the history
### Changed
- Received images are converted to PNG for the laptop clipboard (many apps only paste `image/png`); the server keeps the original
- The watcher service runs `wl-paste --watch` without `--type text`; `post.py` decides whether to send text or an image
- The history list also reports `kind`, `mime` and `size`; the database gains four columns automatically
- `client/requirements.txt` now includes `pillow`

## [0.6.0] - 2026-11-20
### Added
- Device pairing: `server/pair.py` creates a 6-digit code (2 minutes, single use); `POST /api/v1/devices/pair` exchanges it for a personal token; only a hash of the token is stored
- Authentication: every data endpoint requires `Authorization: Bearer <token>`; the WebSocket requires the token as its first message
- Pairing screen on the tablet page; the token is kept in the browser
- Laptop client settings in `~/.config/clipbridge/client.json`; `client/register.py`; `client/config.py`
- `server/devices.py` (list and remove devices) and `DELETE /api/v1/devices/me` ("Forget this device")
- `Origin` and `Host` checks on the WebSocket handshake
- TLS: `scripts/make-cert.sh` issues a certificate from a private mkcert CA; the server runs over HTTPS and WSS
### Changed
- Plain HTTP is no longer served (breaking): all clients use `https` / `wss`
- `post.py` and `receive.py` send the device token; the server address comes from the settings file
- Server service issues a fresh certificate before every start

## [0.5.0] - 2026-11-19
### Added
- WebSocket endpoint `WS /api/v1/sync`: pushes `{"seq": n}` when a new item is accepted and once on connect
- Connection status ("connected / reconnecting") on the tablet page
- Limit of 20 simultaneous WebSocket clients
- `client/requirements.txt` and a separate virtual environment for the receiver
### Changed
- Tablet page and `client/receive.py` use WebSockets instead of polling, with exponential backoff on reconnect
- `clipbridge-receiver.service` runs with the client virtual environment

## [0.4.0] - 2026-11-19
### Added
- History: the last 50 text items are stored in SQLite and survive server restarts
- `GET /api/v1/history` (list with previews) and `GET /api/v1/history/{seq}` (full text)
- History list on the tablet page; tapping an item loads it into the box
### Changed
- The latest text is now stored in the database instead of memory
- Server unit file uses `UMask=0077` so the database is private to the user

## [0.3.0] - 2026-11-17
### Added
- Tablet → laptop: editable box and "Send to laptop" button on the page
- `client/receive.py`, which writes new text to the laptop clipboard with `wl-copy`
- `clipbridge-receiver` systemd service
- Loop prevention: the server ignores unchanged text and the receiver skips text already in the clipboard

## [0.2.0] - 2026.11.17
### Added
- systemd user services for the server (`clipbridge-server`) and the clipboard watcher (`clipbridge-watcher`)
- Unit files kept in the repo under `systemd/`
- Auto-start at login, automatic restart on failure, logs via `journalctl --user`

## [0.1.0] - 2026.11.17
### Added
- FastAPI server with endpoints to post and fetch the latest text
- Web page that shows the latest text with a Copy button
- Linux (Wayland) watcher that sends copied text to the server

