#!/usr/bin/env bash
# Watches the Wayland clipboard and sends copied text to the server.
exec wl-paste --type text --watch python "$(dirname "$0")/../client/post.py"
