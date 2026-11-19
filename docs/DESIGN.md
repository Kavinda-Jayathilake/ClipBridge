# ClipBridge — Design

**Version:** 0.4.0 (same number as the software; see `CHANGELOG.md`)  
**Date:** 19 November 2026  
**Repository status:** private

> Guiding rule: *first do it, then do it right, then make it better.*
> Build one small step at a time. Every step must work before the next one starts.

> Version rule: this document and the software always share one version number. When a step is released, bump both and add an entry to `CHANGELOG.md` and to section 11 below.

---

## 1. Purpose

I search on my Linux laptop but take my notes on an Android tablet, and both of them get their internet from my phone's hotspot. Every link or snippet I found on the laptop had to reach the tablet in some roundabout way, and the same in the other direction. ClipBridge fixes that: copy on one device, paste on the other, over the local network, with no cloud service involved.

The longer-term goal is to make it useful for anyone with the same problem: any device on a local network, on any OS (Linux, Windows, Android), released later as an open-source project for friends.

---

## 2. Current scope (v0.4.0)

| Included | Not included yet |
|---|---|
| Text only | Images |
| Both directions: laptop ↔ tablet (tablet sends by pasting into the page and tapping Send) | Automatic sending from the tablet (needs the Android app) |
| Last 50 text items kept in SQLite and listed on the tablet page | Browsing or picking history items from the laptop |
| Browser page on the tablet | Native Android app |
| Polling every 1.5 seconds | WebSockets |
| Plain HTTP on the local network | TLS, pairing, authentication |
| Hyprland / Wayland laptop | X11, Windows, macOS |
| Manual server IP entry | Automatic discovery (mDNS) |
| systemd user services (start/stop/restart) | Config file for settings |

---

## 3. Architecture

```
 Laptop (Arch Linux, Hyprland)                        Tablet (Android)
┌──────────────────────────────┐                  ┌────────────────────┐
│ wl-paste --watch             │                  │ Browser            │
│    │ runs on each change     │                  │  http://<ip>:8000  │
│    ▼                         │                  │    │ polls /latest │
│ client/post.py ──POST──┐     │                  │    ▼               │
│                        ▼     │   phone hotspot  │ shows text,        │
│ server/main.py (FastAPI) ◄───┼──────────────────┼─ Copy / Send ──────┤
│  last 50 items in SQLite     │                  │ History list       │
│                        ▲     │                  └────────────────────┘
│ client/receive.py ─GET─┘     │
│    │ new text → wl-copy      │
│    ▼ laptop clipboard        │
└──────────────────────────────┘
```

Laptop → tablet: the user copies text on the laptop → `wl-paste --watch` notices the change → runs `post.py` with the text → `post.py` sends it to the server → the tablet page polls the server and shows the new text → the user taps Copy.

Tablet → laptop: the user pastes or types text in the tablet page and taps Send → the page posts it to the server → `receive.py` sees the new `seq` → writes the text to the laptop clipboard with `wl-copy`.

History: the server stores every new item (up to 50). The tablet page lists them with a short preview; tapping one loads its full text into the box, where it can be copied or sent to the laptop.

---

## 4. Components

### 4.1 Server — `server/main.py`
- Python + FastAPI, run with uvicorn on `0.0.0.0:8000`.
- Stores items in a SQLite database, `server/clipbridge.db`, using Python's built-in `sqlite3`. Table `items(seq, text, created_at)`.
- `seq` is an `AUTOINCREMENT` number, so it is never reused, even after old items are deleted or the server restarts.
- A new item is added only when its text differs from the latest item (this avoids duplicates and ends echo loops).
- Keeps the latest 50 items (`MAX_HISTORY`); older ones are deleted as new ones arrive.
- Rejects text longer than `MAX_CHARS` (100,000 characters) with HTTP 413.
- A lock around writes keeps the "is it new?" check and the insert consistent when two requests arrive together.
- The database file is created with owner-only permissions (`chmod 600` in code, plus `UMask=0077` in the service).
- History and the latest item survive server restarts.

### 4.2 Laptop clients — `client/post.py` and `client/receive.py`
**`post.py` (v0.1.0):**
- Reads the new clipboard text from standard input.
- Ignores empty text.
- Sends it to the server using only Python's standard library (`urllib`), so it needs no virtual environment.
- On failure, prints a message to stderr and exits without crashing.
- Started by the `clipbridge-watcher` service (see 4.4), which runs: `wl-paste --type text --watch python ~/clipbridge/client/post.py`

**`receive.py` (added in v0.3.0):**
- Checks `/api/v1/text/latest` once a second.
- On first contact it only remembers the current `seq` and does not touch the clipboard.
- When `seq` changes and the text is not empty and differs from the current laptop clipboard, it writes the text with `wl-copy`.
- Uses only Python's standard library.
- Started by the `clipbridge-receiver` service (see 4.4).
- **Loop prevention:** writing to the clipboard triggers `post.py`, which posts the same text again. The server ignores text identical to the latest, so `seq` does not change and the loop ends. The receiver also skips the write when the clipboard already holds that text.

Neither client script changed in 0.4.0.

