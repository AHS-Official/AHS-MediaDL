"""Shared detection of media links copied to the system clipboard."""

from __future__ import annotations

import re
from urllib.parse import urlparse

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
