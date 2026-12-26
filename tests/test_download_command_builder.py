"""Focused tests for the standalone yt-dlp download command builder."""

import ast
from pathlib import Path
from unittest.mock import patch

import pytest

from gui.workers.download_command_builder import (
    build_download_cli_args,
    is_valid_filename_template,
)

ROOT = Path(__file__).resolve().parents[1]


class SettingsStub:
    def __init__(self, values=None):
        self.values = values or {}

    def get(self, key, default=None):
        return self.values.get(key, default)


def _build_args(*, settings=None, **overrides):
    values = {
        "settings": settings or SettingsStub(),
        "url": "https://example.test/video",
        "format_code": "bestvideo+bestaudio/best",
        "save_path": "/tmp/ahs-command-builder-test.mp4",
        "base_path": "/tmp/ahs-command-builder-test",
        "sub_lang": None,
        "subtitle_kind": None,
        "download_options": None,
    }
    values.update(overrides)
    with (
        patch(
            "gui.workers.download_command_builder.get_ytdlp_cli_args",
            return_value=[],
        ),
        patch(
            "gui.workers.download_command_builder.get_ffmpeg_path",
            return_value="/usr/bin/ffmpeg",
        ),
    ):
        return build_download_cli_args(**values)


def test_builder_keeps_the_source_url_and_adds_shared_runtime_arguments():
    args = _build_args()

    assert args[-1] == "https://example.test/video"
    assert args[args.index("--ffmpeg-location") + 1] == "/usr/bin"
    assert "--progress-template" in args
    assert args[args.index("-f") + 1] == "bestvideo+bestaudio/best"


def test_builder_applies_current_limit_and_strict_format_override():
    settings = SettingsStub({"quality_fallback": False})
    args = _build_args(
        settings=settings,
        current_limit="2M",
        format_override="bestvideo[height<=720]/best",
        download_options={"embed_metadata": False, "embed_thumbnail": False},
    )

    assert args[args.index("-r") + 1] == "2M"
    assert args[args.index("-f") + 1] == "bestvideo[height=720]"
    assert "--add-metadata" not in args
    assert "--embed-thumbnail" not in args


def test_builder_rejects_unsafe_filename_templates_before_binary_lookup():
    settings = SettingsStub({"filename_template": "../outside/%(title)s.%(ext)s"})
    with (
        patch(
            "gui.workers.download_command_builder.get_ytdlp_cli_args",
            return_value=[],
        ),
        patch(
            "gui.workers.download_command_builder.get_ffmpeg_path",
            return_value="/usr/bin/ffmpeg",
        ) as get_ffmpeg_path,
        pytest.raises(ValueError),
    ):
        build_download_cli_args(
            settings=settings,
            url="https://example.test/video",
            format_code="best",
            save_path="/tmp/video.mp4",
            base_path="/tmp/video",
            sub_lang=None,
            subtitle_kind=None,
            download_options=None,
        )

    get_ffmpeg_path.assert_not_called()


def test_command_builder_has_no_qt_or_download_worker_dependency():
    builder_path = ROOT / "gui/workers/download_command_builder.py"
    worker_path = ROOT / "gui/workers/download_worker.py"

    builder_tree = ast.parse(builder_path.read_text(encoding="utf-8"))
    worker_tree = ast.parse(worker_path.read_text(encoding="utf-8"))

    def imported_modules(tree):
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module)
        return modules

    builder_imports = imported_modules(builder_tree)
    worker_imports = imported_modules(worker_tree)

    assert not any(
        module == "PySide6" or module.startswith("PySide6.")
        for module in builder_imports
    )
    assert "gui.workers.download_worker" not in builder_imports
    assert "gui.workers.download_command_builder" in worker_imports


def test_is_valid_filename_template():
    assert is_valid_filename_template("")
    assert is_valid_filename_template("%(title)s.%(ext)s")
    assert is_valid_filename_template("channel/%(title)s [%(id)s].%(ext)s")
    assert not is_valid_filename_template("/tmp/%(title)s.%(ext)s")
    assert not is_valid_filename_template("C:\\temp\\%(title)s.%(ext)s")
    assert not is_valid_filename_template("../%(title)s.%(ext)s")
    assert not is_valid_filename_template("sub/../%(title)s.%(ext)s")
