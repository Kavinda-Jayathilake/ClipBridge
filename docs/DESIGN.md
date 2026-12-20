# ClipBridge — Design

**Version:** 0.10.0 (same number as the software; see `CHANGELOG.md`)  
**Date:** 20 December 2026  
**Repository status:** private

> Guiding rule: *first do it, then do it right, then make it better.*
> Build one small step at a time. Every step must work before the next one starts.

> Version rule: this document and the software always share one version number. When a step is released, bump both and add an entry to `CHANGELOG.md` and to section 11 below.

---

## 1. Purpose

I search on my Linux laptop but take my notes on an Android tablet, and both of them get their internet from my phone's hotspot. Every link or snippet I found on the laptop had to reach the tablet in some roundabout way, and the same in the other direction. ClipBridge fixes that: copy on one device, paste on the other, over the local network, with no cloud service involved.

The longer-term goal is a tool that is useful to anyone with the same problem, released later as an open-source project under the MIT licence. ClipBridge is a personal project and its focus is **Linux laptops** (Arch and Fedora today, more distributions as far as practical) and **Android**. Other systems such as Windows and macOS are not planned; the clipboard code is split into backends (4.2) so that anyone who needs another system can add one themselves.

---

## 2. Current scope (v0.10.0)

| Included | Not included yet |
|---|---|
| Text and images (PNG, JPEG, WebP, GIF; up to 10 MB each) | Other content types (files, rich text); keeping GIF animation on the clipboard |
| Both directions: laptop ↔ tablet (the tablet sends by pasting into the page and tapping Send, or by choosing / pasting an image) | Automatic sending from the tablet (not possible on Android 10 and newer; the app sends with a one-tap Quick Settings tile, see 4.7) |
| Last 50 items (text and images) kept on the server and listed on the tablet page | Browsing or picking history items from the laptop |
| Browser page on the tablet, and a native Android app (pairing, automatic receiving in the background, one-tap sending, text and images) | Android versions below 13; iOS |
| WebSocket push notifications: instant updates, automatic reconnect | |
| Device pairing with a 6-digit code; per-device tokens; every data endpoint and the WebSocket require a token | Token expiry or rotation; per-device permissions |
| Device list and removal from the laptop; "Forget this device" on the tablet | QR-code pairing |
| WebSocket `Origin` and `Host` checks | A `Host` check on the plain HTTP endpoints |
| TLS (HTTPS / WSS) with a private local certificate authority; the Android app trusts only that CA, confirmed by comparing a fingerprint at pairing | Pinning to one server certificate (the app pins the CA instead) |
| Image limits: type check on the real bytes, size, pixel count and total storage | Rate limits on uploads |
| Wayland laptop with a wlroots compositor (Hyprland, Sway and others) and `wl-clipboard`; install script for Arch and Fedora | GNOME, X11 sessions, KDE Plasma 6.5 and newer; Debian, Ubuntu and Kali packages; Windows and macOS (not planned) |
| The Android app finds the laptop by itself (mDNS) and finds it again when its address changes; manual address entry stays as a fallback | Discovery in the browser page and in the laptop clients; networks that filter multicast or isolate devices (section 8) |
| systemd user services, controlled with the `clipbridge` command (start, stop, restart, status, logs, pair); not started at login unless the user turns that on | Settings file for the server (limits, port) |
| Laptop installer and uninstaller (`scripts/install.sh`, `scripts/uninstall.sh`) that ask before they use `sudo` | Other package families |
| Android app with a step-by-step setup guide and a simple home screen | Showing the history in the app |
| Laptop client settings file (`client.json`) | |
| Signed release APK for sideloading | A store listing; automatic updates |

> **0.8.0:** the Android app (folder `android/`) is described in section 4.7. The server gained one public endpoint for the CA certificate (4.1, section 5); everything else on the server is unchanged.

> **0.9.0:** the laptop announces itself on the local network and the Android app finds it by name (4.8). The certificate also lists the laptop's `.local` name, and the app checks that name, so a changed IP address no longer breaks trust or needs a new pairing. The app is now built as a signed release APK (4.9).

> **0.10.0:** the laptop installs with one script and is controlled with one command (4.10); the clipboard code is split into backends (4.2); the Android app gets a step-by-step setup guide, a simple home screen, a fixed colour theme and its own icon (4.7). The plan to support Windows was dropped; the focus is Linux.

---

## 3. Architecture

```
 Laptop (Arch Linux, Hyprland)                        Tablet (Android)
┌──────────────────────────────┐                  ┌────────────────────┐
│ wl-paste --watch             │                  │ Browser            │
│    │ runs on each change     │                  │ https://<ip>:8000  │
│    ▼                         │                  │    │ WebSocket     │
│ client/post.py ──POST──┐     │                  │    ▼               │
│                        ▼     │   phone hotspot  │ shows text / image,│
│ server/main.py (FastAPI) ◄───┼──── TLS + token ─┼─ Copy / Send ──────┤
│  last 50 items + image files │                  │ History list       │
│  paired devices (hashes)     │                  └────────────────────┘
│                        ▲     │
│ client/receive.py ─WSS─┘     │
│    │ new item → wl-copy      │
│    ▼ laptop clipboard        │
└──────────────────────────────┘
```

Laptop → tablet: the user copies text or an image on the laptop → `wl-paste --watch` notices the change → runs `post.py`, which looks at what the clipboard offers and sends the text or the image to the server over HTTPS with its token → the server stores it and pushes a notification over the WebSocket → the tablet page fetches the new item and shows it → the user taps Copy (or Copy image).

Tablet → laptop: the user pastes or types text in the tablet page and taps Send, or chooses / pastes an image → the page posts it to the server → the server pushes a notification → `receive.py` fetches the latest item and puts it into the laptop clipboard with `wl-copy` (images are converted to PNG first).

History: the server stores every new item (up to 50, text and images together). The tablet page lists them with a short preview or an image label; tapping one loads it into the page, where it can be copied or (for text) sent to the laptop.

Notifications: the WebSocket carries only a small message, `{"seq": n}`. The content itself is always fetched over ordinary HTTPS. A client that connects (or reconnects) gets the current `seq` straight away, so it catches up on what it missed.

Pairing: on the laptop, `server/pair.py` prints a 6-digit code valid for 2 minutes. The new device sends the code to `POST /api/v1/devices/pair` and receives a long random token, shown only once. The server keeps only a hash of the token. From then on the device sends the token with every request.

Trust: the laptop runs a private certificate authority (mkcert). The server's certificate is signed by it, and the CA's public certificate is installed on the tablet and the laptop, so both verify the server without warnings.

Discovery (see 4.8): the server announces `_clipbridge._tcp` over mDNS with its host name. The Android app can list the laptops it hears, remembers the name of the one it paired with, and searches for that name again when its saved address stops working.

Android app (see 4.7): a foreground service keeps a WebSocket open and writes each new item (text or image) into the tablet clipboard automatically. Sending from the tablet is one tap on a Quick Settings tile, because Android only lets the app that has input focus read the clipboard. The app trusts only the CA it received and the user confirmed during pairing.

---

## 4. Components

### 4.1 Server — `server/main.py`
- Python + FastAPI, run with uvicorn on `0.0.0.0:8000`, **HTTPS only** (since 0.6.0).
- Stores items in a SQLite database, `server/clipbridge.db`, using Python's built-in `sqlite3`. Table `items(seq, text, created_at, kind, mime, size, sha256)`; `kind` is `text` or `image`. Images keep only their metadata in the table and an empty `text`; the bytes are files (see 4.6). The 0.7.0 columns are added to an existing database automatically.
- `seq` is an `AUTOINCREMENT` number, so it is never reused, even after old items are deleted or the server restarts.
- A new text item is added only when its text differs from the latest item; a new image item only when its SHA-256 hash differs from the latest image (this avoids duplicates and ends echo loops).
- Keeps the latest 50 items (`MAX_HISTORY`), text and images together; older ones are deleted as new ones arrive.
- Rejects text longer than `MAX_CHARS` (100,000 characters) with HTTP 413.
- A lock around writes keeps the "is it new?" check and the insert consistent when two requests arrive together.
- The database file is created with owner-only permissions (`chmod 600` in code, plus `UMask=0077` in the service).
- History and the latest item survive server restarts.
- **Authentication (since 0.6.0):** a FastAPI dependency, `require_device`, checks the `Authorization: Bearer <token>` header on every data endpoint and answers `401` with `WWW-Authenticate: Bearer` otherwise. The page (`/`) and the pairing endpoint are open.
- **CA endpoint (since 0.8.0):** `GET /api/v1/ca` returns the CA's public certificate as PEM text, without a token, so a new device can fetch it before it trusts anything. `server/cainfo.py` reads it from `~/.config/clipbridge/certs/ca.pem` and refuses to serve a file that contains a private key or more than one certificate.
- **Discovery (since 0.9.0):** at startup the server announces itself over mDNS and withdraws the announcement when it stops (4.8). The HTTP API is unchanged.
- **WebSocket `/api/v1/sync`:**
  - Keeps the connected clients (socket → device) and sends each one `{"seq": n}` after every newly accepted item, and once right after the client authenticates.
  - **Authentication:** the first message must be `{"token": "..."}` and must arrive within 5 seconds, otherwise the server closes the socket with code 1008. Sockets that have not authenticated yet count toward the client limit.
  - **Handshake checks:** the `Host` header must be `localhost`, an IP address or a name listed in `CLIPBRIDGE_ALLOWED_HOSTS` (blocks DNS rebinding), and a browser `Origin` header must match the `Host` (blocks cross-site WebSocket hijacking). A missing `Origin` is allowed, because non-browser clients such as `receive.py` do not send one. Refused handshakes are closed with code 1008.
  - Before each notification the server checks that the device still exists; a removed device is disconnected.
  - The notification is sent only after the database transaction has been committed, so a client that reacts to it always finds the new item.
  - Limits: at most 20 simultaneous connections (extra ones are closed with code 1013); a client that does not accept a message within 2 seconds is dropped.
  - Messages sent by clients after authentication are ignored; the channel is push-only.
  - A failed notification never fails the upload. Text uploads run in worker threads and image uploads in the async event loop; both notify only after their database transaction has committed.

### 4.2 Laptop clients — `client/post.py`, `client/receive.py`, `client/register.py`, `client/watch.py` and the clipboard backends (`client/clip.py`, `client/backend_wayland.py`)
All of them read their settings from `client/config.py`, which loads `~/.config/clipbridge/client.json` (server address, device ID, token). That file is created by `register.py` with owner-only permissions (`0600`, folder `0700`). A missing, empty or broken file is treated as "no settings yet" instead of crashing.

