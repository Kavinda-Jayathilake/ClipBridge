# ClipBridge — Design

**Version:** 0.6.0 (same number as the software; see `CHANGELOG.md`)  
**Date:** 20 November 2026  
**Repository status:** private

> Guiding rule: *first do it, then do it right, then make it better.*
> Build one small step at a time. Every step must work before the next one starts.

> Version rule: this document and the software always share one version number. When a step is released, bump both and add an entry to `CHANGELOG.md` and to section 11 below.

---

## 1. Purpose

I search on my Linux laptop but take my notes on an Android tablet, and both of them get their internet from my phone's hotspot. Every link or snippet I found on the laptop had to reach the tablet in some roundabout way, and the same in the other direction. ClipBridge fixes that: copy on one device, paste on the other, over the local network, with no cloud service involved.

The longer-term goal is to make it useful for anyone with the same problem: any device on a local network, on any OS (Linux, Windows, Android), released later as an open-source project for friends.

---

## 2. Current scope (v0.6.0)

| Included | Not included yet |
|---|---|
| Text only | Images |
| Both directions: laptop ↔ tablet (tablet sends by pasting into the page and tapping Send) | Automatic sending from the tablet (needs the Android app) |
| Last 50 text items kept in SQLite and listed on the tablet page | Browsing or picking history items from the laptop |
| Browser page on the tablet | Native Android app |
| WebSocket push notifications: instant updates, automatic reconnect | |
| Device pairing with a 6-digit code; per-device tokens; every data endpoint and the WebSocket require a token | Token expiry or rotation; per-device permissions |
| Device list and removal from the laptop; "Forget this device" on the tablet | QR-code pairing |
| WebSocket `Origin` and `Host` checks | A `Host` check on the plain HTTP endpoints |
| TLS (HTTPS / WSS) with a private local certificate authority | Certificate pinning (planned for the Android app) |
| Hyprland / Wayland laptop | X11, Windows, macOS |
| Manual server IP entry | Automatic discovery (mDNS) |
| systemd user services (start/stop/restart) | Settings file for the server (limits, port) |
| Laptop client settings file (`client.json`) | |

---

## 3. Architecture

```
 Laptop (Arch Linux, Hyprland)                        Tablet (Android)
┌──────────────────────────────┐                  ┌────────────────────┐
│ wl-paste --watch             │                  │ Browser            │
│    │ runs on each change     │                  │ https://<ip>:8000  │
│    ▼                         │                  │    │ WebSocket     │
│ client/post.py ──POST──┐     │                  │    ▼               │
│                        ▼     │   phone hotspot  │ shows text,        │
│ server/main.py (FastAPI) ◄───┼──── TLS + token ─┼─ Copy / Send ──────┤
│  last 50 items in SQLite     │                  │ History list       │
│  paired devices (hashes)     │                  └────────────────────┘
│                        ▲     │
│ client/receive.py ─WSS─┘     │
│    │ new text → wl-copy      │
│    ▼ laptop clipboard        │
└──────────────────────────────┘
```

Laptop → tablet: the user copies text on the laptop → `wl-paste --watch` notices the change → runs `post.py` with the text → `post.py` sends it to the server over HTTPS with its token → the server stores it and pushes a notification over the WebSocket → the tablet page fetches the new text and shows it → the user taps Copy.

Tablet → laptop: the user pastes or types text in the tablet page and taps Send → the page posts it to the server → the server pushes a notification → `receive.py` fetches the latest item and writes the text to the laptop clipboard with `wl-copy`.

History: the server stores every new item (up to 50). The tablet page lists them with a short preview; tapping one loads its full text into the box, where it can be copied or sent to the laptop.

Notifications: the WebSocket carries only a small message, `{"seq": n}`. The text itself is always fetched over ordinary HTTPS. A client that connects (or reconnects) gets the current `seq` straight away, so it catches up on what it missed.

Pairing: on the laptop, `server/pair.py` prints a 6-digit code valid for 2 minutes. The new device sends the code to `POST /api/v1/devices/pair` and receives a long random token, shown only once. The server keeps only a hash of the token. From then on the device sends the token with every request.

Trust: the laptop runs a private certificate authority (mkcert). The server's certificate is signed by it, and the CA's public certificate is installed on the tablet and the laptop, so both verify the server without warnings.

---

## 4. Components

