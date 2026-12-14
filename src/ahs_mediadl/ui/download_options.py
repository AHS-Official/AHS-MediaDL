"""Validated per-download Advanced options shared by standard download flows."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

VIDEO_CONTAINERS = ("auto", "mp4", "mkv")
SUBTITLE_FORMATS = ("srt", "vtt", "ass", "lrc")

DEFAULT_DOWNLOAD_OPTIONS: dict[str, Any] = {
    "embed_thumbnail": True,
    "embed_metadata": True,
    "embed_subtitles": False,
    "video_container": "auto",
    "subtitle_format": "srt",
    "audio_format": "mp3",
}


def normalize_download_options(
    values: Mapping[str, Any] | None = None,
    *,
    defaults: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return safe task-level values without mutating input mappings."""
    base = dict(DEFAULT_DOWNLOAD_OPTIONS)
    if isinstance(defaults, Mapping):
        base.update(defaults)
    if isinstance(values, Mapping):
        base.update(values)

    result: dict[str, Any] = {}
    for key in ("embed_thumbnail", "embed_metadata", "embed_subtitles"):
        value = base.get(key)
        result[key] = value if isinstance(value, bool) else DEFAULT_DOWNLOAD_OPTIONS[key]

    video_container = str(base.get("video_container") or "auto").lower()
    result["video_container"] = (
        video_container if video_container in VIDEO_CONTAINERS else "auto"
    )
    subtitle_format = str(base.get("subtitle_format") or "srt").lower()
    result["subtitle_format"] = (
        subtitle_format if subtitle_format in SUBTITLE_FORMATS else "srt"
    )
    audio_format = str(base.get("audio_format") or "mp3").lower()
    result["audio_format"] = (
        audio_format if audio_format in {"mp3", "m4a", "opus", "flac", "wav"}
        else "mp3"
    )
    return result


def download_options_from_settings(settings: Mapping[str, Any] | None) -> dict[str, Any]:
    """Build validated Advanced defaults from persisted application settings."""
    return normalize_download_options(settings)
