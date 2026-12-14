#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_HOME="$DATA_HOME/ahs-mediadl"
VENV="$APP_HOME/venv"
BIN_HOME="$HOME/.local/bin"
APP_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"

if [[ ! -f "$ROOT/pyproject.toml" || ! -f "$ROOT/src/ahs_mediadl/application.py" ]]; then
    echo "ERROR: Run this installer from a valid AHS-MediaDL source tree." >&2
    exit 1
fi

if ! "$PYTHON" -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Gtk, Adw' >/dev/null 2>&1; then
    echo "ERROR: GTK4, libadwaita, or PyGObject is missing from the selected system Python." >&2
    echo "Install Fedora runtime packages first: sudo dnf install python3-gobject gtk4 libadwaita" >&2
    exit 1
fi

mkdir -p "$APP_HOME" "$BIN_HOME" "$APP_DIR" "$ICON_DIR"
if [[ ! -x "$VENV/bin/python" ]]; then
    "$PYTHON" -m venv --system-site-packages "$VENV"
fi
if ! "$VENV/bin/python" -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' >/dev/null 2>&1; then
    echo "ERROR: The app environment cannot access the system GTK bindings." >&2
    echo "No application files were removed. Inspect: $VENV" >&2
    exit 1
fi

"$VENV/bin/python" -m pip install --no-deps --upgrade --force-reinstall "$ROOT"
cp "$ROOT/data/icons/hicolor/scalable/apps/com.ahs.MediaDL.svg" "$ICON_DIR/com.ahs.MediaDL.svg"

"$PYTHON" - "$ROOT/data/com.ahs.MediaDL.desktop" "$APP_DIR/com.ahs.MediaDL.desktop" "$VENV/bin/ahs-mediadl" <<'PY'
from pathlib import Path
import sys

source, destination, executable = map(Path, sys.argv[1:])
content = source.read_text(encoding="utf-8")
exec_value = str(executable).replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
content = "\n".join(
    f'Exec="{exec_value}"' if line.startswith("Exec=") else line
    for line in content.splitlines()
) + "\n"
destination.write_text(content, encoding="utf-8")
PY

cat > "$BIN_HOME/ahs-mediadl" <<'EOF_WRAPPER'
#!/usr/bin/env sh
APP_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/ahs-mediadl"
exec "$APP_HOME/venv/bin/ahs-mediadl" "$@"
EOF_WRAPPER
chmod 755 "$BIN_HOME/ahs-mediadl"
chmod 644 "$APP_DIR/com.ahs.MediaDL.desktop" "$ICON_DIR/com.ahs.MediaDL.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi

VERSION="$("$VENV/bin/python" -c 'import ahs_mediadl; print(ahs_mediadl.__version__)')"
echo "AHS-MediaDL $VERSION installed for the current user."
echo "Launcher: $APP_DIR/com.ahs.MediaDL.desktop"
echo "Command: $BIN_HOME/ahs-mediadl"
echo "Media tools are not installed by this script; manage them from Settings > Tools after explicit consent."