### 4.1 Server — `server/main.py`
- Python + FastAPI, run with uvicorn on `0.0.0.0:8000`, **HTTPS only** (since 0.6.0).
- Stores items in a SQLite database, `server/clipbridge.db`, using Python's built-in `sqlite3`. Table `items(seq, text, created_at)`.
- `seq` is an `AUTOINCREMENT` number, so it is never reused, even after old items are deleted or the server restarts.
- A new item is added only when its text differs from the latest item (this avoids duplicates and ends echo loops).
- Keeps the latest 50 items (`MAX_HISTORY`); older ones are deleted as new ones arrive.
- Rejects text longer than `MAX_CHARS` (100,000 characters) with HTTP 413.
- A lock around writes keeps the "is it new?" check and the insert consistent when two requests arrive together.
- The database file is created with owner-only permissions (`chmod 600` in code, plus `UMask=0077` in the service).
- History and the latest item survive server restarts.
- **Authentication (since 0.6.0):** a FastAPI dependency, `require_device`, checks the `Authorization: Bearer <token>` header on every data endpoint and answers `401` with `WWW-Authenticate: Bearer` otherwise. The page (`/`) and the pairing endpoint are open.
- **WebSocket `/api/v1/sync`:**
  - Keeps the connected clients (socket → device) and sends each one `{"seq": n}` after every newly accepted item, and once right after the client authenticates.
  - **Authentication:** the first message must be `{"token": "..."}` and must arrive within 5 seconds, otherwise the server closes the socket with code 1008. Sockets that have not authenticated yet count toward the client limit.
  - **Handshake checks:** the `Host` header must be `localhost`, an IP address or a name listed in `CLIPBRIDGE_ALLOWED_HOSTS` (blocks DNS rebinding), and a browser `Origin` header must match the `Host` (blocks cross-site WebSocket hijacking). A missing `Origin` is allowed, because non-browser clients such as `receive.py` do not send one. Refused handshakes are closed with code 1008.
  - Before each notification the server checks that the device still exists; a removed device is disconnected.
  - The notification is sent only after the database transaction has been committed, so a client that reacts to it always finds the new item.
  - Limits: at most 20 simultaneous connections (extra ones are closed with code 1013); a client that does not accept a message within 2 seconds is dropped.
  - Messages sent by clients after authentication are ignored; the channel is push-only.
  - A failed notification never fails the upload. The upload endpoints run in worker threads, and `anyio.from_thread.run` hands the notification to the async event loop.

### 4.2 Laptop clients — `client/post.py`, `client/receive.py`, `client/register.py`
All three read their settings from `client/config.py`, which loads `~/.config/clipbridge/client.json` (server address, device ID, token). That file is created by `register.py` with owner-only permissions (`0600`, folder `0700`). A missing, empty or broken file is treated as "no settings yet" instead of crashing.

**`post.py`:**
- Reads the new clipboard text from standard input.
- Ignores empty text.
- Sends it to the server with the token in the `Authorization` header, using only Python's standard library (`urllib`), so it needs no virtual environment. HTTPS certificates are verified against the system trust store.
- On failure, prints a message to stderr and exits without crashing.
- Started by the `clipbridge-watcher` service (see 4.4), which runs `wl-paste --type text --watch python <repo>/client/post.py`.

**`receive.py`:**
- Connects to `wss://…/api/v1/sync`, sends the token as the first message, and then fetches `/api/v1/text/latest` over HTTPS right after connecting and on every notification.
- On first contact it only remembers the current `seq` and does not touch the clipboard.
- When `seq` changes and the text is not empty and differs from the current laptop clipboard, it writes the text with `wl-copy`.
- If the connection fails or drops, it retries with exponential backoff (1 s, 2 s, 4 s, ... up to 15 s) and catches up after reconnecting. It re-reads the settings file on every attempt, so a new pairing is picked up without a restart.
- Needs the `websockets` library, so it runs in its own virtual environment (`client/.venv`, packages listed in `client/requirements.txt`).
- Started by the `clipbridge-receiver` service (see 4.4).
- **Loop prevention:** writing to the clipboard triggers `post.py`, which posts the same text again. The server ignores text identical to the latest, so `seq` does not change and the loop ends. The receiver also skips the write when the clipboard already holds that text.

**`register.py`:**
- Asks for the pairing code, sends it with the laptop's host name to `POST /api/v1/devices/pair` and saves the returned token in `client.json`.
- Optional argument: the server address (default from the settings file or `https://localhost:8000`).

