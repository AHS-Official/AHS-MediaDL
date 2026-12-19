"""GUI regression tests for HomeTab behavior and playlist queue order."""

from __future__ import annotations

from threading import Event, Lock
from time import monotonic, sleep

import pytest
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QCheckBox, QWidget

from gui.tabs.tab_home import HomeTab
from utils import settings as settings_module
from gui.tabs import tab_home as home_module


class QueueCapture:
    def __init__(self):
        self.items = []

    def _create_and_insert_queue_item(self, *args):
        self.items.append(args)


class MainWindowStub(QWidget):
    def __init__(self):
        super().__init__()
        self.tab_queue = QueueCapture()
        self.selected_tab = None

    def switch_tab(self, index):
        self.selected_tab = index


@pytest.fixture(autouse=True)
def neutral_home_settings(monkeypatch):
    defaults = {
        "show_thumbnails": False,
        "allow_downgrade": True,
        "save_mode": "auto",
        "embed_subs_default": True,
        "last_sub_state": False,
        "last_video_format": "bestvideo[height<=1080]+bestaudio/best",
        "last_audio_format": "mp3-128",
        "primary_sub_lang": "ar",
        "secondary_sub_lang": "en",
    }
    for key, value in defaults.items():
        monkeypatch.setitem(home_module.app_config, key, value)
    monkeypatch.setattr(settings_module, "save_settings", lambda _config: None)


def test_live_stream_with_missing_duration_is_displayed_without_crashing(qapp):
    home = HomeTab()

    home.on_info_loaded(
        {
            "webpage_url": "https://example.invalid/live",
            "title": "Live stream",
            "duration": None,
            "is_live": True,
            "formats": [],
            "subtitles": {},
            "automatic_captions": {},
        },
        b"",
    )

    duration_text = home.video_duration_label.text()
    assert "Live" in duration_text or "بث مباشر" in duration_text
    assert not home.video_duration_label.isHidden()


def test_playlist_items_are_added_to_queue_in_original_order(qapp):
    main_window = MainWindowStub()
    home = HomeTab(main_window)
    home.content_layout.setCurrentWidget(home.playlist_layout_w)
    home.pl_quality_combo.addItem("Best quality", "best")

    entries = [
        ("https://example.invalid/1", "First video", True),
        ("https://example.invalid/2", "Second video", False),
        ("https://example.invalid/3", "Third video", True),
    ]
    home.entries_checkboxes = []
    for url, title, checked in entries:
        checkbox = QCheckBox(title)
        checkbox.setProperty("url", url)
        checkbox.setProperty("title", title)
        checkbox.setChecked(checked)
        home.entries_checkboxes.append(checkbox)

    home.playlist_thumbs_data = {}
    home.add_to_queue()

    queued = [(item[0], item[1]) for item in main_window.tab_queue.items]
    assert queued == [
        ("https://example.invalid/1", "First video"),
        ("https://example.invalid/3", "Third video"),
    ]
    assert main_window.selected_tab == 1


def test_playlist_quality_labels_have_no_unformatted_placeholders(qapp):
    home = HomeTab()

    home.on_info_loaded(
        {
            "_type": "playlist",
            "entries": [
                {"id": "video001", "title": "First video"},
                {"id": "video002", "title": "Second video"},
            ],
        },
        b"",
    )

    labels = [
        home.pl_quality_combo.itemText(index)
        for index in range(home.pl_quality_combo.count())
        if home.pl_quality_combo.itemData(index) is not None
    ]
    assert labels
    assert all("{" not in label and "}" not in label for label in labels)


def test_single_video_quality_label_does_not_repeat_resolution(qapp):
    home = HomeTab()

    home.on_info_loaded(
        {
            "webpage_url": "https://example.invalid/video",
            "title": "Example video",
            "duration": 600,
            "formats": [
                {
                    "format_id": "137",
                    "vcodec": "avc1",
                    "acodec": "none",
                    "height": 1080,
                    "filesize": 1_048_576,
                },
                {
                    "format_id": "140",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "abr": 128,
                    "filesize": 128_000,
                },
            ],
            "subtitles": {},
            "automatic_captions": {},
        },
        b"",
    )

    labels = [
        home.quality_combo.itemText(index)
        for index in range(home.quality_combo.count())
        if home.quality_combo.itemData(index) is not None
    ]
    video_labels = [label for label in labels if "1080p" in label]
    assert len(video_labels) == 1
    assert video_labels[0].count("1080p") == 1

