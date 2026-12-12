#!/bin/sh
# Trialog: adds a shortcut to the menu and the desktop of the CURRENT user. No sudo.
set -e
# messages: English, or Bulgarian on a Bulgarian system
case "${LC_ALL:-${LC_MESSAGES:-$LANG}}" in bg*) m() { echo "$2"; };; *) m() { echo "$1"; };; esac
DIR="$(dirname "$(readlink -f "$0")")"
command -v python3 >/dev/null || { m "python3 is required (sudo apt install python3)" "Нужен е python3 (sudo apt install python3)"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || { m "Python 3.9+ is required" "Нужен е Python 3.9+"; exit 1; }
command -v curl >/dev/null || { m "curl is required (sudo apt install curl)" "Нужен е curl (sudo apt install curl)"; exit 1; }
command -v xdg-open >/dev/null || m "Note: xdg-open is missing; open http://127.0.0.1:8765 manually" "Внимание: няма xdg-open; отваряй ръчно http://127.0.0.1:8765"
chmod +x "$DIR/trialog-launch.sh"
[ -f "$DIR/agents.json" ] || cp "$DIR/agents.example.json" "$DIR/agents.json"
ENTRY="[Desktop Entry]
Version=1.0
Type=Application
Name=Trialog
Comment=A team of equal AIs (Claude, ChatGPT, Grok, Gemini…)
Comment[bg]=Равноправен екип от ИИ (Claude, ChatGPT, Grok, Gemini…)
Exec=$DIR/trialog-launch.sh
Icon=system-users
Terminal=false
Categories=Utility;"
mkdir -p "$HOME/.local/share/applications"
printf '%s\n' "$ENTRY" > "$HOME/.local/share/applications/trialog.desktop"
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$DESK" ]; then
  printf '%s\n' "$ENTRY" > "$DESK/Trialog.desktop"
  chmod +x "$DESK/Trialog.desktop"
  # XFCE/GNOME: marks the starter as trusted, so it does not ask on the first start
  command -v gio >/dev/null && {
    gio set -t string "$DESK/Trialog.desktop" metadata::xfce-exe-checksum "$(sha256sum "$DESK/Trialog.desktop" | cut -d' ' -f1)" 2>/dev/null || true
    gio set "$DESK/Trialog.desktop" metadata::trusted true 2>/dev/null || true; }
  m "Shortcut: $DESK/Trialog.desktop" "Пряк път: $DESK/Trialog.desktop"
fi
m "Done. Start Trialog from the menu or the desktop, or run: $DIR/trialog-launch.sh" "Готово. Пусни Trialog от менюто/десктопа или: $DIR/trialog-launch.sh"
REMOVE="rm ~/.local/share/applications/trialog.desktop \"$DESK/Trialog.desktop\""
m "To remove: $REMOVE" "Махане: $REMOVE"
