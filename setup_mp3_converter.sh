#!/bin/bash
# Installs MP3 Converter and its desktop icon.
# Run once:  bash setup_mp3_converter.sh
set -e
URL="https://raw.githubusercontent.com/ji2o00/mp3-converter/main/mp3_converter.py"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/mp3-converter"
MENU="$HOME/.local/share/applications"
mkdir -p "$APP" "$MENU"
if ! command -v ffmpeg >/dev/null || ! /usr/bin/python3 -c "import mutagen, gi; gi.require_version('Gtk','3.0')" 2>/dev/null; then
  echo "Installing what it needs (it may ask for your password)..."
  sudo apt install -y ffmpeg python3-mutagen python3-gi gir1.2-gtk-3.0
fi
if [ -f "$HERE/mp3_converter.py" ]; then
  cp "$HERE/mp3_converter.py" "$APP/mp3_converter.py"
else
  echo "Downloading the app..."
  /usr/bin/python3 -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" "$URL" "$APP/mp3_converter.py"
fi
cat > "$MENU/mp3-converter.desktop" <<DEND
[Desktop Entry]
Type=Application
Name=MP3 Converter
Comment=Make MP3 copies of M4A and Opus songs
Exec=/usr/bin/python3 "$APP/mp3_converter.py"
Icon=audio-x-generic
Terminal=false
Categories=AudioVideo;
DEND
chmod +x "$MENU/mp3-converter.desktop"
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$DESK" ]; then cp "$MENU/mp3-converter.desktop" "$DESK/" && chmod +x "$DESK/mp3-converter.desktop"; fi
echo "All set. Double-click MP3 Converter on your desktop, or find it in the menu."
