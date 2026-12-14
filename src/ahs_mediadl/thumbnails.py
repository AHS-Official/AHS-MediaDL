"""Thread-safe local thumbnail downloader and disk cache."""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import urllib.request
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlparse

from .config import get_data_dir

_MAX_THUMBNAIL_BYTES = 10 * 1024 * 1024  # 10 MB safety cap
_SUPPORTED_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".avif")

_LOCKS_GUARD = threading.Lock()
_URL_LOCKS: Dict[str, threading.Lock] = {}


def _lock_for(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _URL_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _URL_LOCKS[key] = lock
        return lock


def get_thumbnails_dir(base_dir: Optional[Path] = None) -> Path:
    """Return and ensure the persistent thumbnail cache directory."""
    root = base_dir if base_dir is not None else (get_data_dir() / "thumbnails")
    root.mkdir(parents=True, exist_ok=True)
    return root


def cache_key_for_url(url: str) -> str:
    """Return a stable SHA-256 hex key for a thumbnail URL."""
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()[:32]


def find_cached_thumbnail(thumbnail_url: str, base_dir: Optional[Path] = None) -> str:
    """Return an existing cached thumbnail file path for URL, or empty string."""
    clean = thumbnail_url.strip()
    if not clean:
        return ""
    thumb_dir = get_thumbnails_dir(base_dir)
    key = cache_key_for_url(clean)
    for ext in _SUPPORTED_EXTS:
        candidate = thumb_dir / f"{key}{ext}"
        if candidate.is_file() and candidate.stat().st_size > 0:
            return str(candidate)
    return ""


def _infer_extension(content_type: str, url: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    mapping = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/avif": ".avif",
    }
    if ct in mapping:
        return mapping[ct]
    path = urlparse(url).path.lower()
    for ext in _SUPPORTED_EXTS:
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


def download_thumbnail(
    thumbnail_url: str,
    proxy: str = "",
    timeout: float = 10.0,
    base_dir: Optional[Path] = None,
) -> str:
    """Download and cache a thumbnail image to disk, returning its local path."""
    clean = thumbnail_url.strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""

    existing = find_cached_thumbnail(clean, base_dir=base_dir)
    if existing:
        return existing

    key = cache_key_for_url(clean)
    with _lock_for(key):
        existing = find_cached_thumbnail(clean, base_dir=base_dir)
        if existing:
            return existing

        thumb_dir = get_thumbnails_dir(base_dir)
        handlers = []
        if proxy.strip():
            handlers.append(
                urllib.request.ProxyHandler({"http": proxy.strip(), "https": proxy.strip()})
            )
        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(
            clean,
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AHS-MediaDL/1.0",
                "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8",
            },
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                content_type = resp.headers.get("Content-Type", "")
                data = resp.read(_MAX_THUMBNAIL_BYTES + 1)
        except Exception:
            return ""

        if not data or len(data) > _MAX_THUMBNAIL_BYTES:
            return ""

        ext = _infer_extension(content_type, clean)
        target = thumb_dir / f"{key}{ext}"
        try:
            fd, tmp_path = tempfile.mkstemp(prefix=f".{key}_", dir=str(thumb_dir))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                os.replace(tmp_path, target)
            except Exception:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise
        except Exception:
            return ""

        return str(target)


def clear_thumbnail_cache(base_dir: Optional[Path] = None) -> None:
    """Remove all cached thumbnail files."""
    thumb_dir = get_thumbnails_dir(base_dir)
    for entry in thumb_dir.iterdir():
        if entry.is_file():
            try:
                entry.unlink()
            except OSError:
                pass
