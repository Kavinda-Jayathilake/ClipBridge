# ClipBridge — Design

**Version:** 0.2.0 (same number as the software; see `CHANGELOG.md`)  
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

## 2. Current scope (v0.2.0)

| Included | Not included yet |
|---|---|
| Text only | Images |
| Laptop → tablet direction | Tablet → laptop |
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
┌──────────────────────────────┐                  ┌───────────────────┐
│ wl-paste --watch             │                  │ Browser           │
│    │ runs on each change     │                  │  http://<ip>:8000 │
│    ▼                         │                  │    │ polls /latest│
│ client/post.py ──POST──┐     │                  │    ▼              │
│                        ▼     │   phone hotspot  │ shows text +      │
│ server/main.py (FastAPI) ◄───┼──────────────────┼─ Copy button      │
│  keeps latest text in memory │                  └───────────────────┘
└──────────────────────────────┘
```

Flow: the user copies text on the laptop → `wl-paste --watch` notices the change → runs `post.py` with the text → `post.py` sends it to the server → the tablet page polls the server and shows the new text → the user taps Copy.

---

## 4. Components

### 4.1 Server — `server/main.py`
- Python + FastAPI, run with uvicorn on `0.0.0.0:8000`.
- Keeps one record in memory: `{"seq": int, "text": str}`.
- `seq` increases by one only when the text actually changes (avoids duplicate updates).
- Rejects text longer than `MAX_CHARS` (100,000 characters) with HTTP 413.
- State is lost when the server stops (accepted for now).

### 4.2 Laptop client — `client/post.py`
- Reads the new clipboard text from standard input.
- Ignores empty text.
- Sends it to the server using only Python's standard library (`urllib`), so it needs no virtual environment.
- On failure, prints a message to stderr and exits without crashing.
- Started by the `clipbridge-watcher` service (see 4.4), which runs: `wl-paste --type text --watch python ~/clipbridge/client/post.py`

### 4.3 Tablet page — served by the server at `/`
- A single HTML page with a read-only text box and a Copy button.
- JavaScript polls `/api/v1/text/latest` every 1.5 seconds and updates the box when `seq` changes.
- Copy uses the modern clipboard API when available (HTTPS only) and falls back to `document.execCommand('copy')`, which works over plain HTTP.

### 4.4 Services — `systemd/`
- `clipbridge-server.service` runs the FastAPI server with the venv's uvicorn on `0.0.0.0:8000`; restarts on failure.
- `clipbridge-watcher.service` runs `wl-paste --type text --watch` with `client/post.py`; always restarts, so it recovers if it starts before the Wayland session is ready.
- Both are user services (`systemctl --user ...`) installed from `~/.config/systemd/user/`, enabled at login.
- Wayland variables are passed to systemd with `dbus-update-activation-environment` in the Hyprland config.
- Manual control: `start`, `stop`, `restart`, `status`; logs with `journalctl --user -u <service> -f`.

---

## 5. API (v0.2.0)

| Method | Path | Purpose | Response |
|---|---|---|---|
| POST | `/api/v1/text` | Send new text. Body: `{"text": "..."}` | `{"seq": n, "text": "..."}` (413 if too large) |
| GET | `/api/v1/text/latest` | Get the latest text | `{"seq": n, "text": "..."}` |
| GET | `/` | Tablet web page | HTML |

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

---

## 7. Tested assumptions

- **Hotspot device-to-device traffic (tested 17 Nov 2026):** the tablet can reach a web server running on the laptop over the phone hotspot. The hotspot does not isolate clients, so a laptop-hosted server works on this network.
- **Tablet Copy button (tested 17 Nov 2026):** works in the tablet's browser over plain HTTP using the fallback copy method.

---

## 8. Known limitations and risks (v0.2.0)

- **No authentication or encryption.** Anyone on the same hotspot who knows the address can read or post clipboard text. Acceptable only for a private test on a trusted network. Do not copy passwords or secrets while it is running. Fixed in the security step.
- **Everything copied is sent**, with no filtering.
- **The server IP can change** (DHCP), so the tablet address must be re-entered sometimes.
- **Latest text is lost** when the server restarts.
- **Hyprland / Wayland only** for the laptop client.
- **If the laptop sleeps or the server stops,** syncing stops.
- **Other hotspots may block device-to-device traffic.** The current phone does not.
- **The server now starts at every login** and listens on all networks you join, with no authentication. Stop it with `systemctl --user stop clipbridge-server` on untrusted Wi-Fi.

---

## 9. Roadmap (one step at a time)

Each step ends with a working system, a new version number, and a new `CHANGELOG.md` entry. The step number is the version number.

| Version | Goal | Notes |
|---|---|---|
| 0.1.0 ✅ | First working version | Text from laptop to tablet web page. |
| 0.2.0 ✅ | systemd user services (start/stop/restart, auto-start at login) | Done. Still to do in a later step: server address in a config value instead of hardcoded. |
| 0.3.0 | Tablet → laptop | Laptop writes incoming text with `wl-copy`; add loop prevention so a received item is not re-sent. |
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
