#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ ! -f pyproject.toml || ! -d src/ahs_mediadl || ! -d tests ]]; then
    echo "ERROR: Run this script from a complete AHS-MediaDL source tree." >&2
    exit 1
fi

PYTHON="${PYTHON:-python3}"
echo "Running unit tests..."
PYTHONPATH=src "$PYTHON" -m unittest discover -s tests -q
echo "Checking Python syntax..."
"$PYTHON" -m compileall -q src tests
echo "Checking installer scripts..."
bash -n scripts/install-user.sh scripts/uninstall-user.sh scripts/build-release.sh
VERSION="$(PYTHONPATH=src "$PYTHON" -c 'import ahs_mediadl; print(ahs_mediadl.__version__)')"
DIST="$ROOT/dist"
mkdir -p "$DIST"
find "$DIST" -maxdepth 1 -type f \( -name 'ahs_mediadl-*.whl' -o -name 'ahs-mediadl-*-source.tar.gz' \) -delete

if ! "$PYTHON" -c 'import setuptools' >/dev/null 2>&1; then
    echo "ERROR: setuptools is required to build the wheel without network access." >&2
    echo "Install the Fedora build package first: sudo dnf install python3-setuptools" >&2
    exit 1
fi

echo "Building wheel..."
"$PYTHON" -m pip wheel --no-deps --no-build-isolation --wheel-dir "$DIST" "$ROOT"
WHEEL="$(find "$DIST" -maxdepth 1 -type f -name 'ahs_mediadl-*.whl' -print -quit)"
if [[ -z "$WHEEL" ]]; then
    echo "ERROR: Wheel build did not produce an artifact." >&2
    exit 1
fi

echo "Checking wheel import..."
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
"$PYTHON" -m pip install --no-deps --target "$TMP/site" "$WHEEL" >/dev/null
PYTHONPATH="$TMP/site" "$PYTHON" -c 'import ahs_mediadl; assert ahs_mediadl.__version__; print("Wheel import: OK")'

echo "Building source archive..."
SOURCE_ARCHIVE="$DIST/ahs-mediadl-$VERSION-source.tar.gz"
tar -czf "$SOURCE_ARCHIVE" \
    --exclude='./.git' --exclude='./.venv' --exclude='./venv' \
    --exclude='*.orig' --exclude='*.rej' \
    --exclude='./main.py.phase0-backup' \
    --exclude='./__pycache__' --exclude='*/__pycache__' \
    --exclude='*.pyc' --exclude='./.pytest_cache' \
    --exclude='./build' --exclude='./dist' --exclude='*.egg-info' \
    -C "$ROOT" .

tar -tzf "$SOURCE_ARCHIVE" > "$TMP/source-files.txt"
grep -q '/data/com.ahs.MediaDL.desktop$' "$TMP/source-files.txt"
grep -q '/scripts/install-user.sh$' "$TMP/source-files.txt"

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate data/com.ahs.MediaDL.desktop
echo "Desktop entry validation: OK"
fi

if command -v sha256sum >/dev/null 2>&1; then
    (cd "$DIST" && sha256sum ahs_mediadl-*.whl ahs-mediadl-*-source.tar.gz > SHA256SUMS)
fi

echo "Release artifacts created in: $DIST"
find "$DIST" -maxdepth 1 -type f -printf '%f\n' | sort
