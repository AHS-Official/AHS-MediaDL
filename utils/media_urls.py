"""Shared URL normalization and detection helpers for media links."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import (
    quote,
    unquote,
    unquote_plus,
    urlencode,
    urlparse,
    urlsplit,
    urlunsplit,
)

KNOWN_MEDIA_HOSTS = (
    "youtube.com",
    "youtu.be",
    "music.youtube.com",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "clips.twitch.tv",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "twitter.com",
    "x.com",
    "reddit.com",
    "v.redd.it",
    "soundcloud.com",
    "bandcamp.com",
    "bilibili.com",
    "rumble.com",
    "odysee.com",
    "kick.com",
    "ted.com",
    "streamable.com",
    "pinterest.com",
    "threads.net",
)

MEDIA_EXTENSIONS = (
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv",
    ".mp3", ".m4a", ".m4b", ".aac", ".opus", ".ogg", ".flac", ".wav",
    ".m3u8", ".mpd",
)
_URL_RE = re.compile(r"^https?://[^\s<>\"']+$", re.IGNORECASE)
_HOST_PORT_PREFIX_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")


def normalize_media_url(value: str | None) -> str | None:
    """Normalize a pasted URL and reject unsupported or malformed URL forms."""
    candidate = str(value or "").strip()
    if not candidate:
        return None

    if candidate.startswith("<") and candidate.endswith(">"):
        candidate = candidate[1:-1].strip()
    if candidate.casefold().startswith("dl:"):
        candidate = candidate[3:].strip()

    if not candidate or any(character.isspace() for character in candidate):
        return None
    if any(character in candidate for character in '<>\\"\''):
        return None

    if candidate.startswith("//"):
        candidate = f"https:{candidate}"
    elif "://" in candidate:
        scheme = candidate.split("://", 1)[0].casefold()
        if scheme not in {"http", "https"}:
            return None
    else:
        # A colon may introduce a port on a bare hostname, but not an arbitrary
        # protocol such as ftp:, javascript:, or mailto:.
        prefix = _HOST_PORT_PREFIX_RE.match(candidate)
        if prefix:
            host_prefix = prefix.group(1)
            if "." not in host_prefix and host_prefix.casefold() != "localhost":
                return None
        candidate = f"https://{candidate.lstrip('/')}"

    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError:
        return None

    if parts.scheme.casefold() not in {"http", "https"}:
        return None
    if not parts.netloc or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if parts.netloc.endswith(":") or (port is not None and port < 1):
        return None

    return candidate


def normalize_media_url_key(value: str) -> str:
    """Return a comparison key without changing query-string semantics."""
    normalized = normalize_media_url(value)
    if not normalized:
        return ""

    try:
        parts = urlsplit(normalized)
        host = (parts.hostname or "").encode("idna").decode("ascii").casefold()
        port = parts.port
    except (UnicodeError, ValueError):
        return ""

    if ":" in host:
        host = f"[{host}]"
    if port and not (
        (parts.scheme.casefold() == "http" and port == 80)
        or (parts.scheme.casefold() == "https" and port == 443)
    ):
        host = f"{host}:{port}"

    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.casefold(), host, path, parts.query, ""))


def parse_media_urls(values: str | Iterable[str]) -> tuple[str, ...]:
    """Normalize valid URLs and drop blanks/duplicates in first-seen order."""
    lines = values.splitlines() if isinstance(values, str) else list(values or ())
    unique: list[str] = []
    seen: set[str] = set()
    for value in lines:
        url = normalize_media_url(value)
        if not url:
            continue
        key = normalize_media_url_key(url)
        if key and key not in seen:
            seen.add(key)
            unique.append(url)
    return tuple(unique)


def extract_media_url(text: str | None) -> str | None:
    """Return a single plausible media URL, rejecting multiline and local URLs."""
    if not text:
        return None
    candidate = text.strip()
    if not candidate or "\n" in candidate or "\r" in candidate or len(candidate) > 2048:
        return None
    if not _URL_RE.fullmatch(candidate):
        return None

    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return None

    if any(host == domain or host.endswith(f".{domain}") for domain in KNOWN_MEDIA_HOSTS):
        return candidate

    path = parsed.path.lower()
    if any(path.endswith(extension) for extension in MEDIA_EXTENSIONS):
        return candidate

    # Allow direct pages from less common services when they have a meaningful path/query.
    if (parsed.path and parsed.path != "/") or parsed.query:
        return candidate
    return None


_YOUTUBE_DOMAINS = ("youtube.com", "youtube-nocookie.com")
_YOUTUBE_SHORT_DOMAINS = ("youtu.be",)
_YOUTUBE_VIDEO_PATHS = {"shorts", "embed", "live", "v"}
_YOUTUBE_AUTO_PLAYLIST_PREFIXES = ("RD", "UL", "LL", "LM", "WL")


def _host_matches_domain(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def get_youtube_video_playlist_ids(url: str) -> tuple[str | None, str | None]:
    """Extract video and playlist IDs from supported YouTube URL forms."""
    try:
        parts = urlsplit(str(url or ""))
        host = (parts.hostname or "").casefold().rstrip(".")
    except ValueError:
        return None, None

    if parts.scheme.casefold() not in {"http", "https"}:
        return None, None

    is_short_domain = _host_matches_domain(host, _YOUTUBE_SHORT_DOMAINS)
    is_youtube_domain = _host_matches_domain(host, _YOUTUBE_DOMAINS)
    if not (is_short_domain or is_youtube_domain):
        return None, None

    query_values: dict[str, str] = {}
    for item in parts.query.split("&"):
        if not item:
            continue
        key, _, value = item.partition("=")
        normalized_key = unquote_plus(key).casefold()
        decoded_value = unquote_plus(value)
        if normalized_key in {"v", "list"} and decoded_value:
            query_values.setdefault(normalized_key, decoded_value)

    path_segments = [unquote(segment) for segment in parts.path.split("/") if segment]
    video_id = None
    if is_short_domain:
        video_id = path_segments[0] if path_segments else None
    elif path_segments:
        route = path_segments[0].casefold()
        if route == "watch":
            video_id = query_values.get("v")
        elif route in _YOUTUBE_VIDEO_PATHS and len(path_segments) > 1:
            video_id = path_segments[1]

    playlist_id = query_values.get("list")
    return video_id or None, playlist_id or None


def is_youtube_auto_playlist_url(url: str) -> bool:
    """Return whether a YouTube URL contains a supported auto-playlist ID."""
    _, playlist_id = get_youtube_video_playlist_ids(url)
    return bool(
        playlist_id
        and playlist_id.upper().startswith(_YOUTUBE_AUTO_PLAYLIST_PREFIXES)
    )


def youtube_video_url(url: str) -> str:
    """Remove playlist parameters while preserving the selected video URL."""
    video_id, _ = get_youtube_video_playlist_ids(url)
    if not video_id:
        return url

    parts = urlsplit(url)
    query_parts = []
    for item in parts.query.split("&"):
        if not item:
            continue
        key = item.partition("=")[0]
        if unquote_plus(key).casefold() != "list":
            query_parts.append(item)
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, "&".join(query_parts), parts.fragment)
    )


def youtube_playlist_url(url: str) -> str:
    """Build a canonical playlist URL from a YouTube URL containing a list ID."""
    _, playlist_id = get_youtube_video_playlist_ids(url)
    if not playlist_id:
        return url
    return f"https://www.youtube.com/playlist?{urlencode({'list': playlist_id})}"



def resolve_media_entry_url(entry: dict[str, object]) -> str | None:
    """Resolve a playlist entry to a usable webpage URL without guessing its host."""
    for field in ("webpage_url", "original_url", "url"):
        value = str(entry.get(field) or "").strip()
        if not value:
            continue
        if not value.casefold().startswith(("http://", "https://", "//")):
            continue
        normalized = normalize_media_url(value)
        if normalized:
            return normalized

    extractor_names = (
        entry.get("ie_key"),
        entry.get("extractor_key"),
        entry.get("extractor"),
    )
    is_youtube = any(
        str(name or "").casefold().replace("_", "").startswith("youtube")
        for name in extractor_names
    )
    video_id = str(entry.get("id") or "").strip()
    if is_youtube and video_id:
        return f"https://www.youtube.com/watch?v={quote(video_id, safe='')}"

    return None
