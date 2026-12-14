"""Smart quiet clipboard URL detector."""

from __future__ import annotations

import re
from typing import Callable, Optional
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

MEDIA_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".opus", ".ogg", ".wav", ".m3u8", ".mpd")
URL_RE = re.compile(r"^https?://[^\s<>\"']+$", re.IGNORECASE)


def extract_media_url(text: Optional[str]) -> Optional[str]:
    """Return normalized URL if text looks like a single media link, else None."""
    if not text:
        return None
    candidate = text.strip()
    if not candidate or "\n" in candidate or len(candidate) > 2048:
        return None
    if not URL_RE.match(candidate):
        return None

    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0"):
        return None

    if any(host == h or host.endswith(f".{h}") for h in KNOWN_MEDIA_HOSTS):
        return candidate

    path_lower = parsed.path.lower()
    if any(path_lower.endswith(ext) for ext in MEDIA_EXTENSIONS):
        return candidate

    # Allow generic links with a specific path/query (e.g. direct video pages on other sites)
    if (parsed.path and parsed.path != "/") or parsed.query:
        return candidate
    return None


class ClipboardWatcher:
    """Tracks seen/dismissed URLs to avoid repeated prompts."""

    def __init__(self, on_detected: Callable[[str], None]) -> None:
        self._on_detected = on_detected
        self._last_seen: str = ""
        self._ignored: set[str] = set()
        self.enabled: bool = True

    def mark_ignored(self, url: str) -> None:
        if url:
            self._ignored.add(url.strip())

    def mark_consumed(self, url: str) -> None:
        if url:
            clean = url.strip()
            self._last_seen = clean
            self._ignored.add(clean)

    def feed_text(self, text: Optional[str]) -> Optional[str]:
        if not self.enabled:
            return None
        url = extract_media_url(text)
        if not url:
            return None
        if url == self._last_seen or url in self._ignored:
            return None
        self._last_seen = url
        self._on_detected(url)
        return url