**Clipboard backends (since 0.10.0; `wlclip.py` was split in two):**
- **`backend_wayland.py`** holds the five functions that talk to `wl-paste` and `wl-copy`: list the formats the clipboard offers, read text, read an image (never more than the limit it is given), write text, write an image.
- **`clip.py`** chooses the backend and holds everything that does not depend on the system: the limits and type lists, `has_text`, `pick_image_type`, `to_png` (JPEG, WebP and GIF to PNG with Pillow) and the "just applied" marker that keeps the receiver's own writes from being sent back. The backend is chosen in this order: the environment variable `CLIPBRIDGE_BACKEND`, the key `backend` in `client.json`, the session (`XDG_SESSION_TYPE=x11` gives `x11`, `WAYLAND_DISPLAY` gives `wayland`, `DISPLAY` gives `x11`), and `wayland` as the default. Only the names in `KNOWN_BACKENDS` (`wayland`, `x11`) are accepted, so a setting cannot make the program import an arbitrary file. A backend that does not exist yet (`x11`) stops with a clear message.
- **`watch.py`** starts the watcher for the chosen backend. On Wayland it replaces itself with `wl-paste --watch <python> post.py`. Other backends will get a watcher of their own; it stops with a clear message until then.
- A new system is supported by adding `backend_<name>.py` with the same five functions, plus a watcher branch in `watch.py`.

**`post.py`:**
- Started by `watch.py`, which the `clipbridge-watcher` service runs (see 4.4); on Wayland that is `wl-paste --watch python <repo>/client/post.py` (no `--type`, so it reacts to every clipboard change, not just text). The sending logic is the function `send_current()`, so a watcher for another backend can call it directly instead of starting a process for every change.
- Reads and discards what `wl-paste` pipes in, and asks `clip.py` what the clipboard offers:
  1. any plain text (`text/plain…`, or the X11 names `UTF8_STRING`, `STRING`, `TEXT`) → send the **text**;
  2. otherwise an image (PNG, then JPEG, WebP, GIF in that order of preference) → send the **image**, if it is 10 MB or smaller;
  3. anything else (file lists and so on) → ignore.
  Text wins when both are offered, which keeps text copied from web pages and spreadsheets working.
- An image whose bytes are the ones the receiver just wrote (within 60 seconds) is not sent back.
- Sends with the token in the `Authorization` header, using only Python's standard library (`urllib`), so it needs no virtual environment. HTTPS certificates are verified against the system trust store.
- On failure, prints a message to stderr and exits without crashing.

**`receive.py`:**
- Connects to `wss://…/api/v1/sync`, sends the token as the first message, and then fetches `/api/v1/latest` over HTTPS right after connecting and on every notification.
- On first contact it only remembers the current `seq` and does not touch the clipboard.
- For a **text** item that is not empty and differs from the current laptop clipboard, it writes the text with `wl-copy`.
- For an **image** item it skips the write if the clipboard already holds an image with the same hash; otherwise it downloads the image, converts JPEG, WebP and GIF to PNG, notes the resulting bytes (so `post.py` will not echo them), and writes them with `wl-copy --type image/png`.
- **Why PNG:** `wl-copy` offers only one format, and many applications (browser uploads, chat apps) only accept `image/png` from the clipboard. A JPEG offered alone could not be pasted there. The server keeps the original; only the laptop clipboard copy is converted.
- Conversion uses Pillow: it applies the camera's EXIF rotation, keeps only the first frame of animated images, refuses pictures over 100 million pixels, and falls back to the original bytes if Pillow is missing or the conversion fails.
- If the connection fails or drops, it retries with exponential backoff (1 s, 2 s, 4 s, ... up to 15 s) and catches up after reconnecting. It re-reads the settings file on every attempt, so a new pairing is picked up without a restart.
- Needs the `websockets` and `pillow` libraries, so it runs in its own virtual environment (`client/.venv`, packages listed in `client/requirements.txt`).
- Started by the `clipbridge-receiver` service (see 4.4).
- **Loop prevention:** writing to the clipboard triggers `post.py`, which would send the same content again. For text the server ignores text identical to the latest, so `seq` does not change; the receiver also skips the write when the clipboard already holds that text. For images the server ignores an identical hash, and because the converted PNG differs from the stored original, the receiver also leaves a short-lived marker (`~/.cache/clipbridge/applied.json`, owner-only) that `post.py` checks.

**`register.py`:**
- Asks for the pairing code, sends it with the laptop's host name to `POST /api/v1/devices/pair` and saves the returned token in `client.json`.
- Optional argument: the server address (default from the settings file or `https://localhost:8000`).

### 4.3 Tablet page — served by the server at `/`
- A single HTML page with a pairing screen, and (once paired) an image panel, an editable text box, **Send to laptop**, **Copy**, **Send an image…** and **Copy image** buttons, a history list, a message line, a connection status line and a **Forget this device** link.
- **Pairing screen:** shown when the browser has no token. The user types the 6-digit code and a device name. The returned token is stored in the browser's `localStorage`, which belongs to the page's address.
- Every request carries the token. A `401` answer means the token is no longer valid, so the page forgets it and shows the pairing screen again.
- Opens a WebSocket to `/api/v1/sync` and sends the token as its first message (browsers cannot set headers on a WebSocket, and a token in the URL could end up in logs). Each notification makes the page fetch `/api/v1/latest` and show the item when `seq` changed, but not while the user has the text box focused (so typing is not overwritten).
- The status line shows "connected" or "reconnecting". On disconnect the page reconnects with exponential backoff (1 s up to 15 s).
- Because a notification can arrive while the user is typing, the page also re-checks the latest item when the box loses focus, when the tab becomes visible again, and after every reconnect.
- **Text:** **Send to laptop** posts the box content to `POST /api/v1/text`. **Copy** uses the modern clipboard API (the page is a secure context over HTTPS) and falls back to `document.execCommand('copy')`.
- **Images (added in 0.7.0):**
  - An image cannot be loaded with a plain `<img src>`, because that request cannot carry the token. The page fetches the bytes with the token and shows them from a browser-memory object URL.
  - **Copy image** writes the picture to the tablet clipboard with the Clipboard API, which only accepts PNG, so other formats are first redrawn as PNG on a canvas (an animated GIF becomes its first frame). If the browser refuses, the page asks the user to long-press the image and choose Copy image. **Save** downloads the picture.
  - **Send an image…** opens the file picker or camera. The page checks the type (PNG, JPEG, WebP, GIF) and the 10 MB limit before uploading the raw bytes to `POST /api/v1/image`. Pasting an image into the page (long-press, Paste) uploads it too, where the keyboard passes the image on.
  - A message line reports the result ("Image sent to laptop.", "Image too large.", and so on).
- **History list:** reloaded whenever `seq` changes. Each entry shows the time and a short preview, or "image · size" for pictures. Tapping an entry fetches it into the page. This does not change which item is the latest.
- **Forget this device** calls `DELETE /api/v1/devices/me` (so the server removes the device record) and then clears the token from the browser.
- The history list is built as plain text (`textContent`, never `innerHTML`), so copied text that contains HTML or script cannot run inside the page.

### 4.4 Services — `systemd/`
- The three files in `systemd/` are **templates**: they contain `@REPO@` where the repository's path goes. `scripts/install.sh` fills it in and writes the finished files to `~/.config/systemd/user/` (4.10).
- `clipbridge-server.service` runs the FastAPI server with the venv's uvicorn on `0.0.0.0:8000` with `--ssl-keyfile` and `--ssl-certfile`; restarts on failure; `UMask=0077` so files it creates are private to the user. `ExecStartPre=-…/scripts/make-cert.sh` issues a fresh certificate for the laptop's current addresses on every start (the leading `-` means a certificate problem does not stop the server).
- `clipbridge-watcher.service` runs `client/watch.py`; always restarts (after 3 seconds), so it recovers if it starts before the Wayland session is ready, and starts after the server.
- `clipbridge-receiver.service` runs `client/receive.py` with the Python from `client/.venv`; always restarts, and starts after the server.
- All three are user services (`systemctl --user ...`). **Since 0.10.0 they are not enabled at login:** the installer leaves that off, because the user does not want background services running all day. `clipbridge start` and `clipbridge stop` turn ClipBridge on and off, and `clipbridge autostart on` enables the services at login for anyone who wants that.
- Wayland variables: `clipbridge start` hands `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR` and `XDG_CURRENT_DESKTOP` from the terminal to the systemd user environment before it starts the services. With autostart the compositor must do it; on Hyprland `dbus-update-activation-environment` in the Hyprland config (`clipbridge autostart on` prints the line).
- Control and logs: the `clipbridge` command (4.10); `clipbridge logs`, or `journalctl --user -u <service> -f`.

### 4.5 Security components (added in 0.6.0)
- **`server/auth.py`:** the pairing and device logic. Tables `devices(device_id, device_name, token_hash, created_at, last_seen)` and `pairing_codes(code_hash, expires_at)` live in the same SQLite file as the items.
  - Pairing codes: 6 random digits, valid for 2 minutes, single use, only one outstanding at a time (creating a new code discards the old one). After 5 wrong guesses all outstanding codes are deleted, so a new one must be created on the laptop.
  - Tokens: 256 random bits, shown once. Only their SHA-256 hash is stored; verification hashes the presented token and looks the hash up.
  - `last_seen` is updated at most once a minute per device.
