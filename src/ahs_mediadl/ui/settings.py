"""Validated defaults and helpers for user-facing application settings."""

from __future__ import annotations

import os
from typing import Any, Mapping

from ..constants import DEFAULT_DIR
from ..services.playlist_service import DEFAULT_PLAYLIST_SETTINGS, normalize_playlist_settings
from .download_options import VIDEO_CONTAINERS, SUBTITLE_FORMATS

RETRY_ATTEMPTS = (1, 2, 3, 5, 10)
QUICK_VIDEO_HEIGHTS = (144, 240, 360, 480, 720, 1080, 1440, 2160, 4320)
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")

DEFAULT_SETTINGS: dict[str, Any] = {
    "download_dir": DEFAULT_DIR,
    "language": "ar",
    "ask_download_dir": False,
    "prefer_mp4": True,
    "embed_thumbnail": True,
    "embed_metadata": True,
    "audio_format": "mp3",
    "video_container": "auto",
    "subtitle_format": "srt",
    "embed_subtitles": False,
    "in_app_notifications": True,
    "system_notifications": False,
    "max_concurrent_downloads": 3,
    "retry_attempts": 3,
    "quick_video_max_height": None,
    "quick_audio_format": "mp3",
    "yt_dlp_preference": "auto",
    "ffmpeg_preference": "auto",
    **DEFAULT_PLAYLIST_SETTINGS,
}


def normalize_settings(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Merge defaults with persisted values, validating each known field.

    Unknown keys are preserved for forward compatibility with settings owned
    by later phases.
    """
    source = dict(raw) if isinstance(raw, Mapping) else {}
    result = dict(source)

    for key, default in DEFAULT_SETTINGS.items():
        result.setdefault(key, default)

    language = str(result.get("language", "ar") or "ar").strip().lower()
    result["language"] = language if language in {"ar", "en"} else "ar"

    download_dir = result.get("download_dir")
    if not isinstance(download_dir, str) or not download_dir.strip():
        download_dir = DEFAULT_DIR
    result["download_dir"] = os.path.abspath(os.path.expanduser(download_dir.strip()))

    for key in (
        "ask_download_dir", "prefer_mp4", "embed_thumbnail", "embed_metadata",
        "in_app_notifications", "system_notifications", "embed_subtitles",
    ):
        if not isinstance(result.get(key), bool):
            result[key] = DEFAULT_SETTINGS[key]

    result["max_concurrent_downloads"] = _choice(
        result.get("max_concurrent_downloads"), range(1, 11), 3
    )
    result["retry_attempts"] = _choice(result.get("retry_attempts"), RETRY_ATTEMPTS, 3)
    result["quick_video_max_height"] = _optional_choice(
        result.get("quick_video_max_height"), QUICK_VIDEO_HEIGHTS
    )
    result["audio_format"] = _string_choice(
        result.get("audio_format"), AUDIO_FORMATS, "mp3"
    )
    result["quick_audio_format"] = _string_choice(
        result.get("quick_audio_format"), AUDIO_FORMATS, "mp3"
    )
    result["video_container"] = _string_choice(
        result.get("video_container"), VIDEO_CONTAINERS, "auto"
    )
    result["subtitle_format"] = _string_choice(
        result.get("subtitle_format"), SUBTITLE_FORMATS, "srt"
    )
    result["yt_dlp_preference"] = _string_choice(
        result.get("yt_dlp_preference"), ("auto", "system", "managed"), "auto"
    )
    result["ffmpeg_preference"] = _string_choice(
        result.get("ffmpeg_preference"), ("auto", "system", "managed"), "auto"
    )
    return normalize_playlist_settings(result)


def reset_known_settings(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Reset all settings known to this phase while retaining future keys."""
    result = dict(raw) if isinstance(raw, Mapping) else {}
    for key, value in DEFAULT_SETTINGS.items():
        result[key] = value
    return normalize_settings(result)


def _choice(value: Any, choices: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed in choices else default


def _optional_choice(value: Any, choices: Any) -> int | None:
    if value in (None, "", "best"):
        return None
    return _choice(value, choices, None)  # type: ignore[arg-type]


def _string_choice(value: Any, choices: tuple[str, ...], default: str) -> str:
    parsed = str(value or "").lower()
    return parsed if parsed in choices else default