### 4.3 Tablet page — served by the server at `/`
- A single HTML page with a pairing screen, and (once paired) an editable text box, a **Send to laptop** button, a **Copy** button, a history list, a connection status line and a **Forget this device** link.
- **Pairing screen:** shown when the browser has no token. The user types the 6-digit code and a device name. The returned token is stored in the browser's `localStorage`, which belongs to the page's address.
- Every request carries the token. A `401` answer means the token is no longer valid, so the page forgets it and shows the pairing screen again.
- Opens a WebSocket to `/api/v1/sync` and sends the token as its first message (browsers cannot set headers on a WebSocket, and a token in the URL could end up in logs). Each notification makes the page fetch `/api/v1/text/latest` and update the box when `seq` changed, but not while the user has the box focused (so typing is not overwritten).
- The status line shows "connected" or "reconnecting". On disconnect the page reconnects with exponential backoff (1 s up to 15 s).
- Because a notification can arrive while the user is typing, the page also re-checks the latest item when the box loses focus, when the tab becomes visible again, and after every reconnect.
- **Send to laptop** posts the box content to `POST /api/v1/text`.
- **Copy** uses the modern clipboard API (the page is now a secure context over HTTPS) and falls back to `document.execCommand('copy')`.
- **History list:** reloaded whenever `seq` changes. Each entry shows the time and a short preview. Tapping an entry fetches its full text into the box. This does not change which item is the latest.
- **Forget this device** calls `DELETE /api/v1/devices/me` (so the server removes the device record) and then clears the token from the browser.
- The history list is built as plain text (`textContent`, never `innerHTML`), so copied text that contains HTML or script cannot run inside the page.

### 4.4 Services — `systemd/`
- `clipbridge-server.service` runs the FastAPI server with the venv's uvicorn on `0.0.0.0:8000` with `--ssl-keyfile` and `--ssl-certfile`; restarts on failure; `UMask=0077` so files it creates are private to the user. `ExecStartPre=-…/scripts/make-cert.sh` issues a fresh certificate for the laptop's current addresses on every start (the leading `-` means a certificate problem does not stop the server).
- `clipbridge-watcher.service` runs `wl-paste --type text --watch` with `client/post.py`; always restarts, so it recovers if it starts before the Wayland session is ready.
- `clipbridge-receiver.service` runs `client/receive.py` with the Python from `client/.venv`; always restarts, and starts after the server.
- All three are user services (`systemctl --user ...`) installed from `~/.config/systemd/user/`, enabled at login.
- Wayland variables are passed to systemd with `dbus-update-activation-environment` in the Hyprland config.
- Manual control: `start`, `stop`, `restart`, `status`; logs with `journalctl --user -u <service> -f`.

### 4.5 Security components (added in 0.6.0)
- **`server/auth.py`:** the pairing and device logic. Tables `devices(device_id, device_name, token_hash, created_at, last_seen)` and `pairing_codes(code_hash, expires_at)` live in the same SQLite file as the items.
  - Pairing codes: 6 random digits, valid for 2 minutes, single use, only one outstanding at a time (creating a new code discards the old one). After 5 wrong guesses all outstanding codes are deleted, so a new one must be created on the laptop.
  - Tokens: 256 random bits, shown once. Only their SHA-256 hash is stored; verification hashes the presented token and looks the hash up.
  - `last_seen` is updated at most once a minute per device.
- **`server/pair.py`:** run on the laptop to print a pairing code. Pairing can only be started by someone who can run commands as the laptop's user.
- **`server/devices.py`:** `list` shows paired devices (times converted to the laptop's local time for display; they are stored in UTC); `remove <id-prefix>` deletes one.
- **`scripts/make-cert.sh`:** asks mkcert for a server certificate listing `localhost`, `127.0.0.1`, `::1`, the host name and the laptop's current global IPv4 addresses. Key and certificate are stored in `~/.config/clipbridge/certs/` (outside the repository, key mode `0600`).
- **Certificate authority (mkcert):** created with `mkcert -install`. The CA's public certificate is installed on the tablet as a user CA certificate (and its SHA-256 fingerprint compared with the laptop's after transfer). The CA's **private key stays in mkcert's folder on the laptop and must never be copied or committed**: whoever holds it can create certificates that the laptop and tablet will trust for any site.

---

## 5. API (v0.6.0)

