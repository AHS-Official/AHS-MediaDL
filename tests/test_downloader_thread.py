"""Regression tests for DownloadThread without network or real yt-dlp work."""

from __future__ import annotations

from threading import Event

import pytest
from PySide6.QtCore import Qt

from core import downloader as downloader_module
from core.downloader import DownloadThread


@pytest.fixture(autouse=True)
def neutral_download_settings(monkeypatch):
    """Keep tests independent from the user's persistent application config."""
    defaults = {
        "save_mode": "auto",
        "custom_path": "",
        "speed_limit": "0",
        "browser_cookies": "none",
        "cookie_file": "",
    }
    for key, value in defaults.items():
        monkeypatch.setitem(downloader_module.app_config, key, value)


def observe_thread(worker: DownloadThread):
    """Record signals directly so assertions run after the worker has stopped."""
    events = {"success": [], "errors": []}
    finished = Event()

    worker.download_succeeded.connect(
        lambda: events["success"].append(True),
        Qt.ConnectionType.DirectConnection,
    )
    worker.error.connect(
        lambda message: events["errors"].append(message),
        Qt.ConnectionType.DirectConnection,
    )
    # This is QThread's inherited lifecycle signal, not the app's success signal.
    worker.finished.connect(finished.set, Qt.ConnectionType.DirectConnection)
    return events, finished


def wait_for_thread(worker: DownloadThread, finished: Event) -> None:
    assert finished.wait(5), "QThread.finished was not emitted within 5 seconds"
    assert worker.wait(1000), "The worker thread did not terminate cleanly"


def test_cancel_requested_before_thread_starts_skips_yt_dlp_and_cleans_files(
    monkeypatch, tmp_path, qapp
):
    cleanup_calls = []

    monkeypatch.setattr(
        downloader_module.yt_dlp,
        "YoutubeDL",
        lambda *_args, **_kwargs: pytest.fail("yt-dlp must not start after cancellation"),
    )
    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Cancelled before start",
        save_dir=str(tmp_path),
    )
    worker.cleanup_temp_files = lambda: cleanup_calls.append(True)

    worker.cancel_download()
    worker.run()

    assert worker.outcome == "cancelled"
    assert cleanup_calls == [True]


def test_pause_requested_before_thread_starts_preserves_partial_files(
    monkeypatch, tmp_path, qapp
):
    partial_file = tmp_path / "Paused before start.f137.part"
    partial_file.write_bytes(b"partial-download")

    monkeypatch.setattr(
        downloader_module.yt_dlp,
        "YoutubeDL",
        lambda *_args, **_kwargs: pytest.fail("yt-dlp must not start after pause"),
    )
    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Paused before start",
        save_dir=str(tmp_path),
    )

    worker.pause_download()
    worker.run()

    assert worker.outcome == "paused"
    assert partial_file.read_bytes() == b"partial-download"


def test_success_emits_success_and_inherited_finished(
    monkeypatch, tmp_path, qapp
):
    output_dir = tmp_path / "created-on-demand"
    captured = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            captured["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def download(self, urls):
            captured["urls"] = urls

    monkeypatch.setattr(downloader_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Test video",
        save_dir=str(output_dir),
    )
    events, finished = observe_thread(worker)

    worker.start()
    wait_for_thread(worker, finished)

    assert output_dir.is_dir(), "The target download directory should be created"
    assert captured["urls"] == ["https://example.invalid/video"]
    assert callable(captured["options"]["progress_hooks"][0])
    assert events["success"] == [True]
    assert events["errors"] == []


def test_failure_emits_error_without_success(monkeypatch, tmp_path, qapp):
    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def download(self, urls):
            raise RuntimeError("simulated download failure")

    monkeypatch.setattr(downloader_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Failing video",
        save_dir=str(tmp_path / "failure"),
    )
    events, finished = observe_thread(worker)

    worker.start()
    wait_for_thread(worker, finished)

    assert events["success"] == []
    assert events["errors"] == ["simulated download failure"]


def test_cancellation_emits_cancelled_and_cleans_temporary_files(
    monkeypatch, tmp_path, qapp
):
    download_entered = Event()
    continue_download = Event()
    cleanup_calls = []

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def download(self, urls):
            download_entered.set()
            if not continue_download.wait(5):
                raise RuntimeError("test did not release the fake download")
            self.options["progress_hooks"][0](
                {"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2}
            )

    monkeypatch.setattr(downloader_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Cancelled video",
        save_dir=str(tmp_path / "cancelled"),
    )
    worker.cleanup_temp_files = lambda: cleanup_calls.append(True)
    events, finished = observe_thread(worker)

    worker.start()
    assert download_entered.wait(5), "The fake downloader did not start"
    worker.cancel_download()
    continue_download.set()
    wait_for_thread(worker, finished)

    assert events["success"] == []
    assert events["errors"] == ["Cancelled"]
    assert cleanup_calls == [True]

def test_pause_preserves_partial_files_and_finishes_without_cancellation(
    monkeypatch, tmp_path, qapp
):
    download_entered = Event()
    continue_download = Event()
    partial_file = tmp_path / "Paused video.f137.part"
    partial_file.write_bytes(b"already-downloaded-data")
    cleanup_calls = []

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def download(self, urls):
            download_entered.set()
            if not continue_download.wait(5):
                raise RuntimeError("test did not release the fake download")
            self.options["progress_hooks"][0](
                {"status": "downloading", "downloaded_bytes": 10, "total_bytes": 20}
            )

    monkeypatch.setattr(downloader_module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Paused video",
        save_dir=str(tmp_path),
    )
    worker.cleanup_temp_files = lambda: cleanup_calls.append(True)
    events, finished = observe_thread(worker)

    worker.start()
    assert download_entered.wait(5), "The fake download did not start"
    worker.pause_download()
    continue_download.set()
    wait_for_thread(worker, finished)

    assert worker.outcome == "paused"
    assert events["success"] == []
    assert events["errors"] == []
    assert cleanup_calls == []
    assert partial_file.read_bytes() == b"already-downloaded-data"


def test_cleanup_removes_only_temporary_files_for_the_exact_title(tmp_path, qapp):
    temporary_names = [
        "Song.mp4.part",
        "Song.mp4.ytdl",
        "Song.mp4.part-Frag1",
        "Song.mp4.temp",
    ]
    preserved_names = [
        "Song.mp4",
        "Song remix.mp4.part",
        "Songbird.mp4.part",
        "Other.mp4.part",
    ]

    for name in temporary_names + preserved_names:
        (tmp_path / name).write_bytes(b"test")

    worker = DownloadThread(
        url="https://example.invalid/video",
        format_id="best",
        title="Song",
        save_dir=str(tmp_path),
    )
    worker.cleanup_temp_files()

    assert all(not (tmp_path / name).exists() for name in temporary_names)
    assert all((tmp_path / name).exists() for name in preserved_names)

