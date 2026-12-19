"""Regression tests for InfoFetcher and ThumbnailWorker without network access."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from core import workers as workers_module
from core.workers import InfoFetcher, ThumbnailWorker
from utils import settings as settings_module


@pytest.fixture(autouse=True)
def neutral_worker_settings(monkeypatch):
    """Prevent tests from reading browser-cookie settings from the real config."""
    monkeypatch.setitem(settings_module.app_config, "browser_cookies", "none")
    monkeypatch.setitem(settings_module.app_config, "cookie_file", "")


class FakeResponse:
    def __init__(self, data: bytes):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.data


def connect_info_signals(worker: InfoFetcher):
    received = []
    errors = []
    worker.info_received.connect(
        lambda info, thumbnail: received.append((info, thumbnail)),
        Qt.ConnectionType.DirectConnection,
    )
    worker.error_received.connect(
        errors.append,
        Qt.ConnectionType.DirectConnection,
    )
    return received, errors


def connect_thumbnail_signal(worker: ThumbnailWorker):
    loaded = []
    worker.thumb_loaded.connect(
        lambda index, data: loaded.append((index, data)),
        Qt.ConnectionType.DirectConnection,
    )
    return loaded


def test_info_fetcher_extracts_single_video(monkeypatch, qapp):
    expected_info = {"id": "video123", "title": "Example"}
    captured = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            captured["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def extract_info(self, url, download):
            captured["url"] = url
            captured["download"] = download
            return expected_info

    monkeypatch.setattr(workers_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = InfoFetcher("https://www.youtube.com/watch?v=video123")
    received, errors = connect_info_signals(worker)

    worker.run()

    assert captured["url"] == "https://www.youtube.com/watch?v=video123"
    assert captured["download"] is False
    assert captured["options"]["noplaylist"] is True
    assert captured["options"]["extract_flat"] is False
    assert captured["options"]["skip_download"] is True
    assert received == [(expected_info, b"")]
    assert errors == []


def test_info_fetcher_normalizes_video_playlist_url(monkeypatch, qapp):
    expected_info = {"id": "playlist123", "entries": []}
    captured = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            captured["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def extract_info(self, url, download):
            captured["url"] = url
            return expected_info

    monkeypatch.setattr(workers_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = InfoFetcher(
        "https://www.youtube.com/watch?v=video123&list=PLabc_123",
        fetch_playlist=True,
    )
    received, errors = connect_info_signals(worker)

    worker.run()

    assert captured["url"] == "https://www.youtube.com/playlist?list=PLabc_123"
    assert captured["options"]["noplaylist"] is False
    assert captured["options"]["extract_flat"] is True
    assert received == [(expected_info, b"")]
    assert errors == []


def test_info_fetcher_emits_error_without_info(monkeypatch, qapp):
    class FakeYoutubeDL:
        def __init__(self, options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def extract_info(self, url, download):
            raise RuntimeError("simulated metadata failure")

    monkeypatch.setattr(workers_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = InfoFetcher("https://example.invalid/video")
    received, errors = connect_info_signals(worker)

    worker.run()

    assert received == []
    assert errors == ["simulated metadata failure"]


def test_info_fetcher_suppresses_result_after_cancellation(monkeypatch, qapp):
    class FakeYoutubeDL:
        def __init__(self, options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def extract_info(self, url, download):
            worker.cancel_fetch()
            return {"id": "cancelled"}

    monkeypatch.setattr(workers_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = InfoFetcher("https://example.invalid/video")
    received, errors = connect_info_signals(worker)

    worker.run()

    assert received == []
    assert errors == []


def test_thumbnail_worker_loads_last_url_from_thumbnail_list(monkeypatch, qapp):
    image_data = b"fake-image-data"
    requested_urls = []

    def fake_urlopen(request, timeout):
        requested_urls.append(request.full_url)
        assert timeout == 10
        return FakeResponse(image_data)

    monkeypatch.setattr(workers_module.urllib.request, "urlopen", fake_urlopen)
    worker = ThumbnailWorker(
        index=7,
        thumb_url=[
            {"url": "https://cdn.example/thumbnail-small.jpg"},
            {"url": "https://cdn.example/thumbnail-large.jpg"},
        ],
    )
    loaded = connect_thumbnail_signal(worker)

    worker.run()

    assert requested_urls == ["https://cdn.example/thumbnail-large.jpg"]
    assert loaded == [(7, image_data)]


def test_thumbnail_worker_falls_back_to_youtube_thumbnail(monkeypatch, qapp):
    image_data = b"fallback-image-data"
    requested_urls = []

    def fake_urlopen(request, timeout):
        requested_urls.append(request.full_url)
        if len(requested_urls) == 1:
            raise OSError("primary thumbnail unavailable")
        return FakeResponse(image_data)

    monkeypatch.setattr(workers_module.urllib.request, "urlopen", fake_urlopen)
    worker = ThumbnailWorker(
        index=3,
        thumb_url="https://cdn.example/broken-thumbnail.jpg",
        video_id="video123",
    )
    loaded = connect_thumbnail_signal(worker)

    worker.run()

    assert requested_urls == [
        "https://cdn.example/broken-thumbnail.jpg",
        "https://img.youtube.com/vi/video123/hqdefault.jpg",
    ]
    assert loaded == [(3, image_data)]


def test_thumbnail_worker_builds_youtube_url_from_video_id(monkeypatch, qapp):
    image_data = b"youtube-image-data"
    requested_urls = []

    def fake_urlopen(request, timeout):
        requested_urls.append(request.full_url)
        return FakeResponse(image_data)

    monkeypatch.setattr(workers_module.urllib.request, "urlopen", fake_urlopen)
    worker = ThumbnailWorker(index=4, thumb_url="video456")
    loaded = connect_thumbnail_signal(worker)

    worker.run()

    assert requested_urls == ["https://img.youtube.com/vi/video456/hqdefault.jpg"]
    assert loaded == [(4, image_data)]

def test_thumbnail_worker_suppresses_result_after_cancellation(monkeypatch, qapp):
    image_data = b"cancelled-image-data"

    worker = ThumbnailWorker(
        index=5,
        thumb_url="https://cdn.example/thumbnail.jpg",
    )

    def fake_urlopen(request, timeout):
        worker.cancel()
        return FakeResponse(image_data)

    monkeypatch.setattr(workers_module.urllib.request, "urlopen", fake_urlopen)
    loaded = connect_thumbnail_signal(worker)
    worker.run()

    assert loaded == []

