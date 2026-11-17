#!/usr/bin/env bash
# Starts the ClipBridge server (uses the venv inside server/).
cd "$(dirname "$0")/../server" || exit 1
exec .venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
