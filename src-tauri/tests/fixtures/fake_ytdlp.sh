#!/bin/sh
set -eu

case "${1:-}" in
  --version)
    printf '%s\n' 'yt-dlp fixture 2026.12.05'
    ;;
  --dump-single-json)
    cat "$(dirname "$0")/video-info.json"
    ;;
  *)
    printf 'fake-yt-dlp-args:%s\n' "$*"
    ;;
esac