| Method | Path | Purpose | Auth | Response |
|---|---|---|---|---|
| POST | `/api/v1/devices/pair` | Exchange a pairing code for a device token. Body: `{"code": "123456", "device_name": "..."}` | pairing code | `{"device_id", "token"}`; `401` if the code is wrong or expired |
| DELETE | `/api/v1/devices/me` | Remove the calling device | token | `{"removed": true}` |
| POST | `/api/v1/text` | Send new text. Body: `{"text": "..."}` | token | `{"seq": n, "text": "..."}` (413 if too large) |
| GET | `/api/v1/text/latest` | Get the latest text | token | `{"seq": n, "text": "..."}` |
| GET | `/api/v1/history` | List recent items, newest first. Optional `limit` (1–50) | token | `[{"seq", "preview", "length", "created_at"}, ...]` |
| GET | `/api/v1/history/{seq}` | Get the full text of one item | token | `{"seq", "text", "created_at"}` (404 if not found) |
| WS | `/api/v1/sync` | Receive notifications about newly accepted items | token in the first message | Server sends `{"seq": n}` after authentication and after each new item. Closed with 1008 if not authenticated within 5 s or if the handshake checks fail; 1013 when 20 clients are already connected. |
| GET | `/` | Tablet web page (contains no clipboard data) | none | HTML |

- Token authentication for HTTP uses the header `Authorization: Bearer <token>`. Failures answer `401` with `WWW-Authenticate: Bearer`.
- `preview` is the first 100 characters of the text; `length` is the full length, so a client can tell when the preview is cut short.
- `created_at` is a UTC timestamp in ISO 8601 format.
- WebSocket messages never contain the clipboard text, only the sequence number. Clients fetch content over HTTPS.
- The server speaks only HTTPS / WSS. Plain HTTP was removed in 0.6.0.
- The `/api/v1/` prefix is kept so the API can change later without breaking old clients.

---

## 6. Decisions and reasons

| Decision | Reason |
|---|---|
| Central server on the laptop | One place decides what the latest item is; simple for 2+ devices. |
| Python + FastAPI | Quick to build, easy to read, runs on Linux and Windows. |
| Browser page instead of an Android app for now | Reaches a working result fast and avoids Android's background clipboard limits. |
| Polling until 0.4.0 | Simplest thing that works; replaced by WebSockets in 0.5.0. |
| `wl-paste --watch` for clipboard detection | Built into `wl-clipboard`; no custom Wayland code needed. |
| Clipboard code kept in its own client script | Other platforms (Windows, X11) can get their own adapter later without touching the server. |
| Latest item kept in memory until 0.3.0 | Smallest possible first version; replaced by SQLite in 0.4.0. |
| Version history in `CHANGELOG.md`, reasons in `DESIGN.md` | Changelog says *what* changed; this file says *why*. |
| One version number for software and design document | Avoids confusion; both are bumped together at each release. |
| systemd user services | Manual start/stop/restart, automatic restart on crash, and logs through journalctl. |
| Receiver polled the server until 0.4.0 | Simplest approach that worked; replaced by WebSocket notifications in 0.5.0. |
| Loop prevention by server dedup plus receiver check | Identical text never bumps `seq`, and the receiver never rewrites a clipboard that already matches. |
| Receiver does not apply the existing text at startup | Starting the service must never overwrite what the user just copied. |
| SQLite for history (standard library, no new dependency) | Simple, a single file, survives restarts, enough for one user. |
| `seq` uses `AUTOINCREMENT` | Numbers are never reused after old rows are deleted, so "has `seq` changed?" stays reliable across restarts. |
| History list shows previews; full text is fetched on demand | Keeps responses small, as in the original design. |
| Tapping a history item does not change the latest item | Looking at old items must never overwrite the laptop clipboard by accident; the user can still press Send. |
| History rendered as plain text in the page | Clipboard content is untrusted and may contain HTML or script. |
| Database file is owner-only (`chmod 600` and `UMask=0077`) | The file holds recent clipboard content in readable form, possibly including secrets. |
| WebSocket messages carry only `seq`; content is fetched over HTTP | Keeps messages tiny and keeps one code path for fetching, as in the original design. |
| Server sends the current `seq` when a client connects | A client that was offline (sleep, restart) catches up without extra logic. |
| Notify only after the database commit | A client reacting to a notification must always find the new item. |
| Exponential backoff on reconnect (1 s up to 15 s) | Avoids a reconnect storm when the server is down or restarting. |
| Cap of 20 WebSocket clients and a 2 s send timeout | Bounded resources; one slow or dead client cannot block the others. |
| Page re-checks on blur, on tab visibility and on reconnect | Without polling, a notification received while typing would otherwise be missed. |
| Receiver runs in its own virtual environment | The standard library has no WebSocket client, so it needs the `websockets` package; the venv keeps it separate from the system Python. |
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
| The server certificate is re-issued on every server start | It must list the laptop's current IP addresses, which change with the hotspot; the tablet trusts the CA, not each certificate. |
| The CA's private key stays on the laptop, outside the repository | Whoever holds it can impersonate any site to devices that trust the CA. |
| CA certificate copied to the tablet over the local network, then its fingerprint is compared | The copy channel is not authenticated; the fingerprint check detects tampering. |
| Laptop client settings in `~/.config/clipbridge/client.json` (mode 0600) | Removes the hard-coded address and gives the token one private place. |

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

