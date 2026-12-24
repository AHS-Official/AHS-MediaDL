"""Tests for the advanced per-download inspection data and worker options."""

from unittest.mock import patch

from gui.workers.download_worker import DownloadWorker
from gui.workers.yt_dlp_workers import InspectWorker
from utils.subtitles import resolve_preferred_subtitle_tracks


class SettingsStub:
    def __init__(self, values=None):
        self.values = values or {}

    def get(self, key, default=None):
        return self.values.get(key, default)


def test_inspect_worker_normalizes_individual_audio_video_streams():
    formats = [
        {
            "format_id": "137",
            "ext": "mp4",
            "height": 1080,
            "vcodec": "avc1",
            "acodec": "none",
            "filesize": 1000,
        },
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a",
            "abr": 128,
        },
        {
            "format_id": "22",
            "ext": "mp4",
            "height": 720,
            "vcodec": "avc1",
            "acodec": "mp4a",
        },
        {"format_id": "meta", "vcodec": "none", "acodec": "none"},
        {"vcodec": "avc1", "acodec": "none"},
    ]

    normalized = InspectWorker.normalize_format_options(formats)

    assert [item["format_id"] for item in normalized] == ["137", "140", "22"]
    assert normalized[0]["has_video"] is True
    assert normalized[0]["has_audio"] is False
    assert normalized[1]["has_video"] is False
    assert normalized[1]["has_audio"] is True
    assert normalized[2]["has_video"] is True
    assert normalized[2]["has_audio"] is True


def test_worker_builds_separate_manual_and_automatic_subtitle_arguments():
    options = {
        "subtitle_tracks": [
            {"language": "ar", "kind": "manual"},
            {"language": "en-orig", "kind": "auto"},
        ],
        "embed_metadata": False,
        "embed_thumbnail": False,
    }
    worker = DownloadWorker(
        "https://example.test/video",
        "bestvideo+bestaudio/best",
        "/tmp/video.mp4",
        settings=SettingsStub(),
        download_options=options,
    )

    with (
        patch("gui.workers.download_command_builder.get_ytdlp_cli_args", return_value=[]),
        patch("gui.workers.download_command_builder.get_ffmpeg_path", return_value="/usr/bin/ffmpeg"),
    ):
        args = worker._build_cli_args("/tmp/video")

    assert "--write-subs" in args
    assert "--write-auto-subs" in args
    assert args[args.index("--sub-langs") + 1] == "ar,en-orig"
    assert "--add-metadata" not in args
    assert "--embed-thumbnail" not in args


def test_worker_uses_per_job_audio_format_instead_of_global_setting():
    worker = DownloadWorker(
        "https://example.test/video",
        "audio:251:webm:160",
        "/tmp/audio.opus",
        settings=SettingsStub(),
        download_options={"audio_format": "opus", "subtitle_tracks": []},
    )

    with (
        patch("gui.workers.download_command_builder.get_ytdlp_cli_args", return_value=[]),
        patch("gui.workers.download_command_builder.get_ffmpeg_path", return_value="/usr/bin/ffmpeg"),
    ):
        args = worker._build_cli_args("/tmp/audio")

    assert args[args.index("--audio-format") + 1] == "opus"
    assert args[args.index("-f") + 1] == "251"


def test_worker_applies_fragment_limit_and_custom_filename_template(tmp_path):
    settings = SettingsStub(
        {
            "concurrent_fragments": 7,
            "filename_template": "%(title)s [%(id)s].%(ext)s",
        }
    )
    worker = DownloadWorker(
        "https://example.test/video",
        "best",
        str(tmp_path / "inspected-name.mp4"),
        settings=settings,
        download_options={
            "subtitle_tracks": [],
            "filename_prefix": "01. ",
        },
    )

    with (
        patch("gui.workers.download_command_builder.get_ytdlp_cli_args", return_value=[]),
        patch("gui.workers.download_command_builder.get_ffmpeg_path", return_value="/usr/bin/ffmpeg"),
    ):
        args = worker._build_cli_args(str(tmp_path / "inspected-name"))

    assert args[args.index("-N") + 1] == "7"
    assert args[args.index("-o") + 1] == str(
        tmp_path / "01. %(title)s [%(id)s].%(ext)s"
    )
    assert args[args.index("--print") + 1] == "after_move:__AHS_FILEPATH__%(filepath)s"


def test_worker_rejects_filename_template_parent_directory_escape(tmp_path):
    settings = SettingsStub({"filename_template": "../outside/%(title)s.%(ext)s"})
    worker = DownloadWorker(
        "https://example.test/video",
        "best",
        str(tmp_path / "video.mp4"),
        settings=settings,
    )

    import pytest

    with patch("gui.workers.download_command_builder.get_ytdlp_cli_args", return_value=[]):
        with pytest.raises(ValueError):
            worker._build_cli_args(str(tmp_path / "video"))


def test_playlist_subtitle_policy_prefers_both_requested_manual_languages():
    subtitles = {
        "ar": {"type": "Manual", "code": "ar"},
        "en-US": {"type": "Manual", "code": "en-US"},
        "fr-orig": {"type": "Auto", "code": "fr-orig"},
    }

    selected = resolve_preferred_subtitle_tracks(
        subtitles,
        primary_lang="ar",
        secondary_lang="en",
        download_both=True,
    )

    assert selected == [
        {"language": "ar", "kind": "manual"},
        {"language": "en-US", "kind": "manual"},
    ]


def test_playlist_subtitle_policy_keeps_automatic_fallback_opt_in():
    subtitles = {
        "fr-original": {"type": "Auto", "code": "fr-original"},
        "de": {"type": "Auto", "code": "de"},
    }

    assert resolve_preferred_subtitle_tracks(
        subtitles,
        primary_lang="ar",
        secondary_lang="en",
        fallback_enabled=False,
    ) == []
    assert resolve_preferred_subtitle_tracks(
        subtitles,
        primary_lang="ar",
        secondary_lang="en",
        fallback_enabled=True,
    ) == [{"language": "fr-original", "kind": "auto"}]



def test_video_only_best_stream_is_counted_as_one_download_part():
    worker = DownloadWorker(
        "https://example.test/video",
        "bestvideo",
        "/tmp/video.mp4",
        settings=SettingsStub(),
        download_options={"subtitle_tracks": []},
    )

    assert worker.expected_files_count == 1


def test_video_and_audio_streams_are_counted_as_two_download_parts():
    worker = DownloadWorker(
        "https://example.test/video",
        "137+bestaudio/best",
        "/tmp/video.mp4",
        settings=SettingsStub(),
        download_options={"subtitle_tracks": []},
    )

    assert worker.expected_files_count == 2



def test_playlist_filename_reservation_prevents_duplicate_titles(tmp_path):
    from gui.components.dialogs.advanced_download_dialogs import _OptionsDialog

    reserved = set()
    first = _OptionsDialog._unique_path(str(tmp_path), "Same title.mp4", reserved)
    reserved.add(first)
    second = _OptionsDialog._unique_path(str(tmp_path), "Same title.mp4", reserved)

    assert first == str(tmp_path / "Same title.mp4")
    assert second == str(tmp_path / "Same title_1.mp4")
