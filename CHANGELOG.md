# Changelog

## [0.1.0] - 2026-11-17
### Added
- FastAPI server with endpoints to post and fetch the latest text
- Web page that shows the latest text with a Copy button
- Linux (Wayland) watcher that sends copied text to the server

## [0.2.0] - 2026-11-17
### Added
- systemd user services for the server (`clipbridge-server`) and the clipboard watcher (`clipbridge-watcher`)
- Unit files kept in the repo under `systemd/`
- Auto-start at login, automatic restart on failure, logs via `journalctl --user`