- **`server/pair.py`:** run on the laptop to print a pairing code. Pairing can only be started by someone who can run commands as the laptop's user. Since 0.8.0 it also prints the SHA-256 fingerprint of the CA certificate, which the user compares with the one the Android app shows.
- **`server/devices.py`:** `list` shows paired devices (times converted to the laptop's local time for display; they are stored in UTC); `remove <id-prefix>` deletes one.
- **`server/cainfo.py` (0.8.0):** reads `ca.pem` (the CA's public certificate; since 0.9.0 `scripts/make-cert.sh` copies it from `$(mkcert -CAROOT)/rootCA.pem` into the certs folder), checks that it holds no key, and computes the fingerprint (SHA-256 of the DER form, written `AB:CD:...`). The same format is used by `pair.py` and the app.
- **`scripts/make-cert.sh`:** asks mkcert for a server certificate listing `localhost`, `127.0.0.1`, `::1`, the host name, the host name with `.local` (since 0.9.0) and the laptop's current global IPv4 addresses. Since 0.9.0 it also copies the CA's public certificate to `ca.pem` in the same folder. Key and certificate are stored in `~/.config/clipbridge/certs/` (outside the repository, key mode `0600`).
- **Certificate authority (mkcert):** created with `mkcert -install`. The CA's public certificate is installed on the tablet as a user CA certificate (and its SHA-256 fingerprint compared with the laptop's after transfer). The Android app does not need this installation: it stores the CA itself (see 4.7). The CA's **private key stays in mkcert's folder on the laptop and must never be copied or committed**: whoever holds it can create certificates that the laptop and tablet will trust for any site.

### 4.6 Image handling (added in 0.7.0)
The image logic is in `server/images.py` (limits, type and size checks, paths) and `server/main.py` (endpoints and database).

**Limits (constants in `server/images.py`):**

| Limit | Value | Why |
|---|---|---|
| Formats | PNG, JPEG, WebP, GIF | Common formats that browsers and Android handle. No SVG: it can contain script. |
| Size per image | 10 MB | Fits screenshots and typical photos; bounds memory, disk and transfer time. |
| Pixels per image | 40 megapixels (width × height) | A tiny file can claim enormous dimensions and exhaust memory when decoded; a 12 MP phone photo fits easily. |
| Total stored images | 200 MB | 50 history items of 10 MB each could otherwise fill the disk. Oldest images are dropped first. |

**Upload pipeline (`POST /api/v1/image`):**
1. The token is checked. The body is the raw image bytes (no Base64, no JSON).
2. A `Content-Length` over the limit is refused immediately; the body is streamed to a temporary file in `server/data/images/tmp/` chunk by chunk while its SHA-256 hash and size are computed, and the upload is cut off as soon as it passes 10 MB (this also catches a lying `Content-Length`). The picture is never held in memory.
3. The type is decided from the file's first bytes (its "magic number"), never from the `Content-Type` header or a file name. Anything that is not PNG, JPEG, WebP or GIF is refused with `415`.
4. The width and height are read from the file header without decoding the picture (for each of the four formats). An unreadable header is refused with `415`, and more than 40 megapixels with `413`.
5. Under the write lock, in one transaction: an upload identical to the latest image changes nothing; otherwise the file is moved to its final place, a row is inserted, history is cut to 50 items, the total-size cap is applied (oldest image rows first) and files no longer referenced are deleted.
6. After the commit the server notifies the WebSocket clients.
- Any failure or disconnect removes the temporary file; leftovers of a crash are deleted at server start.

**Storage:** files live in `server/data/images/` (folder mode `0700`, files `0600` through the service umask), named `<sha256>.<ext>`, so the same picture is stored once however many items refer to it. A file is deleted only when no retained item refers to it, whether the item was pushed out by a new image or by a new text. File names never come from the client, so there is no path traversal. The folder is ignored by git (`server/data/`).

**Serving (`GET /api/v1/history/{seq}/content`):** requires a token and answers only for image items. The response is sent with `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox` and `Cache-Control: private, no-store`, so a crafted file cannot be taken for a web page and private pictures are not cached.

### 4.7 Android app (added in 0.8.0)
Kotlin with Jetpack Compose, in `android/`, package `io.github.kavindajayathilake.clipbridge`, minimum Android 13 (API 33). It uses only the platform HTTP classes and one library, OkHttp, for the WebSocket.

**What Android allows (measured 10 Dec 2026 on a Samsung Galaxy Tab S9 FE, Android 16, One UI 8.5):**

| Experiment | Result |
|---|---|
| Read the clipboard on a button tap while the app is open | Works. No "pasted from clipboard" popup was seen. |
| Clipboard-change listener | Only the app that has input focus is notified. A copy made in another app, including in the other half of split-screen, does not reach the listener. A copy made inside the app does, but the callback arrives **twice** for one change. |
| Write the clipboard 10 seconds after leaving the app | Works; the text could be pasted in another app. |
| Transparent activity that reads the clipboard when it gets window focus | Works when launched from `adb` and from a Quick Settings tile. No visible flicker. It also works while the activity is not exported. |
| Quick Settings tile | One UI did not list the custom tile in its edit screen. It can be added with `adb shell cmd statusbar add-tile`, and, in the finished app, with the system's own "add tile" prompt. |

**Design that follows from this:**
- **Laptop → tablet is automatic.** A foreground service writes each new item into the tablet clipboard.
- **Tablet → laptop is one tap.** The tile **Send clipboard** starts a transparent activity that reads the clipboard while it has focus, uploads text or an image, and closes.
- **Repeated change events and echoes are ignored** by comparing with the last item the app itself sent.

**Files (all in the app package):**

| File | Job |
|---|---|
| `MainActivity.kt` | Shows the setup guide until the tablet is paired, and the home screen afterwards. |
| `Onboarding.kt` | The setup guide (since 0.10.0), one job per screen: **1 Welcome** (only the very first start; tapping **Get started** also asks Android to add the Send tile), **2 Find your laptop** (the list from mDNS, "Search again", or **Type the address myself**), **3 Is this your laptop?** (downloads the CA by itself and shows its fingerprint in four lines to compare with `clipbridge pair`; "Yes, they are the same" or "No, they are different", which stops), **4 Enter the pairing code** (six digits, errors shown under the box). |
| `HomeScreen.kt` | The screen of a paired tablet (since 0.10.0): a dot (green while the sync is live, grey otherwise) and the laptop's IP address; a round **Fetch** button, then a round **Copy** button and the text; a red round **Forget** button that asks for confirmation. It starts the background service and asks for the notification permission. If the server no longer knows the tablet, the app returns to the guide. |
| `theme/` | A fixed teal colour scheme in light and dark (it does not use the wallpaper colours); the colours are all in `Color.kt`. |
| `Trust.kt` | Parses the CA (it must be a CA certificate), computes its fingerprint, and builds a TLS context that trusts **only** that CA. A second context that trusts anything exists only for downloading the public CA certificate. Since 0.9.0 it also checks that the server certificate lists the laptop's name (for example `Arch.local`) when the laptop was chosen from the discovery list. |
| `Store.kt` | Server address, token, CA certificate and (since 0.9.0) the laptop's name in the app's private storage. `allowBackup` is off so they are not copied to a cloud backup. Since 0.10.0 a "welcome already shown" flag lives in a separate preferences file, so **Forget** does not erase it. |
| `Api.kt` | HTTPS calls: pair, forget, latest, send text, send image, download image, fetch CA. All use the pinned CA, except the CA download, which since 0.10.0 does not even check that the address matches the certificate (see Pairing and trust). |
| `SyncClient.kt` | WebSocket loop with the pinned CA: token as the first message, `{"seq": n}` notifications, reconnect with backoff (1 s up to 15 s). Since 0.9.0 it reads the address again on every attempt and, after two failed attempts in a row, asks the service to look for the laptop's new address (4.8). |
| `SyncService.kt` | Foreground service (type `remoteMessaging`, with a notification that opens the app). Applies each new item: text with `setPrimaryClip`; an image is downloaded to `cache/clip/` and put on the clipboard as a `content://` address from a `FileProvider`. Only the newest image file is kept. |
| `SendTileService.kt`, `QuickSendActivity.kt` | The tile and the transparent activity. The activity is not exported. For an image it copies the bytes (at most 10 MB) into `cache/upload/`, computes the SHA-256, closes, uploads, and deletes the temporary file. |
| `ClipBridgeApp.kt` | Loads the stored CA (and the laptop's name) when the process starts, so the tile and the service work without the screen. |
| `Discovery.kt` | (0.9.0) Browses `_clipbridge._tcp` with Android's `NsdManager`; finds a laptop by its name; saves a new address when the laptop moved. |

**Pairing and trust:**
1. The user picks the laptop from the list (or types its address). At step 3 the app downloads the CA's public certificate from `GET /api/v1/ca`. This is the only request made without verifying the server, and it carries no secret. Since 0.10.0 it does not check the address against the certificate either: the certificate lists the addresses the laptop had when the server started, and the address may have changed since (found 19 Dec 2026, see section 7). The fingerprint comparison is what proves it is the right laptop.
2. The app shows the certificate's fingerprint. `clipbridge pair` prints the same fingerprint on the laptop. Only if the user sees that they match does the user tap **Yes, they are the same**; **No, they are different** stops with a warning.
3. The app stores the CA and, from then on, trusts only it. The code screen can only be reached after a CA is trusted. The pairing code and the token travel only over connections verified against that CA, and, for a laptop chosen from the list, against its name (4.8).
4. **Forget** (after a confirmation) removes the device on the server and deletes the token and the CA from the app, and the guide starts again at "Find your laptop".

**Syncing:**
- The first `seq` after connecting only records the current item, so starting the app never overwrites what was just copied (as in `receive.py`).
- Text is written to the clipboard unless it equals the text the tile just sent. An image is downloaded and written unless its SHA-256 equals the image the tile just sent.
- Permissions: internet, foreground service (remote messaging), notifications. Cleartext traffic is off; the network configuration trusts system CAs only, and the pinned CA is applied in code.

**Look and feel (since 0.10.0):** a four-step guide, then one simple screen. The Send tile is added from the welcome screen, which shows only once. The launcher icon is two white arrows pointing opposite ways on teal, as an adaptive icon with a single-colour version for Android's themed icons (`res/drawable/ic_launcher_*.xml`). Icons inside the app are drawn from Material icon path data in `HomeScreen.kt`, so no icon library is needed (with R8 off it would make the APK much larger).

### 4.8 Discovery (added in 0.9.0)
The app used to remember the laptop's IP address, and that address changes with every network. The laptop now announces itself and the app looks for it.

**Announcement (`server/discovery.py`):** uses the `zeroconf` package. Service type `_clipbridge._tcp.local.`, instance name `ClipBridge on <host>`, port 8000, and two text records: `v` (the software version) and `host` (`<host>.local`). The server announces when it starts and withdraws the announcement when it stops. Every 10 seconds it compares the laptop's non-loopback IPv4 addresses with the announced ones and announces again if they changed. IPv4 only. `scripts/browse.py` lists what is announced, for testing.

**Finding (`Discovery.kt`):** **Find laptops** in the app lists the laptops heard during 8 seconds. Choosing one fills in its address and remembers the `host` record as the laptop's name. When the saved address stops working (two failed connection attempts in a row), the service searches for up to 6 seconds for an announcement with that name, saves the new address and reconnects, with no new pairing. A laptop paired by typing an address has no stored name and is not searched for.

**Certificate and name check:** `make-cert.sh` adds `<host>.local` to the certificate. For a laptop chosen from the list, the app checks that this name is in the certificate (DNS names or IP addresses, ignoring case) instead of checking the address in the URL, which is an IP address that changes. The CA is still the root of trust: the certificate must also be signed by the pinned CA. A laptop paired by typing an address keeps the normal check against the address typed.

**What mDNS does not give:** the announcement is not authenticated, and some networks filter multicast (section 8). The app never trusts an announcement for anything beyond "try this address"; the certificate and the pinned CA decide whether the connection is accepted.

### 4.9 Release build (added in 0.9.0)
- **Signing:** the release APK is signed with a key made with `keytool` (RSA 4096, valid 10,000 days). The key (`clipbridge-release.jks`) and a `keystore.properties` file with its passwords live in `~/.config/clipbridge-signing/`, outside the repository. `android/app/build.gradle.kts` reads that file from the home folder; if it is missing, the release build is unsigned instead of failing with a secret in the repository.
- **The key is the app's identity.** Android installs an update only if it is signed with the same key as the installed app. If the key is lost, everybody has to uninstall and pair again; if it leaks, someone else can publish "updates" that Android accepts. It must never be committed or shared, and a backup is kept off the laptop.
- **Fingerprint of the signing certificate (SHA-256):** `d3f58e4496abae0abd56a46bfe7e310c69a2b88883e50b6c4a5a59f07bea3fdc`. Anyone can compare it with the output of `apksigner verify --print-certs app-release.apk`.
- **Version:** `versionName` equals the software version (0.10.0). `versionCode` goes up by one at every release (10 for 0.10.0), because Android refuses to install a lower number over a higher one.
- **Shrinking is off.** The Android Studio template of this Gradle plugin version sets `optimization { enable = true }` for release builds, which turns on R8 (renaming and shrinking of `androidx`, `kotlin` and `kotlinx` classes). The first release APK crashed when the screen opened (`IllegalAccessError` on a Kotlin coroutines class that R8 had renamed), while the debug build worked. The setting is now `optimization { enable = false }`. The older `isMinifyEnabled` switch has no effect with this plugin.
- **Build:** `./gradlew assembleRelease` in `android/` gives `app/build/outputs/apk/release/app-release.apk`; check it with `apksigner verify --print-certs`.
- **Installing:** the APK is installed by sideloading (Android asks the user to allow installing from this source). The debug build used during development has a different key, so it must be uninstalled first (use **Forget this device** before that).

### 4.10 Installer and the `clipbridge` command (added in 0.10.0)
Friends should not have to follow a list of commands, so the laptop side installs with one script and is controlled with one command.

**`scripts/install.sh`** (run as a normal user; it refuses to run as root):
1. Reads `/etc/os-release` (`ID` and `ID_LIKE`) to find the family, Arch or Fedora. Anything else stops with a plain message. It warns when the session is not Wayland or the desktop is GNOME, because the watcher cannot work there (section 8).
2. Checks for `wl-paste`, `mkcert`, `python3`, `certutil` and `ip`, and prints the exact `sudo pacman -S --needed ...` or `sudo dnf install ...` for what is missing. It asks `[y/N]` before it runs anything with `sudo`; it never uses `sudo` silently.
3. Builds `server/.venv` and `client/.venv` from the requirements files.
4. Makes sure the mkcert CA is in the system trust store (it explains first and asks before `mkcert -install`), runs `scripts/make-cert.sh`, writes the three unit files from the templates (it stops if the repository path contains spaces or characters that systemd treats specially), reloads systemd and restarts the services that were already running. It does **not** enable anything at login.
5. Waits for the server to answer, checks that the laptop trusts its certificate, pairs the laptop's own client automatically if `client.json` has no token yet (a pairing code is made with `server/auth.py` and handed to `client/register.py`), and links `~/.local/bin/clipbridge`. If the server was not running before, it is stopped again.
6. Prints, in plain words, how to add a phone or tablet.
It does only what is missing, so it can be run again at any time. For tests, `OS_RELEASE` and `CLIPBRIDGE_URL` replace the os-release file and the server address.

**`scripts/clipbridge`** (linked as `clipbridge`): `start`, `stop`, `restart`, `status`, `logs`, `pair` (prints the pairing code and the CA fingerprint; it warns if ClipBridge is not running) and `autostart on|off`.

**Stale certificate:** the server's certificate lists the addresses the laptop had when the server started, and `systemctl start` does nothing while the server is running. When the laptop's address changes (for example the Wi-Fi card reconnects), the running server therefore keeps a certificate without the new address. `clipbridge start` and `clipbridge pair` compare the certificate's addresses with the laptop's current IPv4 addresses and, if one is missing, say so and restart the server (about a second), which makes a new certificate. If nothing changed, nothing restarts.

**`scripts/uninstall.sh`:** four plain yes/no questions (pressing Enter means No): the program parts (stop the services, remove the unit files, the `clipbridge` link and both virtual environments); the clipboard history, the images and the list of paired devices; the laptop client's settings and the certificates; and the mkcert CA (it asks twice). It never removes system packages or the repository, and it says honestly when something could not be removed.

---


## 5. API (v0.10.0)

| Method | Path | Purpose | Auth | Response |
|---|---|---|---|---|
| POST | `/api/v1/devices/pair` | Exchange a pairing code for a device token. Body: `{"code": "123456", "device_name": "..."}` | pairing code | `{"device_id", "token"}`; `401` if the code is wrong or expired |
| GET | `/api/v1/ca` | The CA's public certificate (added in 0.8.0) | none | PEM text (`application/x-pem-file`); `404` if `ca.pem` is missing or invalid |
| DELETE | `/api/v1/devices/me` | Remove the calling device | token | `{"removed": true}` |
| POST | `/api/v1/text` | Send new text. Body: `{"text": "..."}` | token | `{"seq": n, "text": "..."}` (413 if too large) |
| POST | `/api/v1/image` | Send an image. Body: the raw image bytes | token | `{"seq", "kind": "image", "mime", "size"}`; `413` too large (bytes or pixels), `415` not a valid PNG, JPEG, WebP or GIF |
| GET | `/api/v1/latest` | Describe the latest item of any kind | token | `{"seq", "kind", "mime", "size", "sha256", "text"}`; `text` is present only for text items |
| GET | `/api/v1/text/latest` | Get the latest text (older endpoint, kept for compatibility) | token | `{"seq": n, "text": "..."}`; the text is empty when the latest item is an image |
| GET | `/api/v1/history` | List recent items, newest first. Optional `limit` (1–50) | token | `[{"seq", "kind", "mime", "size", "preview", "length", "created_at"}, ...]` |
| GET | `/api/v1/history/{seq}` | Get the full text of one item | token | `{"seq", "text", "created_at"}` (404 if not found) |
| GET | `/api/v1/history/{seq}/content` | Download the bytes of an image item | token | the image, with its own `Content-Type`; `404` for text items or missing files |
| WS | `/api/v1/sync` | Receive notifications about newly accepted items | token in the first message | Server sends `{"seq": n}` after authentication and after each new item. Closed with 1008 if not authenticated within 5 s or if the handshake checks fail; 1013 when 20 clients are already connected. |
| GET | `/` | Tablet web page (contains no clipboard data) | none | HTML |

- Token authentication for HTTP uses the header `Authorization: Bearer <token>`. Failures answer `401` with `WWW-Authenticate: Bearer`.
- `preview` is the first 100 characters of a text item (empty for images); `length` is the full text length, so a client can tell when the preview is cut short. `size` is the image size in bytes (0 for text).
- `created_at` is a UTC timestamp in ISO 8601 format.
- WebSocket messages never contain clipboard content, only the sequence number. Clients fetch content over HTTPS.
- The server speaks only HTTPS / WSS. Plain HTTP was removed in 0.6.0.
- The `/api/v1/` prefix is kept so the API can change later without breaking old clients.
- `GET /api/v1/ca` serves public data only. A new device cannot yet verify the server when it calls it, so its answer is checked by comparing the fingerprint with the one `pair.py` prints.
- Discovery is not part of the HTTP API: the server announces itself over mDNS (4.8).
- The API did not change in 0.10.0.

---

## 6. Decisions and reasons

| Decision | Reason |
|---|---|
| Central server on the laptop | One place decides what the latest item is; simple for 2+ devices. |
| Python + FastAPI | Quick to build, easy to read, runs on Linux. |
| Browser page instead of an Android app for now | Reaches a working result fast and avoids Android's background clipboard limits. |
| Polling until 0.4.0 | Simplest thing that works; replaced by WebSockets in 0.5.0. |
| `wl-paste --watch` for clipboard detection | Built into `wl-clipboard`; no custom Wayland code needed. |
| Clipboard code kept behind a backend (`clip.py` chooses, `backend_wayland.py` talks to `wl-clipboard`, `watch.py` starts the right watcher) | Another system gets support by adding one backend file and a watcher branch, without touching the rest. The split was checked by comparing old and new behaviour request by request. |
| Latest item kept in memory until 0.3.0 | Smallest possible first version; replaced by SQLite in 0.4.0. |
| Version history in `CHANGELOG.md`, reasons in `DESIGN.md` | Changelog says *what* changed; this file says *why*. |
| One version number for software and design document | Avoids confusion; both are bumped together at each release. |
| systemd user services | Manual start/stop/restart, automatic restart on crash, and logs through journalctl. |
| Receiver polled the server until 0.4.0 | Simplest approach that worked; replaced by WebSocket notifications in 0.5.0. |
| Loop prevention by server dedup plus receiver check | Identical content never bumps `seq`, and the receiver never rewrites a clipboard that already matches. |
| Receiver does not apply the existing item at startup | Starting the service must never overwrite what the user just copied. |
| SQLite for history (standard library, no new dependency) | Simple, a single file, survives restarts, enough for one user. |
| `seq` uses `AUTOINCREMENT` | Numbers are never reused after old rows are deleted, so "has `seq` changed?" stays reliable across restarts. |
| History list shows previews; full content is fetched on demand | Keeps responses small, as in the original design. |
| Tapping a history item does not change the latest item | Looking at old items must never overwrite the laptop clipboard by accident; the user can still press Send. |
| History rendered as plain text in the page | Clipboard content is untrusted and may contain HTML or script. |
| Database file is owner-only (`chmod 600` and `UMask=0077`) | The file holds recent clipboard content in readable form, possibly including secrets. |
| WebSocket messages carry only `seq`; content is fetched over HTTP | Keeps messages tiny and keeps one code path for fetching, as in the original design. |
| Server sends the current `seq` when a client connects | A client that was offline (sleep, restart) catches up without extra logic. |
| Notify only after the database commit | A client reacting to a notification must always find the new item. |
| Exponential backoff on reconnect (1 s up to 15 s) | Avoids a reconnect storm when the server is down or restarting. |
| Cap of 20 WebSocket clients and a 2 s send timeout | Bounded resources; one slow or dead client cannot block the others. |
| Page re-checks on blur, on tab visibility and on reconnect | Without polling, a notification received while typing would otherwise be missed. |
| Receiver runs in its own virtual environment | The standard library has no WebSocket client, so it needs the `websockets` package (and `pillow` for images); the venv keeps them separate from the system Python. |
| Pairing: a short code exchanged for a personal token per device | No long secret to type on a tablet, and each device can be revoked on its own; matches the original design. |
| Codes are 6 digits, valid 2 minutes, single use, one at a time; 5 wrong guesses wipe them | Six digits alone could be guessed; expiry and the attempt limit make guessing impractical. |
| Pairing is started from a terminal command on the laptop | Only someone who can run commands as the laptop's user can start it. |
| Tokens are 256 random bits; only the SHA-256 hash is stored | A copy of the database does not contain usable tokens; a slow password hash is unnecessary for high-entropy random tokens. |
| HTTP token in the `Authorization` header; WebSocket token in the first message | Browsers cannot set headers on a WebSocket, and tokens in URLs end up in logs and history. |
| The page is open, the data endpoints are protected | The page holds no clipboard data, and it must load to show the pairing screen. |
| Revoking: `devices.py remove`, and `DELETE /api/v1/devices/me` for "Forget this device" | Lost or retired devices must not keep working keys; removed devices are also cut off from the WebSocket. |
| `last_seen` is written at most once a minute | Avoids a database write on every request while still showing which devices are active. |
| `Origin` and `Host` checks on the WebSocket handshake | Browsers do not apply cross-site rules to WebSockets (hijacking), and a `Host` check blocks DNS rebinding. |
| A missing `Origin` is allowed | Non-browser clients such as `receive.py` send none; the token is still required. |
| TLS with a private certificate authority (mkcert), its certificate installed on the tablet | Lets the browser really authenticate the server without warnings (a self-signed certificate that users click through proves nothing), and makes the page a secure context. |
| HTTPS only; plain HTTP removed | No downgrade path, and tokens never travel unencrypted. |
| The server certificate is re-issued on every server start | It must list the laptop's current IP addresses, which change with the hotspot; the tablet trusts the CA, not each certificate. Since 0.10.0 `clipbridge start` and `clipbridge pair` also restart a running server when its certificate misses a current address. |
| The CA's private key stays on the laptop, outside the repository | Whoever holds it can impersonate any site to devices that trust the CA. |
| CA certificate copied to the tablet over the local network, then its fingerprint is compared | The copy channel is not authenticated; the fingerprint check detects tampering. |
| Laptop client settings in `~/.config/clipbridge/client.json` (mode 0600) | Removes the hard-coded address and gives the token one private place. |
| Images share the 50-item history with text | One timeline, one `seq`, and the existing notification and retention logic keep working. |
| Images are raw binary uploads, stored as files; the database holds only metadata | No Base64 growth, no large blobs in SQLite; as in the original design. |
| Files are named by their SHA-256 hash and deleted only when no retained item refers to them | The same picture is stored once, names never come from the client, and orphans are cleaned up safely. |
| The type is decided from the file's first bytes, never from the header or file name | A client can claim anything; the bytes cannot lie about being a PNG. |
| No SVG | An SVG is a document that can contain script. |
| Limits of 10 MB, 40 megapixels and 200 MB in total | Bounded memory, disk and decoding cost; a small file can still claim huge dimensions (decompression bomb), so the pixel count is read from the header. |
| The server never decodes images | Image decoders are a common source of vulnerabilities; the server only checks headers and stores bytes. |
| Images are served with `nosniff`, a locked-down CSP and `no-store` | A crafted file must not be taken for a web page, and private pictures must not be cached. |
| The watcher runs without `--type text` and `post.py` decides what to send; text wins over image | Images can only be seen if every clipboard change is examined; text-first keeps copies from web pages and spreadsheets (which offer both) as text. |
| Received images are converted to PNG on the laptop, not on the server or the tablet | Many apps only paste `image/png`, and `wl-copy` offers one format. A PNG of a photo is several times larger, which would break the upload limit if converted before sending, and the server should not decode untrusted images. |
| The receiver leaves a short-lived marker of the bytes it wrote | A converted PNG differs from the stored original, so server-side hashing alone cannot recognise the echo. |
| The tablet page fetches images with the token and shows an object URL | A plain `<img src>` request cannot carry the token. |
| The tablet converts to PNG only for its own clipboard (Copy image) | The browser Clipboard API accepts only PNG; the original is untouched. |
| Build an Android clipboard prototype before the real app | Clipboard rules differ between Android versions and vendors; it is better to measure on the real tablet than to assume. |
| Tablet → laptop through a Quick Settings tile that opens a transparent activity | Only the app with input focus can read the clipboard on Android 10 and newer; the activity gets focus for a moment and a tile can start it from any screen. Workarounds such as accessibility services or log reading would need broad permissions and are fragile. |
| Laptop → tablet automatically through a foreground service | Writing the clipboard from the background was allowed in the experiment. |
| Ignore repeated change events with the same content | The tablet reported one clipboard change twice; comparing with the last item is simple and also stops echo loops. |
| `QuickSendActivity` is not exported | Any app that could start it could make ClipBridge read the clipboard and send it. |
| The Android app pins the CA, not the server certificate | The server certificate is re-issued at every start (new IP addresses), the CA stays the same. |
| The CA's public certificate is served without a token | A new device has nothing to authenticate with yet. It is public data, and the user checks its fingerprint against the laptop (a second channel) before trusting it. |
| The one unverified request (downloading the CA) carries no secrets | An attacker who intercepts it can only supply a certificate whose fingerprint will not match. |
| The app refuses to pair until a CA is trusted | The pairing code and the token must never travel over an unverified connection. |
| Token and CA stored in the app's private storage, backup off | Android isolates the app's files, and a cloud backup would copy the token elsewhere. (Not yet encrypted with the Android Keystore.) |
| Foreground service type `remoteMessaging` | It describes passing messages between devices, and services of the usual `dataSync` type are time-limited on Android 15 and newer. |
| Images reach the tablet clipboard as a `content://` address from a `FileProvider` limited to one cache folder, and only the newest file is kept | Android's clipboard carries addresses, not picture bytes; the provider exposes nothing else the app stores. |
| The app adds its own tile through the system prompt | One UI did not list the custom tile in its edit screen. |
| Discovery with mDNS: `zeroconf` on the server, `NsdManager` in the app | The laptop's address changes with every network, and typing it is the main thing friends would trip over. mDNS is the standard way for a device to announce a name, needs no extra server, and worked over the phone hotspot in the test. Scanning a subnet for an open port would be slower and noisier. |
| The server announces again when its addresses change | The laptop may join a network after the server started, and the announcement must show where it is now. |
| The announcement carries the host name in a text record (`host`) | The app needs the laptop's name to find the same laptop again, not just any ClipBridge. |
| The certificate also lists `<host>.local`, and the app verifies that name for a laptop chosen from the list | The URL holds an IP address that changes. A name is stable, so a new address needs no new pairing and no certificate reissue for the app. The CA pin stays the root of trust, and a certificate for another name is refused even if the CA signed it. |
| Typed addresses keep the normal check on the URL's host | There is no name to compare with. |
| `make-cert.sh` copies the CA's public certificate to `ca.pem` | Removes a manual step that friends would otherwise miss; it is public data, and `cainfo.py` still refuses a file with a private key. |
| The app searches for the laptop only after two failed connection attempts | No constant scanning or battery use, and a short network glitch does not trigger a search. |
| An announcement is only a hint ("try this address") | Anyone on the network can announce anything; the pinned CA and the name check decide what the app accepts. |
| Networks that filter multicast or isolate devices are documented, not worked around in code (for now) | They cannot be tested at the moment (no campus access), and USB tethering and the phone hotspot already work. The options are listed in section 8 and section 10. |
| Windows and macOS are not planned (decided 19 Dec 2026) | One person cannot test them, and untested clipboard code is not worth shipping. A Windows backend with a watcher was started and dropped before anything was committed. The backends make it easy for someone else to add one. |
| Linux support grows in this order: X11 and Debian, Ubuntu and Kali packages, then GNOME; KDE is not supported | Easiest first. KDE Plasma 6.5 and newer no longer lets `wl-paste --watch` see clipboard changes (KDE bug 513822, closed as intended), and `wl-clipboard` 2.2.1 speaks only the wlroots protocol. GNOME has no such protocol at all. |
| One install script, and it asks before it uses `sudo` | Friends should not copy commands from a list, and nothing may change their system without a yes. |
| The services are installed but not enabled at login | The author does not want background services running all day. `clipbridge start` and `stop` are enough, and `autostart on` exists for others. |
| Unit files are templates filled in by the installer (`@REPO@`) | The repository can live in any folder, and no personal path is stored in it. |
| The uninstaller asks four plain questions, and Enter means No | A person who does not know what a virtual environment is must still understand every question, and nothing is removed by accident. |
| `start` and `pair` restart the server when its certificate misses an address | The laptop's Wi-Fi card reconnects and gets a new address; `start` used to do nothing while the server ran, and the app then refused the certificate. |
| The CA download skips the address check | The certificate lists the old addresses. The download is public and carries no secret, and the fingerprint comparison proves the laptop. Pairing and syncing keep the strict check. |
| A step-by-step guide on first use, then one simple home screen | One job per screen. The single screen that showed everything at once hid why a step failed (for example a failed certificate download below the Find laptops button). |
| The welcome screen shows once, and adds the Send tile | The tile is the only way to send from the tablet, and a new user expects questions at the start. The earlier "add tile" button looked like an attach-file button. Later pairings start at "Find your laptop". |
| Fixed teal colours instead of the wallpaper colours | One recognisable look on every device; all colours are in `theme/Color.kt`. |
| **Forget** asks for confirmation | It ends the pairing. The button is red and sits next to the sync dot, where a stray tap could happen. |
| Icons are drawn in code from Material path data | An icon library would make the APK much larger while R8 is off. |
| MIT licence, personal project | Simple and permissive; others can adapt the code themselves, and the author promises no support for other systems. |
| The release signing key and its passwords live outside the repository | A key in Git cannot be taken back, and it decides who can publish updates. |
| R8 shrinking and renaming stay off | The default setting crashed the release build at startup. The code is open source and holds no secrets, so renaming gains nothing, and the size difference does not matter for sideloading. It can be revisited with keep rules. |

---

## 7. Tested assumptions

- **Hotspot device-to-device traffic (tested 17 Nov 2026):** the tablet can reach a web server running on the laptop over the phone hotspot. The hotspot does not isolate clients, so a laptop-hosted server works on this network.
- **Tablet Copy button (tested 17 Nov 2026):** works in the tablet's browser using the fallback copy method (and, since HTTPS, the modern clipboard API).
- **Tablet → laptop (tested 17 Nov 2026):** text sent from the tablet page lands in the laptop clipboard; `seq` stays stable afterwards, so there is no echo loop.
- **History (tested 19 Nov 2026):** items survive a server restart with the same `seq`; posting identical text twice does not add an item; after posting more than 50 items only 50 remain; the tablet page lists them and loads an older item into the box.
- **Database permissions (tested 19 Nov 2026):** `clipbridge.db` is created as `-rw-------`.
- **WebSockets (tested 19 Nov 2026):** a notification arrives immediately after a new item; the server log no longer shows repeated `GET /api/v1/text/latest` requests; after a server restart the page and the receiver reconnect on their own and sync works again; `seq` stays stable after a tablet send (no echo loop).
- **Pairing (tested 20 Nov 2026):** a code can be redeemed once; reusing it fails with `401`; after 5 wrong guesses the correct code is also refused; only a hash of the token is stored; the laptop and the tablet pair and stay paired after a reload.
- **Authentication (tested 20 Nov 2026):** requests without a token or with a wrong token get `401` and no data; the page and the pairing endpoint stay reachable; a WebSocket without a token is closed with 1008 after about 5 seconds; a laptop browser that has not paired shows only the pairing screen; `last_seen` is recorded.
- **Device management (tested 20 Nov 2026):** `devices.py` lists and removes devices; "Forget this device" removes the server record; a removed device is refused afterwards.
- **WebSocket checks (tested 20 Nov 2026):** the page and the receiver still connect; a handshake with a foreign `Origin` is rejected with HTTP 403; the host and origin helper functions give the expected results for IP, `localhost`, foreign host names and a missing header.
- **TLS (tested 20 Nov 2026):** `curl`, Python and the laptop browser trust the server certificate without warnings; plain HTTP on the port no longer works; `wss://` works; the tablet, after installing the CA and checking its fingerprint, opens the page without a warning, pairs, syncs in both directions and shows the Copy button working.
- **Image storage and API (tested 23 Nov 2026):** an upload comes back byte for byte identical; the download carries `nosniff` and the other safety headers; uploading the same picture twice returns the same `seq`; a text file renamed to `.png` and an SVG are refused with `415`; an image over 10 MB is refused with `413`; a request without a token gets `401`; stored files are `-rw-------`, the temporary folder is empty afterwards, and a file disappears once its item is pushed out of the history; an existing text history survives the database upgrade.
- **Laptop images (tested 23 Nov 2026):** an image copied on the laptop (a screenshot, or Copy image in a browser) reaches the server as an image item; an image uploaded by another device is put into the laptop clipboard; there is no echo loop; text copied from a web page still goes as text.
- **Tablet images (tested 23 Nov 2026):** the tablet shows images from the laptop, sends photos and screenshots to the laptop, lists images in the history and saves them.
- **PNG conversion (tested 23–26 Nov 2026):** a JPEG photo sent from the tablet could not be pasted on the laptop while it was offered as `image/jpeg` only; after conversion to PNG the clipboard offers `image/png` and the paste works; the history shows one entry (no duplicate PNG), and portrait photos keep their orientation.
- **Image hardening (tested 26 Nov 2026):** a tiny PNG claiming 30,000 × 30,000 pixels is refused with `413`; a PNG with a broken header is refused with `415`; an upload cut off half-way leaves nothing in the temporary folder; uploading about 22 images of 9.5 MB keeps the stored total under 200 MB by dropping the oldest.
- **Android clipboard behaviour (tested 10 Dec 2026, Galaxy Tab S9 FE, Android 16, One UI 8.5):** an open app reads the clipboard on a button tap; the change listener is not called for copies made in other apps (including split-screen) and is called twice for a copy made inside the app; a delayed write after leaving the app works; a transparent activity started from `adb` or a Quick Settings tile reads the clipboard; the custom tile did not show in One UI's edit screen but could be added with `adb shell cmd statusbar add-tile`. Details in 4.7.
- **Android app (tested 10–12 Dec 2026, Galaxy Tab S9 FE, Android 16):** pairing with a code, and "Forget this device" removing the record on the server; a device removed on the laptop is sent back to the pairing screen; text from the laptop reaches the tablet clipboard instantly, also while the app is in the background and after a server stop and start (the app shows reconnecting and then catches up); starting the app does not overwrite the tablet clipboard; the tile sends text and images to the laptop, the tablet does not copy its own item back, and a non-text, non-image clipboard gives a clear message; an image copied on the laptop (PNG screenshot, JPEG photo) can be pasted into other tablet apps; the tile can be added from inside the app, and the notification opens the app.
- **Certificate trust in the app (tested 12 Dec 2026):** the fingerprint shown by the app matches `pair.py` and `openssl`; pairing is blocked until a CA is trusted; after the mkcert CA was removed from the tablet's user certificates the app kept working and Android's "network may be monitored" notice disappeared.
- **Discovery (tested 12-13 Dec 2026, phone hotspot):** `scripts/browse.py` finds `ClipBridge on Arch` with the laptop's address and the records `v=0.9.0` and `host=Arch.local`, so multicast works on this hotspot. A simulated extra address (added to and removed from the loopback interface) appeared in and disappeared from the announcement. The certificate lists `localhost`, `Arch`, `Arch.local`, `127.0.0.1`, `::1` and the current address, and the CA fingerprint stays the same when it is reissued. **Find laptops** on the tablet lists the laptop, and pairing works.
- **Name check (tested 13 Dec 2026):** pairing a laptop chosen from the list works. With a wrong `host` record in the announcement, pairing is refused with an error.
- **Address refresh (tested 13 Dec 2026):** with the saved address changed by hand to a wrong one (on the debug build, through `adb`), the app failed to connect, found the laptop again by its name within about half a minute, saved the new address and reconnected; text and images then synced in both directions.
- **USB tethering (tested 16 Dec 2026):** laptop and tablet work together when the tablet shares its connection over USB. After `adb kill-server` the tablet switched tethering off; turning it on again restored it.
- **Signed release build (tested 16 Dec 2026):** `apksigner verify --print-certs` shows the signing certificate `CN=Kavi Jay`. The first release APK crashed at start because of R8 (4.9); after shrinking was switched off the release APK installs on the tablet, starts and works, and is now used day to day.
- **Fedora (tested 14 Dec 2026):** on a Fedora machine running Hyprland, `wl-paste --watch echo changed` prints `changed` on each copy, so the current watcher can work on wlroots compositors there. GNOME was not tested (see section 8).
- **Installer and `clipbridge` command (tested 17–18 Dec 2026):** `scripts/install.sh` ran on the author's Arch laptop (all steps), and `clipbridge start`, `stop`, `status`, `pair` and `logs` work there; text and images sync with the tablet. The other paths were tested with stubbed `systemctl`, `mkcert` and `ip`, a fake os-release and an unprivileged user: Ubuntu refused, GNOME warned, the missing-package prompt answered yes and no on Arch and Fedora, the virtual environments built, the CA installed or not, the unit files generated, nothing enabled, the server stopped again only if it had not been running, a repository path with a space refused, laptop pairing (new, already paired, refused with `401`). **It has not been run on a real Fedora machine yet.**
- **Uninstaller (tested with the same stubs):** all yes, all Enter (nothing removed), some yes, a removal that fails (reported as failed, not as removed), no input at all.
- **Clipboard backend split (tested 18–19 Dec 2026):** with fake `wl-paste`, `wl-copy` and a fake server, the old and the new code sent identical requests in six cases (text, whitespace-only text, a PNG, an image over 10 MB, an empty clipboard, an image the receiver had just written), and the receiver behaved identically in six steps (first contact, new text, same text, JPEG converted to PNG, image already on the clipboard, same `seq`). Backend selection gave the expected result for the environment variable, the settings file, the session type and an unknown name (refused). On the author's Arch laptop, sync with the tablet works as before.
- **Android guide, home screen and tile (tested 19–20 Dec 2026, Galaxy Tab S9 FE):** the four steps (list, certificate fingerprint, code), the home screen with the sync dot, Fetch and Copy, Forget with its confirmation, and the tile added from the welcome screen all work. The launcher icon and the 0.10.0 APK were made afterwards.
- **Stale certificate (found 19 Dec 2026):** after the laptop's Wi-Fi card reconnected the laptop had a new address, 192.168.203.37, and the certificate still listed only the old one, 192.168.203.4 (`openssl x509 -noout -ext subjectAltName`). The app's CA download failed with "Hostname 192.168.203.37 not verified" and the certificate's names. `clipbridge restart` fixed it; `clipbridge start` did nothing because the server was running. Both fixes (4.7, 4.10) were tested with stub programs and a real self-made certificate; a test with a real Wi-Fi reconnect is still open.
- **Testing pitfall found (11 Dec 2026):** Android Studio's device mirroring synchronises the clipboard to the laptop and made it look as if the tablet sent text without the tile. The server log showed every POST coming from `127.0.0.1` (the laptop watcher). Turn that setting off, or unplug the cable, when testing.

---

## 8. Known limitations and risks (v0.10.0)

- **Every paired device has full access.** It can read all 50 history items (text and images) and put content into the laptop clipboard. There are no per-device permissions.
- **Tokens never expire or rotate.** A lost device must be removed by hand (`devices.py remove`).
- **The certificate lists the IP addresses the laptop had when the server started.** `clipbridge start` and `clipbridge pair` refresh it when an address is missing (4.10), but a server that keeps running after the address changed still has the old one until one of them is run (or `clipbridge restart`). The browser page and an app paired by typing an address refuse it in the meantime. An app paired by choosing the laptop from the list checks the name `<host>.local` instead and is not affected.
- **The browser page's pairing belongs to the address it was made at.** If the laptop's IP changes, the browser treats the new address as a new site and has to pair again. The Android app does not have this problem when the laptop was chosen from the list (4.8).
- **The certificate authority's private key is the most sensitive file in the project.** The tablet and the laptop trust anything it signs. It must stay on the laptop, must not be backed up to cloud storage and must not be committed. Android shows a standing "network may be monitored" notice for any user-installed CA; the Android app does not need the CA to be installed, so the notice is only relevant if the browser page is used too.
- **The pairing endpoint is reachable by anyone who can reach the server.** It is protected by the code, the 2-minute lifetime and the 5-attempt limit. A hostile device can burn a code (5 wrong guesses wipe it), which only costs the user a new code.
- **No `Host` check on the plain HTTP endpoints.** A DNS-rebinding page could load the (data-free) page or try pairing codes within the attempt limit, but cannot read data without a token.
- **No rate limit on the data endpoints.** A paired device could flood the server (each text is limited to 100,000 characters, each image to 10 MB; the 200 MB image cap bounds the disk use).
- **History and pictures are stored unencrypted on disk.** The database and the image folder are readable only by the owner, but anything copied (including passwords or screenshots of them) stays there until it is pushed out by newer items or deleted. There is no delete button yet.
- **Everything copied is sent**, with no filtering. Do not copy secrets you would not want on the tablet.
- **Images are limited to PNG, JPEG, WebP and GIF, 10 MB and 40 megapixels.** Larger or other pictures are refused. The tablet browser and the laptop applications still decode every accepted picture, and Pillow decodes it on the laptop when converting, so Pillow should be kept up to date. Only paired devices can send images.
- **Received images reach the laptop clipboard as one format (PNG).** An application that wants JPEG from the clipboard will not get it, animated pictures keep only their first frame, and a very large photo becomes a much larger PNG in memory. The server keeps the original.
- **Text wins over image.** If a copy offers both (some spreadsheet or office copies), only the text is sent.
- **Copy image on the tablet depends on the browser.** It needs HTTPS and a tap, and it may be refused; the page then asks the user to long-press the image. Pasting an image into the page works only where the keyboard passes the image on.
- **Re-running `register.py` on the laptop** creates a new device record and leaves the old one; remove it with `devices.py`.
- **The server listens on all network interfaces.** It runs only after `clipbridge start`, or at login if the user turned autostart on. Only paired devices get data, but the pairing endpoint stays reachable while it runs.
- **The laptop client needs a Wayland compositor with the wlroots data-control protocol** (Hyprland, Sway and others) and `wl-clipboard`. The default Fedora and Ubuntu desktops use GNOME, which does not offer that protocol, so `wl-paste --watch` does not work there; an X11 backend or another way is needed (next on the roadmap). KDE Plasma 6.5 and newer is not supported (section 6). Windows and macOS are not planned.
- **The installer knows only Arch and Fedora,** and has been run on a real machine only on Arch. The Fedora path was tested with stub programs; a real Fedora run (with Hyprland) is still open.
- **The installer and the unit files assume the repository path has no spaces or special characters,** and stop with a message otherwise.
- **If the laptop's network address changes while ClipBridge runs,** a tablet paired from the list finds the laptop again by name, but the certificate is only refreshed when the user runs `clipbridge start` or `clipbridge pair` (see the first item above).
- **If the laptop sleeps or the server stops, syncing pauses.** Clients reconnect automatically and pick up the latest item, but intermediate items are not replayed (they remain visible in the history list).
- **Networks that isolate devices or filter multicast are not supported yet.** Some campus and public Wi-Fi networks stop wireless devices from talking to each other (client isolation) or drop multicast, which also stops mDNS. This was researched but could not be tested on the campus network. Today's ways around it are the manual address (when only multicast is filtered), the phone hotspot, and USB tethering from the tablet (tested). Untested options: an overlay network such as Tailscale or ZeroTier (both devices connect outwards and relay if a direct path is blocked), or a relay of ClipBridge's own (a large design change: a server on the internet and end-to-end encryption). The app does not yet explain a failed connection in terms of isolation.
- **Sending from the tablet still needs a tap.** The user pastes into the box or chooses an image, then taps Send. Over HTTPS a "paste from clipboard" button is now technically possible but not built yet; the Android app (0.8.0) will make it one tap from any screen, but it cannot be fully automatic (see 4.7).
- **Android only gives the clipboard to the app that has focus.** The app cannot notice a copy made in another app, so sending from the tablet stays a deliberate tap (the tile). Laptop → tablet is not affected.
- **The Android results come from one device.** Other Android versions, phones and vendors may behave differently, and One UI's tile editor already differed from the documented behaviour.
- **The foreground service was only tested for short periods.** How battery optimisation and Doze affect it over a full day is not known. The service also needs a visible notification.
- **The Android app's pinning was not tested against a certificate from a different CA.** The positive cases are tested (it works with the right CA, and with the CA removed from the tablet), and the name check has a negative test (a wrong name is refused), but a server with a certificate from another CA has not been tried.
- **The fingerprint comparison is manual.** If the user taps Trust without comparing, an attacker present at pairing time could supply their own CA.
- **The app's token and CA are not encrypted** (private storage only, no Android Keystore yet). A rooted tablet could read them.
- **`ca.pem` is copied by `make-cert.sh` at every server start.** If the CA is ever recreated, restart the server and pair the apps again.
- **Only laptops chosen from the list are found again.** An app paired by typing an address has no stored name, so if that address changes it has to pair again.
- **The announcement is not authenticated.** Another device on the network can announce a laptop with the same name. The app would then try that address and fail the certificate check, so syncing stops (a denial of service), but the token and the clipboard are never sent to it, because the pinned CA and the name check decide.
- **The laptop announces every non-loopback IPv4 address,** including those of virtual interfaces (containers, VPNs). The app may pick one it cannot reach.
- **Discovery was tested on the tablet only.** On a phone that shares its connection as a hotspot, Android may not find the laptop (untested); the manual address then still works.
- **The release APK is sideloaded.** Android shows an "unknown source" prompt, and there is no automatic update; a friend installs each new APK by hand. If the signing key is lost, nobody can update and everybody pairs again.
- **R8 shrinking is off** (4.9), so the APK is larger than it could be.
- **The app needs Android 13 or newer** and was tested on one device.

---

## 9. Roadmap (one step at a time)

Each step ends with a working system, a new version number, and a new `CHANGELOG.md` entry. The step number is the version number.

| Version | Goal | Notes |
|---|---|---|
| 0.1.0 ✅ | First working version | Text from laptop to tablet web page. |
| 0.2.0 ✅ | systemd user services (start/stop/restart, auto-start at login) | Done. |
| 0.3.0 ✅ | Tablet → laptop | Done: Send button on the page, `receive.py` with `wl-copy`, loop prevention. |
| 0.4.0 ✅ | History | Done: last 50 text items in SQLite, history list on the tablet page, full text on demand. |
| 0.5.0 ✅ | WebSockets | Done: push notifications replace polling; reconnect with backoff; catch-up on connect. |
| 0.6.0 ✅ | Basic security | Done: pairing code and per-device tokens, enforced authentication (HTTP and WebSocket), device removal, `Origin`/`Host` checks, TLS with a private CA. |
| 0.7.0 ✅ | Images | Done: PNG, JPEG, WebP and GIF both ways; size, pixel and total limits; streaming upload; file cleanup; PNG conversion for the laptop clipboard; tablet shows, sends and copies images. |
| 0.8.0 ✅ | Android app (Kotlin) | Done: pairing with fingerprint-confirmed CA trust, foreground service that receives text and images, tile that sends them, app adds its own tile, notification, `GET /api/v1/ca` on the server. |
| 0.9.0 ✅ | Discovery and a signed APK | Done: mDNS announcement and "Find laptops", certificate with the `.local` name and the app's name check, automatic address refresh, `ca.pem` copied by `make-cert.sh`, signed release APK. Moved out: the Windows adapter (postponed) and the workaround for isolated networks (researched, see section 8). |
| 0.10.0 ✅ | Easy install and a friendlier app | Done: install script, uninstaller and `clipbridge` command for Arch and Fedora; services not enabled at login; clipboard code split into backends; certificate refresh on `start` and `pair`; Android setup guide, home screen, fixed theme, icon; Windows dropped. Moved out: a run on a real Fedora machine, and the test on a phone. |
| 0.11.0 | X11 and Debian, Ubuntu, Kali | An X11 backend (`xclip`, polling the clipboard) and its watcher; an `apt` branch in the installer; test with a nested X server on Arch and then on a real Debian-family system. |
| 0.12.0 | GNOME | A first, smaller step: receiving works and the laptop sends with a command (`clipbridge send`); automatic sending needs more research. Test in a virtual machine. |
| 1.0.0 | Public release | README, licence, install and APK instructions, check that no secrets are committed, then make the repository public. |
| Later | Hard networks | Networks that isolate devices (overlay network or relay). Other systems (Windows, macOS) only as someone else's contribution. |

---

## 10. Open questions

- Answered for the tablet (Android 16, One UI 8.5), see 4.7. Still open: the phone and other Android versions and vendors.
- Should pairing also be possible with a QR code (a convenience on top of the 6-digit code)?
- Should tokens expire or rotate, and should the server show a device list through the page?
- ~~How should the Android app trust the server?~~ Answered in 0.8.0: it pins the CA received during pairing and confirmed by fingerprint (4.7).
- ~~How can the certificate stay valid when the laptop's IP changes without restarting the server?~~ Answered in 0.9.0 for the app: the certificate lists `<host>.local` and the app checks that name (4.8). The browser page still depends on the IP list.
- ~~Which licence for the public release?~~ Answered in 0.10.0: the MIT licence.
- How should the project handle networks that isolate clients or filter multicast (overlay network such as Tailscale, a relay, or only a clear error message)? It needs a test on the campus network first.
- How can GNOME on Fedora and Ubuntu be supported (X11 backend through `xclip` where the session allows it, a GNOME Shell extension, or a manual `clipbridge send`), and what do friends actually run?
- Should the app have a small help button on the home screen that shows how to find the Send tile again? The welcome screen shows it only once.
- Should the installer offer a Kali, Debian or Ubuntu path, and does Kali ship `mkcert` (not yet checked)?
- Should the server announce only the addresses of real network interfaces, not virtual ones?
- Should users be able to exclude certain content or apps from syncing?
- Should history be browsable from the laptop too, and should there be a way to delete items or clear history?
- Should the plain HTTP endpoints also check the `Host` header, and should the data endpoints (especially image uploads) be rate-limited?
- Should the tablet page get a "Paste & send" button that reads the tablet clipboard (text or image) with one tap?
- Could the laptop clipboard offer an image in several formats (PNG and the original) with a tool that can set more than one type?
- ~~How should the project be packaged so that friends on other systems can set up the server and the CA without manual steps?~~ Answered in 0.10.0 for Arch and Fedora: `scripts/install.sh` (4.10). Other families follow with the backends.
- Does the foreground service survive battery optimisation and Doze for a full day on the tablet?
- Should the app's token and CA be encrypted with the Android Keystore?
- Should the pairing QR code carry the server address and the CA fingerprint, so nothing has to be typed or compared by eye?
- Should the app show the history and have a Send button of its own (not only the tile)?

---

## 11. Change record

### 0.10.0 — 20 Dec 2026
- **Decision changed:** who the project is for and how it is installed (was: "any OS, including Windows", and a manual setup of services and certificates).
- **Previous decision:** the goal was a tool for any device on any OS (Linux, Windows, Android), with a Windows adapter postponed; the laptop was set up by hand (virtual environments, unit files copied by hand, certificates made by a separate script, services enabled at login); the Android app was one screen with every button on it.
- **New decision:** ClipBridge is a personal, MIT-licensed project that focuses on Linux (Arch and Fedora now, more distributions as far as practical) and Android. Windows and macOS are not planned. The laptop installs with `scripts/install.sh` and is controlled with `clipbridge`; the services are not started at login. The clipboard code is split into backends. The app has a four-step guide, a simple home screen, a fixed theme and an icon.
- **Reason:** a Windows port could not be justified for one person (no support, a full second stack) and cost time that the Linux side needed. Friends who try ClipBridge should not need to know what a virtual environment, a unit file or a certificate authority is. The single app screen hid why steps failed.
- **Impact:** new `scripts/install.sh`, `scripts/uninstall.sh`, `scripts/clipbridge`; `systemd/*.service` are now templates; `scripts/make-cert.sh` uses `uname -n`; `client/wlclip.py` is replaced by `client/clip.py`, `client/backend_wayland.py` and `client/watch.py`; `client/post.py` has `send_current()`; `client/receive.py` uses `clip`. In the app: new `Onboarding.kt`, `HomeScreen.kt`, `theme/`, icon files; `MainActivity.kt`, `Store.kt` and `Api.kt` changed; `PairingScreen.kt` removed; `versionCode` 10, `versionName` 0.10.0. No server, database, token or API changes.
- **Compatibility:** existing pairings keep working. On an existing laptop, run `scripts/install.sh` once (it rewrites the unit files and does not enable anything at login; run `clipbridge autostart off` if you had enabled the services before and no longer want that). The old `wlclip.py` must be removed with `git rm`. Update the APK with the same signing key; no new pairing is needed.
- **Not done (moved):** the X11 backend and Debian-family installer (0.11.0), GNOME (0.12.0), a run of the installer on a real Fedora machine, the phone test, a test with a real Wi-Fi reconnect, the README, the licence file and the check for secrets before the repository is made public (1.0.0).
- **Dropped:** the Windows clipboard backend (started and removed on 19 Dec 2026 before it was committed).
- **Status:** implemented.

### 0.9.0 — 16 Dec 2026
- **Decision changed:** how the app knows where the laptop is, and how it checks the laptop's certificate (was: the app remembers one IP address and checks the certificate against it).
- **Previous decision:** the user typed the laptop's IP address; the app remembered it; the certificate listed the addresses the laptop had when the server started, so a new address meant a new pairing or a server restart; the CA's public certificate was copied into the certs folder by hand; the Android app was a debug build.
- **New decision:** the laptop announces itself over mDNS (`_clipbridge._tcp`, with its host name). The app lists laptops, remembers the chosen laptop's name, checks that name in the certificate and searches for it again when its address stops working. The certificate also lists `<host>.local`. `make-cert.sh` copies the CA's public certificate. The app is built as a signed release APK with a key kept outside the repository, with R8 shrinking off.
- **Reason:** the laptop's address changes with every network, and typing it, re-pairing and restarting the server would put off every friend who tries ClipBridge. The name stays the same. The release build is how friends get the app without Android Studio. R8 broke the first release build at startup.
- **Impact:** new `server/discovery.py` (needs the `zeroconf` package in `server/.venv`) and `scripts/browse.py`; `server/main.py` starts and stops the announcement; `scripts/make-cert.sh` (adds `<host>.local`, copies `ca.pem`); in the app `Discovery.kt` (new), `Trust.kt`, `Store.kt`, `ClipBridgeApp.kt`, `SyncClient.kt`, `SyncService.kt` and `PairingScreen.kt` changed; `android/app/build.gradle.kts` (signing configuration read from the home folder, `versionCode` 9, `versionName` 0.9.0, `optimization { enable = false }`). No database, token or API changes.
- **Compatibility:** additive. Existing pairings keep working. Only an app paired by choosing the laptop from the new list finds the laptop again by itself, so pair again that way. The release APK has a different key from the debug build: use **Forget this device**, uninstall the debug app, install the APK and pair again. The server needs `pip install zeroconf` in its venv and one restart.
- **Not done (moved):** the Windows adapter (no machine to test on) and the workaround for networks that isolate devices (researched, untested, listed in section 8). The test on a phone is still open.
- **Status:** implemented.

### 0.8.0 — 12 Dec 2026
- **Decision changed:** how the tablet connects and what it trusts (was: a browser page, with the CA installed on the tablet).
- **Previous decision:** the tablet used the browser page; the CA was installed as a user certificate; the Android app was expected to send clipboard changes automatically.
- **New decision:** a native Android app. It receives automatically through a foreground service and sends with a one-tap Quick Settings tile (text and images). It trusts only the CA it downloaded during pairing, after the user compared its fingerprint with the one printed on the laptop, and pairs only over connections verified against that CA.
- **Reason:** experiments on the Galaxy Tab S9 FE (Android 16) showed that only the app with input focus can read the clipboard and that the change listener never reports copies made in other apps, while writing from the background and reading from a tile-launched activity work. Pinning the CA removes the need to install a CA on the tablet and stops the app from trusting every user-installed CA.
- **Impact:** new folder `android/`; new `server/cainfo.py` and endpoint `GET /api/v1/ca`; `server/pair.py` prints the CA fingerprint; `ca.pem` copied into `~/.config/clipbridge/certs/`. No database or token changes.
- **Compatibility:** additive. The browser page, the laptop clients and existing pairings keep working. The app needs Android 13 or newer, and the server needs the one-time `ca.pem` copy before the app can pair.
- **Status:** implemented.

### 0.7.0 — 26 Nov 2026
- **Decision changed:** the content types ClipBridge carries (was text only).
- **Previous decision:** text only; images were planned for 0.7.0 and postponed twice (once in favour of history).
- **New decision:** images (PNG, JPEG, WebP, GIF) travel in both directions next to text, share the 50-item history, and are stored as files named after their SHA-256 hash. The laptop clipboard adapter becomes its own module, the watcher examines every clipboard change, and received images are converted to PNG for the laptop clipboard. The tablet page shows, sends, copies and saves images.
- **Reason:** copying screenshots and photos between the laptop and the tablet is a core part of the original problem. The limits (10 MB, 40 megapixels, 200 MB in total, types decided from the bytes, no SVG, no decoding on the server) keep the new upload path from becoming a new attack surface.
- **Impact:** new `server/images.py`, `client/wlclip.py`; new endpoints `POST /api/v1/image`, `GET /api/v1/latest` and `GET /api/v1/history/{seq}/content`; the history list now reports `kind`, `mime` and `size`; four new database columns added automatically; new folder `server/data/` (ignored by git); `post.py`, `receive.py`, the tablet page and `server/main.py` changed; the watcher service no longer uses `--type text`; the client venv needs `pillow`.
- **Compatibility:** `/api/v1/text/latest` and `POST /api/v1/text` still work. An existing database is upgraded on start and its items become text items. The laptop needs `pip install -r client/requirements.txt` in `client/.venv`, and the watcher unit must lose `--type text`. The tablet only needs a page reload.
- **Status:** implemented.

### 0.6.0 — 20 Nov 2026
- **Decision changed:** the server no longer trusts anyone on the network (was open, plain HTTP).
- **Previous decision:** no authentication or encryption; anyone who could reach the server could read the history and write into the laptop clipboard.
- **New decision:** devices pair with a 6-digit code created on the laptop and receive a personal token; every data endpoint and the WebSocket require it; the WebSocket checks `Origin` and `Host`; devices can be listed and removed; the whole server runs over TLS using a private certificate authority whose certificate is installed on the tablet.
- **Reason:** after 0.3.0 (text posted by any device lands in the laptop clipboard) and 0.4.0 (readable history), the missing authentication was the biggest risk. TLS stops tokens and clipboard text from being readable on the hotspot.
- **Impact:** new `server/auth.py`, `server/pair.py`, `server/devices.py`, `scripts/make-cert.sh`, `client/config.py`, `client/register.py`; new tables `devices` and `pairing_codes`; new endpoints `POST /api/v1/devices/pair` and `DELETE /api/v1/devices/me`; all data endpoints and the WebSocket need a token; `server/main.py` and the tablet page changed (pairing screen, token handling, Forget this device); `post.py` and `receive.py` read `client.json`, send the token and use `https` / `wss`; the server service runs uvicorn with a certificate and issues it before starting. Plain HTTP no longer works.
- **Compatibility:** breaking. Every device must pair once. The laptop runs `server/pair.py` and `client/register.py`; the tablet installs the CA certificate and pairs through the page. Older tokens do not exist, so nothing needs migrating. Remove stale device records with `devices.py`.
- **Status:** implemented.

### 0.5.0 — 19 Nov 2026
- **Decision changed:** how clients learn about new items (was polling).
- **Previous decision:** the tablet page polled every 1.5 s and the laptop receiver polled every 1 s.
- **New decision:** the server pushes a small `{"seq": n}` notification over `WS /api/v1/sync`; clients then fetch the content over HTTP. The server also sends the current `seq` when a client connects.
- **Reason:** updates are instant, there are no constant background requests, and the design matches the original plan (WebSocket notifications, content over HTTP).
- **Impact:** new WebSocket endpoint and a limit of 20 clients; `server/main.py` and the tablet page changed (status line, reconnect with backoff, re-check on blur and visibility); `client/receive.py` rewritten to use WebSockets and now needs the `websockets` package, so there is a new `client/.venv` and `client/requirements.txt`; `clipbridge-receiver.service` runs with the client venv. `post.py` and the HTTP endpoints are unchanged.
- **Compatibility:** none needed; the HTTP endpoints still work for `curl` and as a fallback.
- **Status:** implemented.

### 0.4.0 — 19 Nov 2026
- **Decision changed:** where clipboard data is stored (was one in-memory item).
- **Previous decision:** the server kept only the latest text in memory, lost on restart.
- **New decision:** the server stores the last 50 text items in SQLite; two new endpoints list history and return one item; the tablet page shows a history list.
- **Reason:** a longer history is useful in daily use, and it removes the "latest text lost on restart" limitation. Images were considered for this step but postponed (still 0.7.0).
- **Impact:** `server/main.py` rewritten around SQLite; new endpoints `GET /api/v1/history` and `GET /api/v1/history/{seq}`; changed tablet page; `UMask=0077` added to the server service; `*.db` files ignored by git. Client scripts and the existing two endpoints are unchanged. New exposure: the last 50 items are readable by anyone who can reach the server (closed by 0.6.0).
- **Compatibility:** none needed; the database is created automatically on first start.
- **Status:** implemented.

### 0.3.0 — 17 Nov 2026
- **Decision changed:** sync direction (was laptop → tablet only).
- **Previous decision:** one-way sync from the laptop to the tablet.
- **New decision:** two-way sync. The tablet page gets an editable box and a Send button; a new laptop script `receive.py` applies new text to the clipboard with `wl-copy`.
- **Reason:** the real workflow needs text to move in both directions.
- **Impact:** new file `client/receive.py` and a new service `clipbridge-receiver`; changed tablet page; no API or data changes. Security risk increased: posted text now reaches the laptop clipboard automatically (closed by 0.6.0).
- **Compatibility:** none needed.
- **Status:** implemented.

### 0.2.0 — 17 Nov 2026
- **Decision changed:** how the server and watcher are started.
- **Previous decision:** start them manually, with `exec-once` in the Hyprland config considered.
- **New decision:** run both as systemd user services.
- **Reason:** gives manual start/stop/restart, automatic restart on failure, and logs.
- **Impact:** new `systemd/` folder with two unit files; Wayland environment passed to systemd; no API or data changes.
- **Compatibility:** none needed; no stored data or other clients.
- **Status:** implemented.

### 0.1.0 — 17 Nov 2026
- **Decision:** start with a minimal working version instead of building the full original plan first.
- **Scope:** text only, laptop → tablet, in-memory latest item, browser page on the tablet, polling. Add one capability per step (section 9).
- **Previous plan:** the original design (a PDF written 16 Nov 2026) planned a full system first: SQLite, history, TLS, pairing, images, an Android client, built in eight phases. Its long-term ideas remain in the roadmap.
- **Reason:** get something that solves the real problem quickly, then improve it safely. The hotspot test passed, so the laptop-server design is valid.
- **Impact:** simplified API (`/api/v1/text`, `/api/v1/text/latest`); the originally planned `events` and `history` routes become future targets; Android app moved later.
- **Compatibility:** none needed; no stored data and no other clients.
- **Status:** implemented.

---

*How to update this file:* when a decision changes, bump the version (together with the software), update the affected sections, and add a new entry at the top of section 11. Never silently rewrite a past decision.
