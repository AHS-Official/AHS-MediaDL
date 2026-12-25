"""Qt-free helpers for normalizing and downloading media thumbnails."""

import urllib.request
from collections.abc import Callable

DEFAULT_THUMBNAIL_HEADERS = {"User-Agent": "Mozilla/5.0"}
THUMBNAIL_CHUNK_SIZE = 64 * 1024


def normalize_thumbnail_url(
    thumbnail_url: str | None,
    *,
    fallback_video_id: str | None = None,
) -> str | None:
    """Normalize a thumbnail URL or resolve a YouTube fallback image URL."""
    raw = str(thumbnail_url or "").strip()
    if not raw:
        return None
    if raw.startswith("//"):
        return f"https:{raw}"
    if raw.startswith(("http://", "https://")):
        return raw
    if not fallback_video_id:
        return None
    return f"https://img.youtube.com/vi/{fallback_video_id}/hqdefault.jpg"


def fetch_thumbnail_bytes(
    url: str,
    *,
    timeout: float = 10,
    chunk_size: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
    opener=urllib.request.urlopen,
) -> bytes:
    """Download thumbnail bytes with optional chunked cancellation checks."""
    if cancel_check and cancel_check():
        raise Exception("DOWNLOAD_CANCELLED")

    req = urllib.request.Request(url, headers=DEFAULT_THUMBNAIL_HEADERS)
    with opener(req, timeout=timeout) as response:
        if chunk_size is None:
            data = response.read()
        else:
            chunks = []
            while True:
                if cancel_check and cancel_check():
                    raise Exception("DOWNLOAD_CANCELLED")
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                chunks.append(chunk)
            data = b"".join(chunks)

    if cancel_check and cancel_check():
        raise Exception("DOWNLOAD_CANCELLED")
    return data
