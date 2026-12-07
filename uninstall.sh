#!/usr/bin/env bash
pkill -9 -f "main.py" 2>/dev/null || true
pkill -9 -f "auto_scheduler.py" 2>/dev/null || true
pkill -9 -f "mpv --no-video" 2>/dev/null || true
rm -rf "$HOME/.local/share/alpha-focus" "$HOME/.local/share/alpha-study-web"
rm -f "$HOME/.local/bin/alpha-focus" "$HOME/.local/share/applications/io.github.alpha.FocusApp.desktop" "$HOME/.config/autostart/alpha-scheduler.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/alpha-focus.svg"
sudo rm -f /usr/share/applications/io.github.alpha.FocusApp.desktop /usr/share/applications/alpha-focus.desktop /usr/share/icons/hicolor/scalable/apps/alpha-focus.svg 2>/dev/null || true
sudo sed -i '/# ALPHA_FOCUS_BLOCK/d' /etc/hosts 2>/dev/null || true
echo "✅ Alpha completely removed."
