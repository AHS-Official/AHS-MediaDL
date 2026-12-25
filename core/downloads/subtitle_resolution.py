"""Qt-free helpers for resolving download subtitle tracks from yt-dlp metadata."""

from utils.subtitles import build_subtitle_catalog, resolve_preferred_subtitle_tracks


def extract_subtitle_track_languages(tracks: list | None) -> list[str]:
    """Return unique, trimmed language codes from selected subtitle track dicts."""
    if not tracks:
        return []
    return list(
        dict.fromkeys(
            str(track.get("language", "")).strip()
            for track in tracks
            if isinstance(track, dict) and track.get("language")
        )
    )


def select_subtitle_catalog_from_info(info: dict | None) -> dict[str, dict[str, str]]:
    """Build a subtitle catalog from single-item or playlist yt-dlp JSON metadata."""
    if not isinstance(info, dict):
        return {}
    if info.get("_type") == "playlist":
        entries = info.get("entries")
        if entries:
            info = entries[0]
    return build_subtitle_catalog(info)


def resolve_playlist_subtitle_tracks(
    subtitles_dict: dict[str, dict[str, str]],
    *,
    policy: dict,
    default_primary: str = "ar",
    default_secondary: str = "en",
    default_fallback: bool = False,
) -> list[dict[str, str]]:
    """Resolve playlist subtitle tracks using policy overrides and existing defaults."""
    return resolve_preferred_subtitle_tracks(
        subtitles_dict,
        primary_lang=policy.get("primary_language", default_primary),
        secondary_lang=policy.get("secondary_language", default_secondary),
        download_both=policy.get("download_both", False),
        fallback_enabled=policy.get("allow_any_language", default_fallback),
    )
