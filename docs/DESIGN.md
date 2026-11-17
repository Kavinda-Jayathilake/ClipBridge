# ClipBridge — Design

**Version:** 0.3.0 (same number as the software; see `CHANGELOG.md`)  
**Date:** 17 November 2026  
**Repository status:** private

> Guiding rule: *first do it, then do it right, then make it better.*
> Build one small step at a time. Every step must work before the next one starts.

> Version rule: this document and the software always share one version number. When a step is released, bump both and add an entry to `CHANGELOG.md` and to section 11 below.

---

## 1. Purpose

ClipBridge copies text on one device and makes it available on another device on the same local network.

**The problem it solves:** the author searches on a Linux laptop but takes notes on an Android tablet. Both connect to the internet through the same phone hotspot. Moving a link or a snippet between them is slow and annoying.

**Final goal:** any device on a local network can copy and share clipboard content with any other device, on any OS, with no cloud service. Later, an open-source release for friends (Linux, Windows, Android).

---

## 2. Current scope (v0.3.0)

| Included | Not included yet |
|---|---|
| Text only | Images |
| Both directions: laptop ↔ tablet (tablet sends by pasting into the page and tapping Send) | Automatic sending from the tablet (needs the Android app) |
| Latest text only | History |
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
│  keeps latest text in memory │                  └────────────────────┘
│                        ▲     │
│ client/receive.py ─GET─┘     │
│    │ new text → wl-copy      │
│    ▼ laptop clipboard        │
└──────────────────────────────┘
```

Laptop → tablet: the user copies text on the laptop → `wl-paste --watch` notices the change → runs `post.py` with the text → `post.py` sends it to the server → the tablet page polls the server and shows the new text → the user taps Copy.

Tablet → laptop: the user pastes or types text in the tablet page and taps Send → the page posts it to the server → `receive.py` sees the new `seq` → writes the text to the laptop clipboard with `wl-copy`.

## 4. Components

### 4.1 Server — `server/main.py`
- Python + FastAPI, run with uvicorn on `0.0.0.0:8000`.
- Keeps one record in memory: `{"seq": int, "text": str}`.
- `seq` increases by one only when the text actually changes (avoids duplicate updates).
- Rejects text longer than `MAX_CHARS` (100,000 characters) with HTTP 413.
- State is lost when the server stops (accepted for now).

### 4.2 Laptop clients — `client/post.py` and `client/receive.py`
**`server.py` (v0.1.0):**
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

### 4.3 Tablet page — served by the server at `/`
- A single HTML page with an editable text box, a **Send to laptop** button and a **Copy** button.
- JavaScript polls `/api/v1/text/latest` every 1.5 seconds and updates the box when `seq` changes, but not while the user has the box focused (so typing is not overwritten).
- **Send to laptop** posts the box content to `POST /api/v1/text`.
- Copy uses the modern clipboard API when available (HTTPS only) and falls back to `document.execCommand('copy')`, which works over plain HTTP.

### 4.4 Services — `systemd/`
- `clipbridge-server.service` runs the FastAPI server with the venv's uvicorn on `0.0.0.0:8000`; restarts on failure.
- `clipbridge-watcher.service` runs `wl-paste --type text --watch` with `client/post.py`; always restarts, so it recovers if it starts before the Wayland session is ready.
- `clipbridge-receiver.service` runs `client/receive.py`; always restarts, and starts after the server.
- All three are user services (`systemctl --user ...`) installed from `~/.config/systemd/user/`, enabled at login.
- Wayland variables are passed to systemd with `dbus-update-activation-environment` in the Hyprland config.
- Manual control: `start`, `stop`, `restart`, `status`; logs with `journalctl --user -u <service> -f`.

---

## 5. API (v0.3.0)

| Method | Path | Purpose | Response |
|---|---|---|---|
| POST | `/api/v1/text` | Send new text. Body: `{"text": "..."}` | `{"seq": n, "text": "..."}` (413 if too large) |
| GET | `/api/v1/text/latest` | Get the latest text | `{"seq": n, "text": "..."}` |
| GET | `/` | Tablet web page | HTML |

The API is unchanged since 0.1.0: the tablet sends text through the same `POST /api/v1/text` endpoint the laptop uses.
The `/api/v1/` prefix is kept so the API can change later without breaking old clients.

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
| Server keeps state in memory | Smallest possible first version; persistence comes in a later step. |
| Version history in `CHANGELOG.md`, reasons in `DESIGN.md` | Changelog says *what* changed; this file says *why*. |
| One version number for software and design document | Avoids confusion; both are bumped together at each release. |
| systemd user services | Manual start/stop/restart, automatic restart on crash, and logs through journalctl. |
| Receiver polls the server instead of using a push connection | Simplest approach that works; WebSockets come in 0.5.0. |
| Loop prevention by server dedup plus receiver check | Identical text never bumps `seq`, and the receiver never rewrites a clipboard that already matches. |
| Receiver does not apply the existing text at startup | Starting the service must never overwrite what the user just copied. |

---

## 7. Tested assumptions

- **Hotspot device-to-device traffic (tested 17 Nov 2026):** the tablet can reach a web server running on the laptop over the phone hotspot. The hotspot does not isolate clients, so a laptop-hosted server works on this network.
- **Tablet Copy button (tested 17 Nov 2026):** works in the tablet's browser over plain HTTP using the fallback copy method.
- **Tablet → laptop (tested 17 Nov 2026):** text sent from the tablet page lands in the laptop clipboard; `seq` stays stable afterwards, so there is no echo loop.

---

## 8. Known limitations and risks (v0.3.0)

- **No authentication or encryption.** Anyone on the same hotspot who knows the address can read or post clipboard text. 
- **Since 0.3.0, posted text is written into the laptop clipboard automatically**, so a hostile device could place a malicious command there to be pasted into a terminal. Use only on a trusted network; stop the server on any other network. Fixed in the security step (0.6.0).
- **Everything copied is sent**, with no filtering.
- **The server IP can change** (DHCP), so the tablet address must be re-entered sometimes.
- **Latest text is lost** when the server restarts.
- **Hyprland / Wayland only** for the laptop client.
- **If the laptop sleeps or the server stops,** syncing stops.
- **Other hotspots may block device-to-device traffic.** The current phone does not.
- **The server now starts at every login** and listens on all networks you join, with no authentication. Stop it with `systemctl --user stop clipbridge-server` on untrusted Wi-Fi.
- **The tablet page cannot read the tablet clipboard.** The user pastes into the box manually, then taps Send. Automatic sending needs the Android app (0.8.0).

---

## 9. Roadmap (one step at a time)

Each step ends with a working system, a new version number, and a new `CHANGELOG.md` entry. The step number is the version number.

| Version | Goal | Notes |
|---|---|---|
| 0.1.0 ✅ | First working version | Text from laptop to tablet web page. |
| 0.2.0 ✅ | systemd user services (start/stop/restart, auto-start at login) | Done. Still to do in a later step: server address in a config value instead of hardcoded. |
| 0.3.0 ✅ | Tablet → laptop | Done: Send button on the page, `receive.py` with `wl-copy`, loop prevention. |
| 0.4.0 | History | Keep the last N items; store in SQLite so history survives restarts. |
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

---

## 11. Change record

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
