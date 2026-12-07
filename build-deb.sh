#!/usr/bin/env bash
set -e

PKG="alpha-focus_1.0.0_all"
rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN"
mkdir -p "$PKG/opt/alpha-focus"
mkdir -p "$PKG/usr/bin"
mkdir -p "$PKG/usr/share/applications"
mkdir -p "$PKG/usr/share/icons/hicolor/scalable/apps"
mkdir -p "$PKG/etc/xdg/autostart"

# Copy application source files
cp -f *.py *.svg "$PKG/opt/alpha-focus/"
[ -f study_whitelist.json ] && cp -f study_whitelist.json "$PKG/opt/alpha-focus/"

# Create system launcher binary
cat << 'BIN' > "$PKG/usr/bin/alpha-focus"
#!/usr/bin/env bash
cd /opt/alpha-focus
exec python3 /opt/alpha-focus/main.py "$@"
BIN
chmod 755 "$PKG/usr/bin/alpha-focus"

# Copy App Menu icon & .desktop file
cp -f icon.svg "$PKG/usr/share/icons/hicolor/scalable/apps/alpha-focus.svg"

cat << 'DESK' > "$PKG/usr/share/applications/io.github.alpha.FocusApp.desktop"
[Desktop Entry]
Version=1.0
Type=Application
Name=Alpha
Comment=Focus Timer, AI Study Room & Doomscroll Blocker
Exec=/usr/bin/alpha-focus
Path=/opt/alpha-focus
Icon=alpha-focus
StartupWMClass=io.github.alpha.FocusApp
Terminal=false
Categories=Utility;Education;
DESK

# Auto-start timetable watcher on login
cat << 'AUTO' > "$PKG/etc/xdg/autostart/alpha-scheduler.desktop"
[Desktop Entry]
Type=Application
Name=Alpha Schedule Watcher
Exec=python3 /opt/alpha-focus/auto_scheduler.py
Hidden=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
AUTO

# Debian control metadata with automatic dependency resolution
cat << 'CTRL' > "$PKG/DEBIAN/control"
Package: alpha-focus
Version: 1.0.0
Section: education
Priority: optional
Architecture: all
Maintainer: Taqiullah Mazhari <Taqi2311@https://github.com>
Depends: python3, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-webkit-6.0, python3-mss, python3-psutil, mpv, yt-dlp, xdotool, wmctrl, xinput
Description: Alpha Focus Timer, AI Study Room & Doomscroll Blocker
 A lightweight GTK 4 + Libadwaita productivity and study suite for Linux
 featuring a distraction-free WebKit study browser, AI doubt assistant,
 automated AM/PM timetable, and system-wide website blocker.
CTRL

# Post-install script to refresh desktop & icon caches
cat << 'POST' > "$PKG/DEBIAN/postinst"
#!/usr/bin/env bash
chmod -R a+rw /opt/alpha-focus 2>/dev/null || true
gtk-update-icon-cache -f /usr/share/icons/hicolor/ 2>/dev/null || true
update-desktop-database /usr/share/applications 2>/dev/null || true
POST
chmod 755 "$PKG/DEBIAN/postinst"

dpkg-deb --build "$PKG"
rm -rf "$PKG"
echo "✅ Built ${PKG}.deb successfully!"
