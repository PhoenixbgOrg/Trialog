#!/bin/sh
# Trialog for macOS: double-click (the first time: right-click → Open).
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "Python 3 is required: https://www.python.org/downloads/"; read -r _; exit 1; }
exec python3 trialog.py --open
