#!/bin/sh
# Trialog for Linux: starts the program in the background (if it is not running) and opens the browser.
DIR="$(dirname "$(readlink -f "$0")")"
mkdir -p "$DIR/state"
if curl -s -o /dev/null "http://127.0.0.1:${TRIALOG_PORT:-8765}/api/overview" 2>/dev/null; then
  exec python3 "$DIR/trialog.py" --open
fi
setsid nohup python3 "$DIR/trialog.py" --open >>"$DIR/state/server.log" 2>&1 < /dev/null &
