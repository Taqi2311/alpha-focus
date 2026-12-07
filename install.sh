#!/usr/bin/env bash
set -e

APP_DIR="$HOME/.local/share/alpha-focus"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
AUTOSTART_DIR="$HOME/.config/autostart"

echo "=== Installing Alpha Focus & AI Study Room ==="

if command -v apt >/dev/null 2>&1; then
    echo "Detected Debian/Ubuntu/Zorin OS..."
    sudo apt update
    sudo apt install -y python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 python3-mss python3-psutil mpv yt-dlp xdotool wmctrl xinput
elif command -v dnf >/dev/null 2>&1; then
    echo "Detected Fedora/RHEL..."
    sudo dnf install -y python3 python3-gobject gtk4 libadwaita webkitgtk6.0 python3-mss python3-psutil mpv yt-dlp xdotool wmctrl xinput
elif command -v pacman >/dev/null 2>&1; then
    echo "Detected Arch Linux..."
    sudo pacman -S --needed --noconfirm python python-gobject gtk4 libadwaita webkitgtk-6.0 python-mss python-psutil mpv yt-dlp xdotool wmctrl xorg-xinput
else
    echo "Please install: python3, gtk4, libadwaita, webkitgtk-6.0, mpv, yt-dlp, xdotool, wmctrl, mss, psutil"
fi

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR" "$AUTOSTART_DIR"
cp -f *.py *.svg "$APP_DIR/"
[ -f study_whitelist.json ] && cp -f study_whitelist.json "$APP_DIR/"

cat << LAUNCH > "$BIN_DIR/alpha-focus"
#!/usr/bin/env bash
cd "$APP_DIR"
exec python3 "$APP_DIR/main.py" "\$@"
LAUNCH
chmod +x "$BIN_DIR/alpha-focus"

cp -f "$APP_DIR/icon.svg" "$ICON_DIR/alpha-focus.svg"
gtk-update-icon-cache -f "$HOME/.local/share/icons/hicolor/" 2>/dev/null || true

cat << DESK > "$DESKTOP_DIR/io.github.alpha.FocusApp.desktop"
[Desktop Entry]
Version=1.0
Type=Application
Name=Alpha
Comment=Focus Timer, AI Study Room & Doomscroll Blocker
Exec=$BIN_DIR/alpha-focus
Path=$APP_DIR
Icon=alpha-focus
StartupWMClass=io.github.alpha.FocusApp
Terminal=false
Categories=Utility;Education;
DESK

cat << AUTO > "$AUTOSTART_DIR/alpha-scheduler.desktop"
[Desktop Entry]
Type=Application
Name=Alpha Schedule Watcher
Exec=python3 "$APP_DIR/auto_scheduler.py"
Hidden=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
AUTO

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
nohup python3 "$APP_DIR/auto_scheduler.py" >/dev/null 2>&1 &

echo "✅ Alpha installed! Open it from your App Menu or run: alpha-focus"
