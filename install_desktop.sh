#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="com.ahs.mediadl"
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
BIN_DIR="$HOME/.local/bin"

mkdir -p "$DESKTOP_DIR" "$ICON_DIR" "$BIN_DIR"

cat > "$BIN_DIR/ahs-mediadl" <<EOF
#!/usr/bin/env bash
exec python3 "$PROJECT_DIR/run.py" "\$@"
EOF
chmod +x "$BIN_DIR/ahs-mediadl"

cp "$PROJECT_DIR/data/icons/$APP_ID.svg" "$ICON_DIR/$APP_ID.svg"
sed "s|__EXEC__|$BIN_DIR/ahs-mediadl|g" "$PROJECT_DIR/data/$APP_ID.desktop.in" > "$DESKTOP_DIR/$APP_ID.desktop"
chmod +x "$DESKTOP_DIR/$APP_ID.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" || true
fi

echo "Installed AHS-MediaDL launcher to $DESKTOP_DIR/$APP_ID.desktop"
echo "Executable created at $BIN_DIR/ahs-mediadl"
