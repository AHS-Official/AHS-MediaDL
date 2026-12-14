#!/bin/sh
set -eu

if [ "${1:-}" = "-version" ]; then
  printf '%s\n' 'ffmpeg version fixture-1.0'
else
  printf 'fake-ffmpeg-args:%s\n' "$*"
fi