---

## 8. Known limitations and risks (v0.6.0)

- **Every paired device has full access.** It can read all 50 history items and put text into the laptop clipboard. There are no per-device permissions.
- **Tokens never expire or rotate.** A lost device must be removed by hand (`devices.py remove`).
- **The certificate lists the IP addresses the laptop had when the server started.** If the laptop joins the hotspot after the server started, the tablet will refuse the certificate until `systemctl --user restart clipbridge-server` re-issues it.
- **The tablet's pairing belongs to the address it was made at.** If the laptop's IP changes, the browser treats the new address as a new site and the tablet has to be paired again. The CA stays trusted.
- **The certificate authority's private key is the most sensitive file in the project.** The tablet and the laptop trust anything it signs. It must stay on the laptop, must not be backed up to cloud storage and must not be committed. Android shows a standing "network may be monitored" notice for any user-installed CA.
- **The pairing endpoint is reachable by anyone who can reach the server.** It is protected by the code, the 2-minute lifetime and the 5-attempt limit. A hostile device can burn a code (5 wrong guesses wipe it), which only costs the user a new code.
- **No `Host` check on the plain HTTP endpoints.** A DNS-rebinding page could load the (data-free) page or try pairing codes within the attempt limit, but cannot read data without a token.
- **No rate limit on the data endpoints.** A paired device could flood the server (each text is limited to 100,000 characters).
- **History is stored unencrypted on disk.** The file is readable only by the owner, but anything copied (including passwords) stays there until it is pushed out by newer items or the file is deleted. There is no delete button yet.
- **Everything copied is sent**, with no filtering. Do not copy secrets you would not want on the tablet.
- **Re-running `register.py` on the laptop** creates a new device record and leaves the old one; remove it with `devices.py`.
- **The server listens on all network interfaces** and starts at every login. Only paired devices get data, but the pairing endpoint stays reachable.
- **Hyprland / Wayland only** for the laptop client.
- **If the laptop sleeps or the server stops, syncing pauses.** Clients reconnect automatically and pick up the latest item, but intermediate items are not replayed (they remain visible in the history list).
- **Other hotspots may block device-to-device traffic.** The current phone does not.
- **The tablet page still needs a manual paste before Send.** Over HTTPS a "paste from clipboard" button is now technically possible but not built yet; fully automatic sending needs the Android app (0.8.0).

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
| 0.7.0 | Images | MIME-aware binary transfer, size limits, file cleanup. Now travels over TLS and requires a token. |
| 0.8.0 | Android app (Kotlin) | Replace (or complement) the browser page; test against Android background clipboard rules; certificate pinning received during pairing instead of installing a CA. |
| 0.9.0 | Cross-platform | Windows clipboard adapter, mDNS discovery (also fixes the IP and certificate problem), workaround for hotspots that isolate devices. |
| 1.0.0 | Public release | README, licence, install instructions. |

---

## 10. Open questions

- Which Android version is on the tablet and the phone, and what clipboard access is allowed in the background?
- Should pairing also be possible with a QR code (a convenience on top of the 6-digit code)?
- Should tokens expire or rotate, and should the server show a device list through the page?
- How should the Android app trust the server: certificate pinning during pairing, the installed CA, or both?
- How can the certificate stay valid when the laptop's IP changes without restarting the server (a hostname through mDNS, or reloading the certificate)?
- Which licence for the public release?
- How should the project handle hotspots that isolate clients (laptop as the hotspot, overlay network, relay)?
- Should users be able to exclude certain content or apps from syncing?
- Should history be browsable from the laptop too, and should there be a way to delete items or clear history?
- Should the plain HTTP endpoints also check the `Host` header, and should the data endpoints be rate-limited?
- How should the project be packaged so that friends on other systems can set up the server and the CA without manual steps?

---

## 11. Change record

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