### 4.3 Tablet page — served by the server at `/`
- A single HTML page with an editable text box, a **Send to laptop** button and a **Copy** button.
- JavaScript polls `/api/v1/text/latest` every 1.5 seconds and updates the box when `seq` changes, but not while the user has the box focused (so typing is not overwritten).
- **Send to laptop** posts the box content to `POST /api/v1/text`.
- Copy uses the modern clipboard API when available (HTTPS only) and falls back to `document.execCommand('copy')`, which works over plain HTTP.
- **History list (added in v0.4.0):** reloaded whenever `seq` changes. Each entry shows the time and a short preview. Tapping an entry fetches its full text into the box. This does not change which item is the latest.
- The history list is built as plain text (`textContent`, never `innerHTML`), so copied text that contains HTML or script cannot run inside the page.

### 4.4 Services — `systemd/`
- `clipbridge-server.service` runs the FastAPI server with the venv's uvicorn on `0.0.0.0:8000`; restarts on failure; `UMask=0077` so files it creates are private to the user.
- `clipbridge-watcher.service` runs `wl-paste --type text --watch` with `client/post.py`; always restarts, so it recovers if it starts before the Wayland session is ready.
- `clipbridge-receiver.service` runs `client/receive.py`; always restarts, and starts after the server.
- All three are user services (`systemctl --user ...`) installed from `~/.config/systemd/user/`, enabled at login.
- Wayland variables are passed to systemd with `dbus-update-activation-environment` in the Hyprland config.
- Manual control: `start`, `stop`, `restart`, `status`; logs with `journalctl --user -u <service> -f`.

---

## 5. API (v0.4.0)

| Method | Path | Purpose | Response |
|---|---|---|---|
| POST | `/api/v1/text` | Send new text. Body: `{"text": "..."}` | `{"seq": n, "text": "..."}` (413 if too large) |
| GET | `/api/v1/text/latest` | Get the latest text | `{"seq": n, "text": "..."}` |
| GET | `/api/v1/history` | List recent items, newest first. Optional `limit` (1–50) | `[{"seq", "preview", "length", "created_at"}, ...]` |
| GET | `/api/v1/history/{seq}` | Get the full text of one item | `{"seq", "text", "created_at"}` (404 if not found) |
| GET | `/` | Tablet web page | HTML |

- `preview` is the first 100 characters of the text; `length` is the full length, so a client can tell when the preview is cut short.
- `created_at` is a UTC timestamp in ISO 8601 format.
- The first two endpoints are unchanged since 0.1.0: the tablet sends text through the same `POST /api/v1/text` endpoint the laptop uses.
- The `/api/v1/` prefix is kept so the API can change later without breaking old clients.

---

## 6. Decisions and reasons

| Decision | Reason |
|---|---|
| Central server on the laptop | One place decides what the latest item is; simple for 2+ devices. |
| Python + FastAPI | Quick to build, easy to read, runs on Linux and Windows. |
| Browser page instead of an Android app for now | Reaches a working result fast and avoids Android's background clipboard limits. |
| Polling instead of WebSockets | Simplest thing that works; replace when needed. |
| `wl-paste --watch` for clipboard detection | Built into `wl-clipboard`; no custom Wayland code needed. |
| Clipboard code kept in its own client script | Other platforms (Windows, X11) can get their own adapter later without touching the server. |
| Latest item kept in memory until 0.3.0 | Smallest possible first version; replaced by SQLite in 0.4.0. |
| Version history in `CHANGELOG.md`, reasons in `DESIGN.md` | Changelog says *what* changed; this file says *why*. |
| One version number for software and design document | Avoids confusion; both are bumped together at each release. |
| systemd user services | Manual start/stop/restart, automatic restart on crash, and logs through journalctl. |
| Receiver polls the server instead of using a push connection | Simplest approach that works; WebSockets come in 0.5.0. |
| Loop prevention by server dedup plus receiver check | Identical text never bumps `seq`, and the receiver never rewrites a clipboard that already matches. |
| Receiver does not apply the existing text at startup | Starting the service must never overwrite what the user just copied. |
| SQLite for history (standard library, no new dependency) | Simple, a single file, survives restarts, enough for one user. |
| `seq` uses `AUTOINCREMENT` | Numbers are never reused after old rows are deleted, so "has `seq` changed?" stays reliable across restarts. |
| History list shows previews; full text is fetched on demand | Keeps responses small, as in the original design. |
| Tapping a history item does not change the latest item | Looking at old items must never overwrite the laptop clipboard by accident; the user can still press Send. |
| History rendered as plain text in the page | Clipboard content is untrusted and may contain HTML or script. |
| Database file is owner-only (`chmod 600` and `UMask=0077`) | The file holds recent clipboard content in readable form, possibly including secrets. |

---

## 7. Tested assumptions

