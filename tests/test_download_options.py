"""Regression tests for downloader postprocessor configuration."""

from __future__ import annotations

import pytest

from core import downloader as downloader_module
from core.downloader import DownloadThread


@pytest.fixture(autouse=True)
def neutral_download_settings(monkeypatch):
    defaults = {
        "save_mode": "auto",
        "custom_path": "",
        "speed_limit": "0",
        "browser_cookies": "none",
        "cookie_file": "",
    }
    for key, value in defaults.items():
        monkeypatch.setitem(downloader_module.app_config, key, value)


def test_thumbnail_conversion_runs_before_embedding(monkeypatch, tmp_path):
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
        url="https://example.invalid/audio",
        format_id="mp3-128",
        title="Audio with thumbnail",
        save_dir=str(tmp_path),
    )

    worker.run()

    postprocessors = captured["options"]["postprocessors"]
    keys = [processor["key"] for processor in postprocessors]
    convert_index = keys.index("FFmpegThumbnailsConvertor")
    embed_index = keys.index("EmbedThumbnail")

    assert captured["urls"] == ["https://example.invalid/audio"]
    assert postprocessors[convert_index]["format"] == "jpg"
    assert convert_index < embed_index
