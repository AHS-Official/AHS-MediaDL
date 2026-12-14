"""Playlist URL classification, entry normalization, and settings policy."""

from __future__ import annotations
from ..ui.i18n import _

from typing import Any, Mapping
from urllib.parse import parse_qs, urlparse
import re


MIX_LIMIT_PRESETS = (25, 50, 100, 200, 400)
MIX_LIMIT_MIN = 1
MIX_LIMIT_MAX = 500
SMART_SUBTITLE_LANGUAGES = (
    ("ar", _('العربية')),
    ("en", _('الإنجليزية')),
    ("fr", _('الفرنسية')),
    ("de", _('الألمانية')),
    ("es", _('الإسبانية')),
    ("it", _('الإيطالية')),
    ("tr", _('التركية')),
    ("ru", _('الروسية')),
    ("zh", _('الصينية')),
    ("ko", _('الكورية')),
)

DEFAULT_PLAYLIST_SETTINGS: dict[str, Any] = {
    "playlist_smart_subtitles": False,
    "playlist_primary_language": "ar",
    "playlist_secondary_language": "en",
    "playlist_allow_any_language": False,
    "playlist_subtitle_embed": False,
    "playlist_subtitle_format": "srt",
    "playlist_mix_limit": 25,
    "playlist_mix_custom_limit": 25,
}


