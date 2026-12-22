"""Concurrent multi-URL inspection with per-platform request ordering."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from services.yt_dlp_service import run_ytdlp_json, run_ytdlp_with_retries
from utils.settings_protocol import SettingsProvider


@dataclass(frozen=True, slots=True)
class MultiURLResult:
    """Result for one URL in a multi-link inspection request."""

    index: int
    url: str
    platform_key: str
    platform_name: str
    info: dict[str, Any] | None = None
    error: str = ""

    @property
    def success(self) -> bool:
        return self.info is not None and not self.error


def normalize_url_key(url: str) -> str:
    """Normalize harmless URL differences without changing query semantics."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return raw.rstrip("/")
        scheme = parts.scheme.casefold()
        host = (parts.hostname or "").casefold()
        port = parts.port
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            host = f"{host}:{port}"
        if parts.username or parts.password:
            return raw.rstrip("/").casefold()
        path = parts.path.rstrip("/") or "/"
        return urlunsplit((scheme, host, path, parts.query, ""))
    except (TypeError, ValueError):
        return raw.rstrip("/").casefold()


def parse_multi_urls(values: str | Iterable[str]) -> tuple[str, ...]:
    """Drop blank and duplicate URLs while preserving the first-seen order."""
    lines = values.splitlines() if isinstance(values, str) else list(values or ())
    unique: list[str] = []
    seen: set[str] = set()
    for value in lines:
        url = str(value or "").strip()
        key = normalize_url_key(url)
        if key and key not in seen:
            seen.add(key)
            unique.append(url)
    return tuple(unique)


_HOST_ALIASES = {
    "youtube.com": ("youtube", "YouTube"),
    "youtu.be": ("youtube", "YouTube"),
    "youtube-nocookie.com": ("youtube", "YouTube"),
    "vimeo.com": ("vimeo", "Vimeo"),
    "tiktok.com": ("tiktok", "TikTok"),
    "twitter.com": ("twitter", "X / Twitter"),
    "x.com": ("twitter", "X / Twitter"),
    "instagram.com": ("instagram", "Instagram"),
    "facebook.com": ("facebook", "Facebook"),
    "fb.watch": ("facebook", "Facebook"),
    "dailymotion.com": ("dailymotion", "Dailymotion"),
    "twitch.tv": ("twitch", "Twitch"),
    "soundcloud.com": ("soundcloud", "SoundCloud"),
}
_MULTI_LABEL_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "com.au", "net.au", "co.jp", "co.nz", "com.br"
}


def _host_platform(host: str) -> tuple[str, str]:
    host = host.casefold().strip(".")
    for domain, result in _HOST_ALIASES.items():
        if host == domain or host.endswith("." + domain):
            return result
    if host.startswith("www."):
        host = host[4:]
    labels = host.split(".") if host else []
    if len(labels) >= 3 and ".".join(labels[-2:]) in _MULTI_LABEL_SUFFIXES:
        platform_host = ".".join(labels[-3:])
    elif len(labels) >= 2:
        platform_host = ".".join(labels[-2:])
    else:
        platform_host = host
    return platform_host or "unknown", platform_host or "Unknown platform"


def platform_for_url(url: str) -> tuple[str, str]:
    """Return a stable host-based platform bucket before metadata is available."""
    try:
        return _host_platform(urlsplit(str(url)).hostname or "")
    except ValueError:
        return "invalid", "Invalid URL"


def _platform_from_info(info: dict[str, Any], fallback: tuple[str, str]) -> tuple[str, str]:
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").strip()
    if not extractor:
        return fallback
    compact = extractor.casefold().replace("extractor", "").replace("_", " ").strip()
    known = {
        "youtube": ("youtube", "YouTube"),
        "vimeo": ("vimeo", "Vimeo"),
        "tiktok": ("tiktok", "TikTok"),
        "twitter": ("twitter", "X / Twitter"),
        "instagram": ("instagram", "Instagram"),
        "facebook": ("facebook", "Facebook"),
        "dailymotion": ("dailymotion", "Dailymotion"),
        "twitch": ("twitch", "Twitch"),
        "soundcloud": ("soundcloud", "SoundCloud"),
    }
    if compact in known:
        return known[compact]
    for prefix, mapped in known.items():
        if compact.startswith(prefix):
            return mapped
    return compact.replace(" ", "-") or fallback[0], extractor


class MultiURLScanService:
    """Scan URLs sequentially within a platform and concurrently across platforms."""

    def __init__(self, settings: SettingsProvider, *, max_parallel_platforms: int = 3):
        self.settings = settings
        self.max_parallel_platforms = max(1, int(max_parallel_platforms))

    def scan_many(
        self,
        urls: Iterable[str],
        *,
        cancel_check: Callable[[], bool] | None = None,
        on_result: Callable[[MultiURLResult], None] | None = None,
    ) -> tuple[MultiURLResult, ...]:
        cleaned = parse_multi_urls(urls)
        if not cleaned:
            return ()

        groups: dict[str, list[tuple[int, str, tuple[str, str]]]] = {}
        for index, url in enumerate(cleaned):
            platform = platform_for_url(url)
            groups.setdefault(platform[0], []).append((index, url, platform))

        lock = Lock()
        results: list[MultiURLResult] = []

        def emit(result: MultiURLResult) -> None:
            with lock:
                results.append(result)
            if on_result is not None:
                try:
                    on_result(result)
                except Exception:
                    # UI observers must not cancel unrelated platform scans.
                    pass

        def scan_group(items: list[tuple[int, str, tuple[str, str]]]) -> None:
            for index, url, fallback in items:
                if cancel_check is not None and cancel_check():
                    return
                try:
                    info = run_ytdlp_with_retries(
                        lambda url=url: run_ytdlp_json(
                            ["--no-playlist", url],
                            cancel_check=cancel_check,
                            settings=self.settings,
                        ),
                        cancel_check=cancel_check,
                    )
                    if cancel_check is not None and cancel_check():
                        return
                    platform_key, platform_name = _platform_from_info(info, fallback)
                    emit(
                        MultiURLResult(
                            index=index,
                            url=url,
                            platform_key=platform_key,
                            platform_name=platform_name,
                            info=dict(info),
                        )
                    )
                except Exception as error:
                    if cancel_check is not None and cancel_check():
                        return
                    emit(
                        MultiURLResult(
                            index=index,
                            url=url,
                            platform_key=fallback[0],
                            platform_name=fallback[1],
                            error=str(error) or error.__class__.__name__,
                        )
                    )

        worker_count = min(self.max_parallel_platforms, len(groups))
        with ThreadPoolExecutor(
            max_workers=worker_count, thread_name_prefix="ahs-multi-url"
        ) as executor:
            futures = [executor.submit(scan_group, items) for items in groups.values()]
            for future in futures:
                future.result()

        return tuple(sorted(results, key=lambda item: item.index))
