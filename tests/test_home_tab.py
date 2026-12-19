"""GUI regression tests for HomeTab behavior and playlist queue order."""

from __future__ import annotations

import pytest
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