- **Hotspot device-to-device traffic (tested 17 Nov 2026):** the tablet can reach a web server running on the laptop over the phone hotspot. The hotspot does not isolate clients, so a laptop-hosted server works on this network.
- **Tablet Copy button (tested 17 Nov 2026):** works in the tablet's browser over plain HTTP using the fallback copy method.
- **Tablet → laptop (tested 17 Nov 2026):** text sent from the tablet page lands in the laptop clipboard; `seq` stays stable afterwards, so there is no echo loop.
- **History (tested 19 Nov 2026):** items survive a server restart with the same `seq`; posting identical text twice does not add an item; after posting more than 50 items only 50 remain; the tablet page lists them and loads an older item into the box.
- **Database permissions (tested 19 Nov 2026):** `clipbridge.db` is created as `-rw-------`.

---

## 8. Known limitations and risks (v0.4.0)

- **No authentication or encryption.** Anyone on the same hotspot who knows the address can read or post clipboard text. Acceptable only for a private test on a trusted network. Do not copy passwords or secrets while it is running.
- **Since 0.3.0, posted text is written into the laptop clipboard automatically**, so a hostile device could place a malicious command there to be pasted into a terminal. Use only on a trusted network; stop the server on any other network. Fixed in the security step (0.6.0).
- **Since 0.4.0, the last 50 items are readable through `/api/v1/history`** by anyone who can reach the server, not just the latest one.
- **History is stored unencrypted on disk.** The file is readable only by the owner, but anything copied (including passwords) stays there until it is pushed out by newer items or the file is deleted. There is no delete button yet.
- **Everything copied is sent**, with no filtering.
- **The server IP can change** (DHCP), so the tablet address must be re-entered sometimes.
- **Hyprland / Wayland only** for the laptop client.
- **If the laptop sleeps or the server stops,** syncing stops.
- **Other hotspots may block device-to-device traffic.** The current phone does not.
- **The server starts at every login** and listens on all networks you join, with no authentication. Stop it with `systemctl --user stop clipbridge-server` on untrusted Wi-Fi.
- **The tablet page cannot read the tablet clipboard.** The user pastes into the box manually, then taps Send. Automatic sending needs the Android app (0.8.0).

---

## 9. Roadmap (one step at a time)

Each step ends with a working system, a new version number, and a new `CHANGELOG.md` entry. The step number is the version number.

| Version | Goal | Notes |
|---|---|---|
| 0.1.0 ✅ | First working version | Text from laptop to tablet web page. |
| 0.2.0 ✅ | systemd user services (start/stop/restart, auto-start at login) | Done. Still to do in a later step: server address in a config value instead of hardcoded. |
| 0.3.0 ✅ | Tablet → laptop | Done: Send button on the page, `receive.py` with `wl-copy`, loop prevention. |
| 0.4.0 ✅ | History | Done: last 50 text items in SQLite, history list on the tablet page, full text on demand. |
| 0.5.0 | WebSockets | Replace polling with push notifications. |
| 0.6.0 | Basic security | Pairing token, authentication, restrict who can connect, then TLS. |
| 0.7.0 | Images | MIME-aware binary transfer, size limits, file cleanup. |
| 0.8.0 | Android app (Kotlin) | Replace the browser page; test against Android background clipboard rules. |
| 0.9.0 | Cross-platform | Windows clipboard adapter, mDNS discovery, workaround for hotspots that isolate devices. |
| 1.0.0 | Public release | README, licence, install instructions. |

---

## 10. Open questions

- Which Android version is on the tablet and the phone, and what clipboard access is allowed in the background?
- How should pairing work (QR code, short code, manual token)?
- What trust model for TLS fits a local-only server (for example, pinning a certificate fingerprint)?
- Which licence for the public release?
- How should the project handle hotspots that isolate clients (laptop as the hotspot, overlay network, relay)?
- Should users be able to exclude certain content or apps from syncing?
- Should history be browsable from the laptop too, and should there be a way to delete items or clear history?

---

## 11. Change record

### 0.4.0 — 19 Nov 2026
- **Decision changed:** where clipboard data is stored (was one in-memory item).
- **Previous decision:** the server kept only the latest text in memory, lost on restart.
- **New decision:** the server stores the last 50 text items in SQLite; two new endpoints list history and return one item; the tablet page shows a history list.
- **Reason:** a longer history is useful in daily use, and it removes the "latest text lost on restart" limitation. Images were considered for this step but postponed (still 0.7.0).
- **Impact:** `server/main.py` rewritten around SQLite; new endpoints `GET /api/v1/history` and `GET /api/v1/history/{seq}`; changed tablet page; `UMask=0077` added to the server service; `*.db` files ignored by git. Client scripts and the existing two endpoints are unchanged. New exposure: the last 50 items are readable by anyone who can reach the server (section 8).
- **Compatibility:** none needed; the database is created automatically on first start.
- **Status:** implemented.

### 0.3.0 — 17 Nov 2026
- **Decision changed:** sync direction (was laptop → tablet only).
- **Previous decision:** one-way sync from the laptop to the tablet.
- **New decision:** two-way sync. The tablet page gets an editable box and a Send button; a new laptop script `receive.py` applies new text to the clipboard with `wl-copy`.
- **Reason:** the real workflow needs text to move in both directions.
- **Impact:** new file `client/receive.py` and a new service `clipbridge-receiver`; changed tablet page; no API or data changes. Security risk increased: posted text now reaches the laptop clipboard automatically (section 8).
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