def test_latest_info_request_waits_for_cancelled_worker_and_discards_stale_result(
    monkeypatch, qapp
):
    workers = []
    results = []

    class ControlledInfoFetcher(QThread):
        info_received = Signal(dict, bytes)
        error_received = Signal(str)

        def __init__(self, url, fetch_playlist=False, parent=None):
            super().__init__(parent)
            self.url = url
            self.cancelled = False
            self.started = Event()
            self.release = Event()
            workers.append(self)

        def cancel_fetch(self):
            self.cancelled = True

        def run(self):
            self.started.set()
            self.release.wait(5)
            if not self.cancelled:
                self.info_received.emit({"title": self.url}, b"")

    monkeypatch.setattr(home_module, "InfoFetcher", ControlledInfoFetcher)
    home = HomeTab()
    home.on_info_loaded = lambda info, _thumb: results.append(info["title"])

    try:
        first_url = "https://example.invalid/first"
        second_url = "https://example.invalid/second"
        home.url_input.setText(first_url)
        home.fetch_video_info()
        assert workers[0].started.wait(2)

        home.url_input.setText(second_url)
        home.fetch_video_info()
        assert workers[0].cancelled is True
        assert len(workers) == 1

        workers[0].release.set()
        deadline = monotonic() + 3
        while len(workers) < 2 and monotonic() < deadline:
            qapp.processEvents()
            sleep(0.01)

        assert len(workers) == 2
        assert workers[1].started.wait(2)
        workers[1].release.set()

        deadline = monotonic() + 3
        while not results and monotonic() < deadline:
            qapp.processEvents()
            sleep(0.01)

        assert results == [second_url]
        deadline = monotonic() + 2
        while home.has_running_workers() and monotonic() < deadline:
            qapp.processEvents()
            sleep(0.01)
        assert not home.has_running_workers()
    finally:
        for worker in workers:
            worker.release.set()
        deadline = monotonic() + 3
        while home.has_running_workers() and monotonic() < deadline:
            qapp.processEvents()
            sleep(0.01)


def test_thumbnail_scheduler_limits_concurrent_workers(monkeypatch, qapp):
    release = Event()
    lock = Lock()
    active = 0
    peak_active = 0
    created = []

    class ControlledThumbnailWorker(QThread):
        thumb_loaded = Signal(int, bytes)

        def __init__(self, index, thumb_url=None, video_id=None, parent=None):
            super().__init__(parent)
            self.index = index
            self.cancelled = False
            created.append(self)

        def cancel(self):
            self.cancelled = True

        def run(self):
            nonlocal active, peak_active
            with lock:
                active += 1
                peak_active = max(peak_active, active)
            release.wait(5)
            if not self.cancelled:
                self.thumb_loaded.emit(self.index, b"thumbnail")
            with lock:
                active -= 1

    monkeypatch.setattr(home_module, "ThumbnailWorker", ControlledThumbnailWorker)
    home = HomeTab()

    try:
        for index in range(9):
            home._queue_thumbnail(
                index,
                f"https://cdn.example/{index}.jpg",
                None,
                "ignored",
                home._view_generation,
            )

        assert len(home._thumbnail_workers) == 4
        assert len(home._thumbnail_pending) == 5
        assert len(created) == 4

        release.set()
        deadline = monotonic() + 5
        while (home._thumbnail_workers or home._thumbnail_pending) and monotonic() < deadline:
            qapp.processEvents()
            sleep(0.01)

        assert not home._thumbnail_workers
        assert not home._thumbnail_pending
        assert len(created) == 9
        assert peak_active <= 4
    finally:
        release.set()
        home.shutdown_workers()
        deadline = monotonic() + 3
        while home.has_running_workers() and monotonic() < deadline:
            qapp.processEvents()
            sleep(0.01)


def test_playlist_subtitle_menu_uses_configured_languages_not_placeholder(qapp):
    home = HomeTab()

    home.on_info_loaded(
        {
            "_type": "playlist",
            "entries": [
                {"id": "video001", "title": "First video"},
                {"id": "video002", "title": "Second video"},
            ],
        },
        b"",
    )

    languages = [
        home.sub_combo.itemData(index)
        for index in range(home.sub_combo.count())
        if home.sub_combo.itemData(index) is not None
    ]

    assert languages == ["ar", "en"]
    assert "available" not in languages
    assert home.sub_check.isEnabled()
    assert home.sub_combo.currentData() == "ar"