def normalize_playlist_settings(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Validate the Playlist-owned settings while preserving unrelated keys."""
    source = dict(raw) if isinstance(raw, Mapping) else {}
    result = dict(source)
    for key, default in DEFAULT_PLAYLIST_SETTINGS.items():
        result.setdefault(key, default)

    for key in (
        "playlist_smart_subtitles",
        "playlist_allow_any_language",
        "playlist_subtitle_embed",
    ):
        if not isinstance(result.get(key), bool):
            result[key] = DEFAULT_PLAYLIST_SETTINGS[key]

    allowed_languages = {code for code, _label in SMART_SUBTITLE_LANGUAGES}
    for key in ("playlist_primary_language", "playlist_secondary_language"):
        value = str(result.get(key) or "").lower()
        result[key] = value if value in allowed_languages else DEFAULT_PLAYLIST_SETTINGS[key]

    # The two language slots must remain distinct.
    if result["playlist_primary_language"] == result["playlist_secondary_language"]:
        result["playlist_secondary_language"] = next(
            code for code, _label in SMART_SUBTITLE_LANGUAGES
            if code != result["playlist_primary_language"]
        )

    subtitle_format = str(result.get("playlist_subtitle_format") or "srt").lower()
    result["playlist_subtitle_format"] = subtitle_format if subtitle_format in {"srt", "vtt", "ass", "lrc"} else "srt"

    mix_limit = result.get("playlist_mix_limit", 25)
    if isinstance(mix_limit, str) and mix_limit.lower() == "custom":
        result["playlist_mix_limit"] = "custom"
    else:
        result["playlist_mix_limit"] = _bounded_int(mix_limit, MIX_LIMIT_PRESETS, 25)
    result["playlist_mix_custom_limit"] = _bounded_int(
        result.get("playlist_mix_custom_limit"), range(MIX_LIMIT_MIN, MIX_LIMIT_MAX + 1), 25
    )
    return result


def _bounded_int(value: Any, allowed: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed in allowed else default


def playlist_limit(settings: Mapping[str, Any]) -> int:
    """Return the selected Mix limit; normal playlists never use this limit."""
    normalized = normalize_playlist_settings(settings)
    preset = normalized["playlist_mix_limit"]
    return normalized["playlist_mix_custom_limit"] if preset == "custom" else preset


def _query_values(url: str) -> dict[str, list[str]]:
    try:
        return parse_qs(urlparse(str(url or "")).query)
    except (TypeError, ValueError):
        return {}


def is_video_in_playlist_url(url: str) -> bool:
    """True for YouTube-style watch URLs that carry both video and list IDs."""
    query = _query_values(url)
    parsed = urlparse(str(url or ""))
    host = (parsed.hostname or "").lower()
    is_youtube_host = (
        host == "youtube.com" or host.endswith(".youtube.com")
        or host == "youtube-nocookie.com" or host.endswith(".youtube-nocookie.com")
        or host == "youtu.be"
    )
    if not is_youtube_host:
        return False
    has_video = (
        bool(query.get("v"))
        or bool(re.search(r"/(?:shorts|live|embed)/[^/]+", parsed.path))
        or (host == "youtu.be" and bool(parsed.path.strip("/")))
    )
    return has_video and bool(query.get("list"))


def is_explicit_playlist_url(url: str) -> bool:
    """Detect playlist-only URLs without forcing a pre-scan for quick videos."""
    parsed = urlparse(str(url or ""))
    query = parse_qs(parsed.query)
    if is_video_in_playlist_url(url):
        return False
    if query.get("list"):
        return True
    path = parsed.path.lower()
    return any(part in path for part in ("/playlist", "/sets/", "/album/", "/mix/"))


def is_dynamic_mix(info: Mapping[str, Any] | None = None, url: str = "") -> bool:
    """Recognize YouTube's dynamic Mix playlists; ordinary playlists stay unlimited."""
    payload = dict(info) if isinstance(info, Mapping) else {}
    playlist_id = str(payload.get("id") or payload.get("playlist_id") or "").upper()
    if not playlist_id:
        values = _query_values(url)
        playlist_id = str((values.get("list") or [""])[0]).upper()
    extractor = str(payload.get("extractor_key") or payload.get("extractor") or "").lower()
    is_youtube = "youtube" in extractor or "youtube.com" in str(url).lower()
    return is_youtube and (playlist_id.startswith("RD") or playlist_id.startswith("MIX"))


def normalize_playlist_entry(
    entry: Mapping[str, Any] | None,
    index: int,
    *,
    parent_extractor: str = "",
) -> dict[str, Any] | None:
    """Convert a flat yt-dlp entry to the stable task/UI shape; skip unavailable items."""
    if not isinstance(entry, Mapping):
        return None
    raw = dict(entry)
    availability = str(raw.get("availability") or "public").lower()
    if availability in {"private", "premium_only", "subscriber_only", "needs_auth", "unavailable"}:
        return None

    title = str(raw.get("title") or "").strip()
    if title.casefold() in {"private video", "deleted video", "[private video]", "[deleted video]"}:
        return None

    video_id = str(raw.get("id") or "").strip()
    url = str(raw.get("webpage_url") or raw.get("original_url") or raw.get("url") or "").strip()
    extractor = str(raw.get("ie_key") or raw.get("extractor_key") or parent_extractor).lower()
    if url and not url.startswith(("http://", "https://")):
        if "youtube" in extractor and video_id:
            url = f"https://www.youtube.com/watch?v={video_id}"
        else:
            url = ""
    if not url and video_id and "youtube" in extractor:
        url = f"https://www.youtube.com/watch?v={video_id}"
    if not url:
        return None

    if not title:
        title = video_id or _('فيديو بدون عنوان')
    try:
        duration = max(0, int(raw.get("duration") or 0))
    except (TypeError, ValueError):
        duration = 0
    try:
        view_count = max(0, int(raw.get("view_count") or 0))
    except (TypeError, ValueError):
        view_count = 0

    thumbnail = str(raw.get("thumbnail") or "")
    if not thumbnail:
        thumbnails = [item for item in (raw.get("thumbnails") or []) if isinstance(item, Mapping) and item.get("url")]
        if thumbnails:
            def thumbnail_width(item: Mapping[str, Any]) -> int:
                try:
                    return max(0, int(item.get("width") or 0))
                except (TypeError, ValueError):
                    return 0
            thumbnail = str(max(thumbnails, key=thumbnail_width).get("url") or "")

    try:
        playlist_index = max(1, int(raw.get("playlist_index") or index))
    except (TypeError, ValueError):
        playlist_index = max(1, int(index or 1))

    return {
        "id": video_id or url,
        "url": url,
        "title": title,
        "thumbnail_url": thumbnail,
        "duration": duration,
        "uploader": str(raw.get("channel") or raw.get("uploader") or raw.get("playlist_uploader") or ""),
        "upload_date": str(raw.get("upload_date") or ""),
        "view_count": view_count,
        "playlist_index": playlist_index,
    }
