#!/usr/bin/env bash
set -euo pipefail

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_HOME="$DATA_HOME/ahs-mediadl"
rm -f "$DATA_HOME/applications/com.ahs.MediaDL.desktop"
rm -f "$DATA_HOME/icons/hicolor/scalable/apps/com.ahs.MediaDL.svg"
rm -f "$HOME/.local/bin/ahs-mediadl"
rm -rf "$APP_HOME/venv"
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi

echo "AHS-MediaDL launcher and Python environment removed."
echo "User settings, history, downloads, and app-managed media tools were preserved."
echo "Remove those data directories manually only if you explicitly want to delete your data."
