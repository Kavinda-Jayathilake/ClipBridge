# Changelog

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

