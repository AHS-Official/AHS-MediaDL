from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ahs_mediadl.core.models import DownloadTask
from ahs_mediadl.services.errors import MissingToolError, OutputDirectoryError, classify_download_error
from ahs_mediadl.services.ffmpeg_service import FFmpegService
from ahs_mediadl.services.file_service import FileService
from ahs_mediadl.services.format_selector import (
    RESOLUTION_BANDS,
    build_quick_video_selector,
    build_video_selector,
    select_nearest_video_format,
    select_quick_video_format,
)
from ahs_mediadl.services.tools_manager import ToolsManager
from ahs_mediadl.services.ytdlp_service import YtDlpService


class FakeCompleted:
    def __init__(self, stdout="tool version 1.0", stderr=""):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = 0


class FakeYDL:
    def __init__(self, options, info, error=None):
        self.params = options
        self.info = info
        self.error = error
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def extract_info(self, url, download=False):
        self.calls.append((url, download))
        if self.error is not None:
            raise self.error
        if download:
            for hook in self.params.get("progress_hooks", []):
                hook({
                    "status": "downloading",
                    "downloaded_bytes": 50,
                    "total_bytes": 100,
                    "speed": 1048576,
                    "eta": 2,
                    "filename": self.info.get("filepath"),
                    "tmpfilename": self.info.get("filepath") + ".part",
                    "info_dict": self.info,
                })
                hook({"status": "finished", "filename": self.info.get("filepath"),
                      "info_dict": self.info})
            for hook in self.params.get("postprocessor_hooks", []):
                hook({"status": "started", "postprocessor": "FFmpegMetadata",
                      "info_dict": self.info})
                hook({"status": "finished", "postprocessor": "FFmpegMetadata",
                      "info_dict": self.info})
        return dict(self.info)

    def prepare_filename(self, info):
        return info.get("filepath", "/tmp/fallback.mp4")


class FakeFFmpegService:
    def require_available(self):
        return self

    def build_yt_dlp_options(self):
        return {"ffmpeg_location": "/fake/bin/ffmpeg"}

    @staticmethod
    def metadata_postprocessor():
        return {"key": "FFmpegMetadata"}

    @staticmethod
    def thumbnail_postprocessor():
        return {"key": "EmbedThumbnail", "already_have_thumbnail": False}

    @staticmethod
    def audio_postprocessor(codec="mp3", quality=None):
        return {"key": "FFmpegExtractAudio", "preferredcodec": codec,
                **({"preferredquality": quality} if quality else {})}

    @staticmethod
    def remux_postprocessor(container):
        return {"key": "FFmpegVideoRemuxer", "preferedformat": container}


class FormatSelectorTests(unittest.TestCase):
    def setUp(self):
        self.info = {"formats": [
            {"format_id": "144", "height": 144, "vcodec": "avc1", "acodec": "none", "tbr": 300},
            {"format_id": "240", "height": 240, "vcodec": "avc1", "acodec": "none", "tbr": 500},
            {"format_id": "340", "height": 340, "vcodec": "avc1", "acodec": "none", "tbr": 900},
            {"format_id": "440", "height": 440, "vcodec": "avc1", "acodec": "none", "tbr": 1200},
            {"format_id": "580", "height": 580, "vcodec": "avc1", "acodec": "none", "tbr": 1800},
            {"format_id": "620", "height": 620, "vcodec": "avc1", "acodec": "none", "tbr": 2000},
        ]}

    def test_resolution_bands_match_approved_ranges(self):
        self.assertEqual(RESOLUTION_BANDS[144], (0, 144))
        self.assertEqual(RESOLUTION_BANDS[360], (241, 360))
        self.assertEqual(RESOLUTION_BANDS[1080], (721, 1080))
        self.assertEqual(RESOLUTION_BANDS[4320], (2161, 4320))

    def test_nearest_in_band_format_is_selected(self):
        chosen = select_nearest_video_format(self.info, 360)
        self.assertEqual(chosen.format_id, "340")

    def test_empty_band_falls_back_to_closest_available_resolution(self):
        chosen = select_nearest_video_format({"formats": self.info["formats"][:2]}, 360)
        self.assertEqual(chosen.format_id, "240")

    def test_equal_distance_prefers_higher_resolution(self):
        info = {"formats": [
            {"format_id": "480", "height": 480, "vcodec": "avc1", "acodec": "none"},
            {"format_id": "960", "height": 960, "vcodec": "avc1", "acodec": "none"},
        ]}
        chosen = select_nearest_video_format(info, 720)
        self.assertEqual(chosen.height, 960)

    def test_same_height_prefers_bitrate_then_progressive(self):
        info = {"formats": [
            {"format_id": "low", "height": 720, "vcodec": "avc1", "acodec": "none", "tbr": 900},
            {"format_id": "high", "height": 720, "vcodec": "avc1", "acodec": "none", "tbr": 2000},
        ]}
        self.assertEqual(select_nearest_video_format(info, 720).format_id, "high")

    def test_quick_download_maximum_quality(self):
        chosen = select_quick_video_format(self.info, max_height=480)
        self.assertEqual(chosen.height, 440)

    def test_quick_download_without_cap_uses_highest(self):
        chosen = select_quick_video_format(self.info)
        self.assertEqual(chosen.height, 620)

    def test_no_format_under_quick_cap_raises(self):
        with self.assertRaises(Exception):
            select_quick_video_format(self.info, max_height=100)

    def test_video_only_selector_adds_best_audio(self):
        chosen = select_nearest_video_format(self.info, 360)
        self.assertEqual(build_video_selector(chosen), "340+bestaudio/best")

    def test_quick_selector_supports_optional_maximum_height(self):
        self.assertEqual(build_quick_video_selector(1080),
                         "bestvideo[height<=1080]+bestaudio/best[height<=1080]")
        self.assertEqual(build_quick_video_selector(), "bestvideo+bestaudio/best")


class FileServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.service = FileService()

    def tearDown(self):
        self.temp.cleanup()

    def test_prepare_directory_creates_nested_path(self):
        target = self.root / "nested" / "downloads"
        result = self.service.prepare_directory(target)
        self.assertTrue(result.is_dir())

    def test_empty_directory_is_rejected(self):
        with self.assertRaises(OutputDirectoryError):
            self.service.prepare_directory("")

    def test_filename_sanitization_preserves_unicode(self):
        self.assertEqual(self.service.sanitize_stem("فيديو: تجربة/1"), "فيديو_ تجربة_1")

    def test_output_template_uses_unique_title(self):
        (self.root / "Example.mp4").write_bytes(b"existing")
        task = DownloadTask(url="https://example.invalid", title="Example", download_dir=str(self.root))
        template = self.service.build_output_template(task)
        self.assertTrue(template.endswith("Example (1).%(ext)s"))

    def test_output_template_uses_custom_task_filename_without_changing_title(self):
        task = DownloadTask(
            url="https://example.invalid",
            title="Original media title",
            download_dir=str(self.root),
            extra_data={"output_filename": "My edited filename"},
        )
        template = self.service.build_output_template(task)
        self.assertTrue(template.endswith("My edited filename.%(ext)s"))
        self.assertEqual(task.title, "Original media title")

    def test_custom_output_filename_is_sanitized_and_collision_checked(self):
        (self.root / "My_ Video.mp4").write_bytes(b"existing")
        task = DownloadTask(
            url="https://example.invalid",
            title="Original title",
            download_dir=str(self.root),
            extra_data={"output_filename": "My: Video"},
        )
        template = self.service.build_output_template(task)
        self.assertTrue(template.endswith("My_ Video (1).%(ext)s"))

    def test_output_template_avoids_directory_name_collision(self):
        (self.root / "Example").mkdir()
        task = DownloadTask(url="https://example.invalid", title="Example", download_dir=str(self.root))
        template = self.service.build_output_template(task)
        self.assertTrue(template.endswith("Example (1).%(ext)s"))

    def test_output_template_reserves_names_for_waiting_tasks(self):
        first = DownloadTask(id="first", title="Same title", download_dir=str(self.root))
        second = DownloadTask(id="second", title="Same title", download_dir=str(self.root))
        first_template = self.service.build_output_template(first)
        second_template = self.service.build_output_template(second)
        self.assertTrue(first_template.endswith("Same title.%(ext)s"))
        self.assertTrue(second_template.endswith("Same title (1).%(ext)s"))

    def test_saved_output_template_is_reused_by_a_fresh_file_service(self):
        original = DownloadTask(
            id="resume-task", title="Resume me", download_dir=str(self.root)
        )
        first_service = FileService()
        first_template = first_service.build_output_template(original)
        partial = Path(first_template.replace("%(ext)s", "mp4") + ".part")
        partial.write_bytes(b"partial media bytes")

        restored = DownloadTask.from_dict(original.to_dict())
        second_service = FileService()
        resumed_template = second_service.build_output_template(restored)
        self.assertEqual(resumed_template, first_template)
        self.assertTrue(partial.exists())

    def test_single_playlist_subtitle_drops_language_suffix(self):
        task = DownloadTask(id="single-sub", title="Movie", download_dir=str(self.root))
        self.service.begin_task(task)
        media = self.root / "Movie.mp4"
        media.write_bytes(b"video")
        subtitle = self.root / "Movie.ar.srt"
        subtitle.write_text("caption", encoding="utf-8")
        renamed = self.service.normalize_single_subtitle_filename(task, str(media), "ar")
        self.assertEqual(renamed, str(self.root / "Movie.srt"))
        self.assertTrue((self.root / "Movie.srt").exists())
        self.assertFalse(subtitle.exists())

    def test_cancel_cleanup_tracks_the_renamed_single_subtitle(self):
        task = DownloadTask(id="single-sub-cancel", title="Movie", download_dir=str(self.root))
        self.service.begin_task(task)
        media = self.root / "Movie.mp4"
        media.write_bytes(b"video")
        subtitle = self.root / "Movie.ar.srt"
        subtitle.write_text("caption", encoding="utf-8")
        self.service.track_paths("single-sub-cancel", media, subtitle, allowed_directory=self.root)
        renamed = self.service.normalize_single_subtitle_filename(task, str(media), "ar")
        self.assertEqual(renamed, str(self.root / "Movie.srt"))
        removed = self.service.cleanup_partial_files(task)
        self.assertIn(str(self.root / "Movie.srt"), removed)
        self.assertFalse((self.root / "Movie.srt").exists())

    def test_single_subtitle_rename_never_overwrites_existing_file(self):
        task = DownloadTask(id="single-sub-existing", title="Movie", download_dir=str(self.root))
        existing = self.root / "Movie.srt"
        existing.write_text("keep", encoding="utf-8")
        self.service.begin_task(task)
        media = self.root / "Movie.mp4"
        media.write_bytes(b"video")
        subtitle = self.root / "Movie.ar.srt"
        subtitle.write_text("new caption", encoding="utf-8")
        renamed = self.service.normalize_single_subtitle_filename(task, str(media), "ar")
        self.assertIsNone(renamed)
        self.assertEqual(existing.read_text(encoding="utf-8"), "keep")
        self.assertTrue(subtitle.exists())

    def test_saved_output_template_cannot_escape_task_download_directory(self):
        outside = self.root.parent / "outside" / "video.%(ext)s"
        task = DownloadTask(
            id="unsafe-template",
            title="Video",
            download_dir=str(self.root),
            extra_data={"output_template": str(outside)},
        )
        with self.assertRaises(OutputDirectoryError):
            FileService().build_output_template(task)

    def test_partial_cleanup_only_removes_tracked_files_inside_target(self):
        partial = self.root / "video.mp4.part"
        final = self.root / "video.mp4"
        partial.write_bytes(b"partial")
        final.write_bytes(b"output")
        outside = self.root.parent / "outside.partial"
        outside.write_bytes(b"leave")
        self.service.begin_task(DownloadTask(id="task-1", download_dir=str(self.root)))
        self.service.track_paths("task-1", partial, final, outside, allowed_directory=self.root)
        task = DownloadTask(id="task-1", download_dir=str(self.root))
        removed = self.service.cleanup_partial_files(task)
        self.assertIn(str(partial), removed)
        self.assertNotIn(str(final), removed)
        self.assertTrue(final.exists())
        self.assertTrue(outside.exists())

    def test_cancel_cleanup_preserves_preexisting_final_file(self):
        existing = self.root / "keep.mp4"
        existing.write_bytes(b"old user file")
        task = DownloadTask(id="safe-task", download_dir=str(self.root))
        self.service.begin_task(task)
        self.service.track_paths("safe-task", existing, allowed_directory=self.root)
        self.service.cleanup_partial_files(task)
        self.assertEqual(existing.read_bytes(), b"old user file")

    def test_forget_task_discards_tracking(self):
        partial = self.root / "video.part"
        partial.write_bytes(b"partial")
        self.service.track_paths("task-2", partial, allowed_directory=self.root)
        self.service.forget_task("task-2")
        self.assertEqual(self.service.tracked_paths("task-2"), ())


class ToolManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bin_dir = Path(self.temp.name)
        self.runner_calls = []

        def runner(args, **kwargs):
            self.runner_calls.append(args)
            if args[0].endswith("ffmpeg"):
                return FakeCompleted("ffmpeg version 8.0")
            if args[0].endswith("ffprobe"):
                return FakeCompleted("ffprobe version 8.0")
            return FakeCompleted("2026.11.20")

        self.manager = ToolsManager(self.bin_dir, command_runner=runner)

    def tearDown(self):
        self.temp.cleanup()

    def _executable(self, name):
        path = self.bin_dir / name
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o755)
        return path

    def test_managed_binary_is_discovered(self):
        path = self._executable("yt-dlp")
        info = self.manager.find_tool("yt-dlp", preference="managed")
        self.assertEqual(info.path, str(path.resolve()))
        self.assertEqual(info.source, "managed")
        self.assertTrue(info.available)
        self.assertEqual(info.version, "2026.11.20")

    def test_missing_managed_binary_is_reported(self):
        info = self.manager.find_tool("yt-dlp", preference="managed")
        self.assertFalse(info.available)
        self.assertEqual(info.source, "missing")

    def test_custom_path_must_be_executable(self):
        path = self.bin_dir / "non-executable"
        path.write_text("not executable")
        info = self.manager.find_tool("yt-dlp", preference="custom", custom_path=path)
        self.assertFalse(info.available)

    def test_ffmpeg_detects_companion_ffprobe(self):
        ffmpeg = self._executable("ffmpeg")
        ffprobe = self._executable("ffprobe")
        info = self.manager.find_tool("ffmpeg", preference="managed")
        self.assertEqual(info.path, str(ffmpeg.resolve()))
        self.assertEqual(info.companion_path, str(ffprobe.resolve()))

    def test_auto_ffmpeg_selection_falls_back_to_complete_managed_pair(self):
        managed_ffmpeg = self._executable("ffmpeg")
        managed_ffprobe = self._executable("ffprobe")
        with patch("ahs_mediadl.services.tools_manager.shutil.which",
                   side_effect=lambda name: "/system/ffmpeg" if name == "ffmpeg" else None):
            info = self.manager.find_tool("ffmpeg", preference="auto")
        self.assertEqual(info.source, "managed")
        self.assertEqual(info.path, str(managed_ffmpeg.resolve()))
        self.assertEqual(info.companion_path, str(managed_ffprobe.resolve()))

    def test_ffmpeg_rejects_ffprobe_from_different_version(self):
        self._executable("ffmpeg")
        self._executable("ffprobe")
        original_runner = self.manager._run
        def mismatched_runner(args, **kwargs):
            if args[0].endswith("ffmpeg"):
                return FakeCompleted("ffmpeg version 8.0")
            if args[0].endswith("ffprobe"):
                return FakeCompleted("ffprobe version 7.0")
            return original_runner(args, **kwargs)
        self.manager._run = mismatched_runner
        info = self.manager.find_tool("ffmpeg", preference="managed")
        self.assertTrue(info.available)
        self.assertIsNone(info.companion_path)
        with self.assertRaises(MissingToolError):
            FFmpegService(self.manager, preference="managed").require_available()

    def test_invalid_tool_version_output_marks_binary_unavailable(self):
        path = self._executable("ffmpeg")
        self.manager._run = lambda *_args, **_kwargs: FakeCompleted("not an ffmpeg version")
        info = self.manager.find_tool("ffmpeg", preference="managed")
        self.assertEqual(info.path, str(path.resolve()))
        self.assertFalse(info.available)
        self.assertIsNone(info.version)

    def test_system_ffprobe_from_an_unrelated_path_is_not_accepted(self):
        system_dir = self.bin_dir / "system"
        system_dir.mkdir()
        ffmpeg = system_dir / "ffmpeg"
        ffmpeg.write_text("#!/bin/sh\nexit 0\n")
        ffmpeg.chmod(0o755)
        with patch("ahs_mediadl.services.tools_manager.shutil.which",
                   side_effect=lambda name: str(ffmpeg) if name == "ffmpeg" else "/other/bin/ffprobe"):
            info = self.manager.find_tool("ffmpeg", preference="system")
        self.assertTrue(info.available)
        self.assertIsNone(info.companion_path)

    def test_explicit_ffmpeg_source_requires_a_matching_pair(self):
        self._executable("ffmpeg")
        manager = self.manager
        with self.assertRaises(Exception):
            manager.validate_tool_selection("ffmpeg", "managed")
        self._executable("ffprobe")
        selected = manager.validate_tool_selection("ffmpeg", "managed")
        self.assertEqual(selected.source, "managed")
        self.assertTrue(selected.companion_path)

    def test_ffmpeg_service_requires_both_executables(self):
        ffmpeg = self._executable("ffmpeg")
        service = FFmpegService(self.manager, preference="managed")
        with self.assertRaises(MissingToolError):
            service.require_available()
        self._executable("ffprobe")
        self.assertTrue(service.require_available().available)

    def test_js_runtime_detection_prefers_supported_system_runtimes(self):
        versions = {
            "/usr/bin/deno": "deno 2.4.1 (stable, release, x86_64-unknown-linux-gnu)",
            "/usr/bin/node": "v22.3.0",
            "/usr/bin/qjs": "QuickJS version 2025-04-26",
        }
        self.manager._run = lambda args, **_kwargs: FakeCompleted(versions[args[0]])
        with patch(
            "ahs_mediadl.services.tools_manager.shutil.which",
            side_effect=lambda name: {
                "deno": "/usr/bin/deno", "node": "/usr/bin/node", "qjs": "/usr/bin/qjs"
            }.get(name),
        ):
            runtimes = self.manager.find_js_runtimes()
            options = self.manager.js_runtime_options()
        self.assertEqual([item["name"] for item in runtimes], ["deno", "node", "quickjs"])
        self.assertEqual(options["deno"]["path"], "/usr/bin/deno")

    def test_js_runtime_detection_rejects_outdated_versions(self):
        versions = {
            "/usr/bin/deno": "deno 2.2.9",
            "/usr/bin/node": "v20.18.0",
            "/usr/bin/qjs": "QuickJS version 2023-12-08",
        }
        self.manager._run = lambda args, **_kwargs: FakeCompleted(versions[args[0]])
        with patch(
            "ahs_mediadl.services.tools_manager.shutil.which",
            side_effect=lambda name: {
                "deno": "/usr/bin/deno", "node": "/usr/bin/node", "qjs": "/usr/bin/qjs"
            }.get(name),
        ):
            self.assertEqual(self.manager.find_js_runtimes(), ())
            self.assertEqual(self.manager.js_runtime_options(), {})

    def test_ytdlp_ejs_status_reports_matching_companion_version(self):
        class FakeDistribution:
            requires = ["yt-dlp-ejs==0.8.0; extra == 'default'"]

        self.manager.load_ytdlp_module = lambda: object()
        with patch("ahs_mediadl.services.tools_manager.importlib.metadata.version", return_value="0.8.0"), patch(
            "ahs_mediadl.services.tools_manager.importlib.metadata.distribution", return_value=FakeDistribution()
        ):
            self.assertEqual(self.manager.ytdlp_ejs_status(), ("0.8.0", "0.8.0", True))

    def test_ytdlp_ejs_status_marks_outdated_companion_incompatible(self):
        class FakeDistribution:
            requires = ["yt-dlp-ejs==0.8.0; extra == 'default'"]

        self.manager.load_ytdlp_module = lambda: object()
        with patch("ahs_mediadl.services.tools_manager.importlib.metadata.version", return_value="0.7.0"), patch(
            "ahs_mediadl.services.tools_manager.importlib.metadata.distribution", return_value=FakeDistribution()
        ):
            self.assertEqual(self.manager.ytdlp_ejs_status(), ("0.7.0", "0.8.0", False))

    def test_ytdlp_factory_passes_detected_js_runtimes(self):
        class FakeYDLFactoryModule:
            @staticmethod
            def YoutubeDL(options):
                return options

        self.manager.load_ytdlp_module = lambda: FakeYDLFactoryModule
        self.manager.js_runtime_options = lambda: {"deno": {"path": "/usr/bin/deno"}}
        result = self.manager.create_ytdlp_factory()({"quiet": True})
        self.assertEqual(result["js_runtimes"], {"deno": {"path": "/usr/bin/deno"}})
        self.assertTrue(result["quiet"])

    def test_custom_ffmpeg_path_uses_matching_sibling_ffprobe(self):
        ffmpeg = self._executable("custom-ffmpeg")
        ffprobe = self._executable("ffprobe")
        info = self.manager.find_tool("ffmpeg", preference="custom", custom_path=ffmpeg)
        self.assertEqual(info.path, str(ffmpeg.resolve()))
        self.assertEqual(info.companion_path, str(ffprobe.resolve()))
        self.assertTrue(FFmpegService(self.manager, preference="custom", custom_path=str(ffmpeg))
                        .require_available().available)


class YtDlpServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.created = []
        info = {"title": "Test Video", "filepath": str(self.root / "Test Video.mp4"),
                "formats": [], "subtitles": {"en": [{"ext": "srt", "url": "https://sub"}]},
                "automatic_captions": {"ar": [{"ext": "vtt", "url": "https://auto"}]}}

        def factory(options):
            ydl = FakeYDL(options, info)
            self.created.append(ydl)
            return ydl

        self.service = YtDlpService(ydl_factory=factory, ffmpeg_service=FakeFFmpegService())
        self.task = DownloadTask(url="https://example.invalid/video", title="Test Video",
                                 download_dir=str(self.root), subtitles=["en"])

    def tearDown(self):
        self.temp.cleanup()

    def test_scan_returns_info_and_subtitle_metadata(self):
        result = self.service.scan(self.task.url)
        self.assertEqual(result.info["title"], "Test Video")
        self.assertEqual(len(result.subtitle_tracks), 2)
        self.assertTrue(self.created[-1].params["skip_download"])
        self.assertTrue(self.created[-1].params["noplaylist"])

    def test_build_download_options_resumes_and_prevents_overwrite(self):
        options = self.service.build_download_options(
            self.task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertTrue(options["continuedl"])
        self.assertFalse(options["overwrites"])
        self.assertIn("FFmpegMetadata", [item["key"] for item in options["postprocessors"]])
        self.assertEqual(options["ffmpeg_location"], "/fake/bin/ffmpeg")
        self.assertTrue(options["writesubtitles"])

    def test_quick_download_video_uses_optional_maximum_height(self):
        task = DownloadTask(
            url=self.task.url, title="Test Video", download_dir=str(self.root),
            extra_data={"quick_download": True, "max_video_height": 1080},
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertEqual(
            options["format"],
            "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        )

    def test_quick_download_video_uses_selected_quality_or_height_ceiling(self):
        for quality, expected in (
            ("best", "bestvideo+bestaudio/best"),
            ("worst", "worstvideo+bestaudio/worst"),
            (480, "bestvideo[height<=480]+bestaudio/best[height<=480]"),
        ):
            with self.subTest(quality=quality):
                task = DownloadTask(
                    url=self.task.url, title="Test Video", download_dir=str(self.root),
                    extra_data={
                        "quick_download": True,
                        "output_kind": "video",
                        "quick_video_quality": quality,
                    },
                )
                options = self.service.build_download_options(
                    task, progress_hook=lambda _data: None,
                    postprocessor_hook=lambda _data: None,
                )
                self.assertEqual(options["format"], expected)

    def test_quick_download_audio_uses_selected_source_quality(self):
        for quality, expected in (
            ("best", "bestaudio/best"),
            ("worst", "worstaudio/worst"),
        ):
            with self.subTest(quality=quality):
                task = DownloadTask(
                    url=self.task.url, title="Test Audio", download_dir=str(self.root),
                    convert_mp3=True,
                    extra_data={
                        "quick_download": True,
                        "output_kind": "audio",
                        "quick_audio_quality": quality,
                        "audio_format": "flac",
                    },
                )
                options = self.service.build_download_options(
                    task, progress_hook=lambda _data: None,
                    postprocessor_hook=lambda _data: None,
                )
                self.assertEqual(options["format"], expected)
                audio_postprocessors = [
                    item for item in options["postprocessors"]
                    if item.get("key") == "FFmpegExtractAudio"
                ]
                self.assertEqual(audio_postprocessors[0]["preferredcodec"], "flac")

    def test_playlist_quality_choices_build_independent_video_and_audio_selector(self):
        cases = (
            ("best", "best", "bestvideo+bestaudio/best"),
            ("worst", "best", "worstvideo+bestaudio/worst"),
            ("best", "worst", "bestvideo+worstaudio/best"),
            (720, "worst", "bestvideo[height<=720]+worstaudio/best[height<=720]"),
        )
        for video_quality, audio_quality, expected in cases:
            with self.subTest(video_quality=video_quality, audio_quality=audio_quality):
                task = DownloadTask(
                    url=self.task.url, title="Playlist item", download_dir=str(self.root),
                    extra_data={
                        "playlist_item": True,
                        "playlist_video_quality": video_quality,
                        "playlist_audio_quality": audio_quality,
                    },
                )
                options = self.service.build_download_options(
                    task, progress_hook=lambda _data: None,
                    postprocessor_hook=lambda _data: None,
                )
                self.assertEqual(options["format"], expected)

    def test_playlist_quality_choice_skips_pre_download_format_scan(self):
        task = DownloadTask(
            url=self.task.url, title="Playlist item", download_dir=str(self.root),
            extra_data={
                "playlist_item": True,
                "prefer_mp4": True,
                "playlist_video_quality": 480,
                "playlist_audio_quality": "worst",
            },
        )
        self.service.download(
            task,
            should_abort=lambda: False,
            on_progress=lambda _data: None,
            on_processing=lambda _data: None,
            on_paths=lambda *_args, **_kwargs: None,
        )
        self.assertEqual(len(self.created), 1)
        self.assertEqual(
            self.created[0].params["format"],
            "bestvideo[height<=480]+worstaudio/best[height<=480]",
        )
        self.assertEqual(self.created[0].params["format_sort"], ["height", "br", "vext"])

    def test_playlist_quality_choice_is_kept_when_smart_subtitles_scan_runs(self):
        task = DownloadTask(
            url=self.task.url, title="Playlist item", download_dir=str(self.root),
            extra_data={
                "playlist_item": True,
                "playlist_video_quality": "worst",
                "playlist_audio_quality": "best",
                "smart_subtitles": {
                    "enabled": True,
                    "primary_language": "en",
                    "secondary_language": "ar",
                    "allow_any_language": False,
                    "format": "srt",
                    "embed": False,
                },
            },
        )
        self.service.download(
            task,
            should_abort=lambda: False,
            on_progress=lambda _data: None,
            on_processing=lambda _data: None,
            on_paths=lambda *_args, **_kwargs: None,
        )
        self.assertEqual(len(self.created), 2)
        self.assertEqual(
            self.created[-1].params["format"],
            "worstvideo+bestaudio/worst",
        )

    def test_audio_conversion_still_embeds_thumbnail_and_metadata(self):
        task = DownloadTask(
            url=self.task.url, title="Test Audio", download_dir=str(self.root),
            convert_mp3=True,
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        postprocessors = options["postprocessors"]
        keys = [item["key"] for item in postprocessors]
        self.assertEqual(keys, ["FFmpegExtractAudio", "FFmpegMetadata", "EmbedThumbnail"])
        self.assertFalse(postprocessors[-1]["already_have_thumbnail"])
        self.assertTrue(options["writethumbnail"])

    def test_custom_selected_audio_format_is_preserved_when_converting_output(self):
        task = DownloadTask(
            url=self.task.url,
            title="Selected source audio",
            format_str="251",
            convert_mp3=True,
            download_dir=str(self.root),
            extra_data={"output_kind": "audio", "audio_format": "flac"},
        )
        options = self.service.build_download_options(
            task,
            progress_hook=lambda _data: None,
            postprocessor_hook=lambda _data: None,
        )
        self.assertEqual(options["format"], "251")
        audio_postprocessors = [
            item for item in options["postprocessors"]
            if item.get("key") == "FFmpegExtractAudio"
        ]
        self.assertEqual(audio_postprocessors[0]["preferredcodec"], "flac")

    def test_advanced_video_container_remuxes_before_thumbnail_embedding(self):
        task = DownloadTask(
            url=self.task.url, title="Configured Video", download_dir=str(self.root),
            extra_data={
                "output_kind": "video", "video_container": "mkv",
                "embed_thumbnail": True, "embed_metadata": True,
            },
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertEqual(options["merge_output_format"], "mkv")
        self.assertEqual(options["postprocessors"], [
            {"key": "FFmpegVideoRemuxer", "preferedformat": "mkv"},
            {"key": "FFmpegMetadata"},
            {"key": "EmbedThumbnail", "already_have_thumbnail": False},
        ])

    def test_advanced_subtitle_format_and_embedding_are_applied_to_selected_tracks(self):
        task = DownloadTask(
            url=self.task.url, title="Configured Subtitles", download_dir=str(self.root),
            subtitles=["en"],
            extra_data={"subtitle_format": "ass", "embed_subtitles": True},
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertEqual(options["subtitlesformat"], "ass/best")
        self.assertTrue(options["embedsubtitles"])
        self.assertTrue(options["writesubtitles"])

    def test_audio_conversion_does_not_receive_video_remux_even_with_video_kind(self):
        task = DownloadTask(
            url=self.task.url, title="Converted Audio", download_dir=str(self.root),
            convert_mp3=True,
            extra_data={"output_kind": "video", "video_container": "mkv"},
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertNotIn("merge_output_format", options)
        self.assertNotIn("FFmpegVideoRemuxer", [p["key"] for p in options["postprocessors"]])

    def test_audio_output_does_not_receive_video_remux_or_subtitle_embedding(self):
        task = DownloadTask(
            url=self.task.url, title="Configured Audio", download_dir=str(self.root),
            convert_mp3=True, subtitles=["en"],
            extra_data={
                "output_kind": "audio", "video_container": "mkv",
                "subtitle_format": "vtt", "embed_subtitles": True,
            },
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertNotIn("merge_output_format", options)
        self.assertNotIn("FFmpegVideoRemuxer", [p["key"] for p in options["postprocessors"]])
        self.assertFalse(options["embedsubtitles"])
        self.assertEqual(options["subtitlesformat"], "vtt/best")

    def test_saved_task_preferences_control_audio_codec_and_embedding(self):
        task = DownloadTask(
            url=self.task.url,
            title="Configured Audio",
            download_dir=str(self.root),
            convert_mp3=True,
            extra_data={
                "audio_format": "flac",
                "embed_thumbnail": False,
                "embed_metadata": False,
                "retry_attempts": 5,
                "prefer_mp4": False,
            },
        )
        options = self.service.build_download_options(
            task, progress_hook=lambda _data: None, postprocessor_hook=lambda _data: None
        )
        self.assertFalse(options["writethumbnail"])
        self.assertEqual(
            options["postprocessors"],
            [{"key": "FFmpegExtractAudio", "preferredcodec": "flac", "preferredquality": "192"}],
        )

    def test_download_runs_hooks_and_returns_final_path(self):
        events = []
        paths = []
        result = self.service.download(
            self.task,
            should_abort=lambda: False,
            on_progress=events.append,
            on_processing=lambda _data: None,
            on_paths=lambda *items, allowed_directory: paths.extend(items),
        )
        self.assertEqual(result.title, "Test Video")
        self.assertEqual(result.filepath, str(self.root / "Test Video.mp4"))
        self.assertTrue(events)
        self.assertGreaterEqual(len(paths), 2)

    def test_cancelled_hook_raises_control_signal(self):
        service = YtDlpService(
            ydl_factory=self.service._ydl_factory,
            ffmpeg_service=FakeFFmpegService(),
            download_cancelled_factory=lambda msg: RuntimeError(msg),
        )
        abort_checks = {"count": 0}
        def should_abort():
            abort_checks["count"] += 1
            return abort_checks["count"] >= 3
        with self.assertRaises(RuntimeError):
            service.download(
                self.task,
                should_abort=should_abort,
                on_progress=lambda _data: None,
                on_processing=lambda _data: None,
                on_paths=lambda *_args, **_kwargs: None,
            )

    def test_playlist_scan_is_flat_lazy_and_emits_entries_progressively(self):
        info = {
            "_type": "playlist", "id": "PL123", "title": "Course",
            "extractor_key": "YoutubeTab", "playlist_count": 3,
            "entries": [
                {"id": "one", "url": "one", "ie_key": "Youtube", "title": "One"},
                None,
                {"id": "two", "url": "two", "ie_key": "Youtube", "title": "Two"},
            ],
        }
        created = []
        def factory(options):
            instance = FakeYDL(options, info)
            created.append(instance)
            return instance
        service = YtDlpService(ydl_factory=factory, ffmpeg_service=FakeFFmpegService())
        received = []
        result = service.scan(
            "https://www.youtube.com/playlist?list=PL123",
            allow_playlist=True,
            mix_limit=1,
            on_playlist_entry=received.append,
        )
        self.assertTrue(result.is_playlist)
        self.assertFalse(result.is_mix)
        self.assertEqual(result.available_count, 2)
        self.assertEqual(len(received), 2)
        self.assertEqual(created[0].params["extract_flat"], "in_playlist")
        self.assertTrue(created[0].params["lazy_playlist"])
        self.assertFalse(created[0].params["noplaylist"])

    def test_dynamic_mix_scan_applies_only_the_selected_mix_limit(self):
        info = {
            "_type": "playlist", "id": "RDMM", "title": "Mix",
            "extractor_key": "YoutubeTab", "playlist_count": 75,
            "entries": [
                {"id": f"v{i}", "url": f"v{i}", "ie_key": "Youtube", "title": f"Video {i}"}
                for i in range(1, 76)
            ],
        }
        service = YtDlpService(
            ydl_factory=lambda options: FakeYDL(options, info),
            ffmpeg_service=FakeFFmpegService(),
        )
        result = service.scan("https://www.youtube.com/playlist?list=RDMM", allow_playlist=True, mix_limit=25)
        self.assertTrue(result.is_mix)
        self.assertEqual(result.available_count, 25)
        self.assertEqual(result.playlist_count, 75)

    def test_playlist_item_checks_smart_subtitles_and_resolves_quality_at_start(self):
        info = {
            "title": "Episode", "filepath": str(self.root / "Episode.mp4"),
            "formats": [
                {"format_id": "360", "height": 360, "vcodec": "avc1", "acodec": "none", "ext": "mp4"},
                {"format_id": "720", "height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4"},
            ],
            "subtitles": {"ar": [{"ext": "srt", "url": "https://sub/ar"}]},
            "automatic_captions": {
                "en": [{"ext": "vtt", "url": "https://auto/en"}],
                "fr": [{"ext": "vtt", "url": "https://auto/fr?tlang=fr"}],
            },
        }
        created = []
        def factory(options):
            instance = FakeYDL(options, info)
            created.append(instance)
            return instance
        service = YtDlpService(ydl_factory=factory, ffmpeg_service=FakeFFmpegService())
        task = DownloadTask(
            url="https://example.invalid/episode", title="Episode", download_dir=str(self.root),
            extra_data={
                "playlist_item": True,
                "requested_playlist_height": 720,
                "prefer_mp4": True,
                "smart_subtitles": {
                    "enabled": True, "primary_language": "ar", "secondary_language": "en",
                    "allow_any_language": True, "format": "srt", "embed": True,
                },
            },
        )
        result = service.download(
            task,
            should_abort=lambda: False,
            on_progress=lambda _data: None,
            on_processing=lambda _data: None,
            on_paths=lambda *_args, **_kwargs: None,
        )
        self.assertEqual(len(created), 2)
        download_options = created[-1].params
        self.assertEqual(download_options["format"], "720+bestaudio/best")
        self.assertEqual(download_options["subtitleslangs"], ["ar"])
        self.assertTrue(download_options["writesubtitles"])
        self.assertFalse(download_options["writeautomaticsub"])
        self.assertTrue(download_options["embedsubtitles"])
        self.assertNotIn("fr", download_options["subtitleslangs"])
        self.assertIn("ar", result.subtitle_status)
        self.assertNotIn("en", result.subtitle_status)

    def test_playlist_best_quality_prefers_mp4_without_reencoding(self):
        info = {
            "title": "MP4 preferred", "filepath": str(self.root / "MP4 preferred.mp4"),
            "formats": [
                {"format_id": "720-webm", "height": 720, "vcodec": "vp9", "acodec": "none", "ext": "webm", "tbr": 3000},
                {"format_id": "720-mp4", "height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "tbr": 3000},
            ],
        }
        created = []
        def factory(options):
            instance = FakeYDL(options, info)
            created.append(instance)
            return instance
        service = YtDlpService(ydl_factory=factory, ffmpeg_service=FakeFFmpegService())
        task = DownloadTask(
            url="https://example.invalid/video", title="MP4 preferred", download_dir=str(self.root),
            extra_data={"playlist_item": True, "prefer_mp4": True},
        )
        service.download(
            task, should_abort=lambda: False, on_progress=lambda _data: None,
            on_processing=lambda _data: None, on_paths=lambda *_args, **_kwargs: None,
        )
        self.assertEqual(len(created), 2)
        self.assertEqual(created[-1].params["format"], "720-mp4+bestaudio/best")

    def test_quick_playlist_item_does_not_run_per_video_subtitle_scan(self):
        created = []
        info = {"title": "Quick", "filepath": str(self.root / "Quick.mp4"), "formats": []}
        def factory(options):
            instance = FakeYDL(options, info)
            created.append(instance)
            return instance
        service = YtDlpService(ydl_factory=factory, ffmpeg_service=FakeFFmpegService())
        task = DownloadTask(
            url="https://example.invalid/quick", title="Quick", download_dir=str(self.root),
            extra_data={
                "playlist_item": True,
                "quick_download": True,
                "smart_subtitles": {"enabled": True, "primary_language": "ar", "secondary_language": "en"},
            },
        )
        service.download(
            task,
            should_abort=lambda: False,
            on_progress=lambda _data: None,
            on_processing=lambda _data: None,
            on_paths=lambda *_args, **_kwargs: None,
        )
        self.assertEqual(len(created), 1)
        self.assertNotIn("subtitleslangs", created[0].params)

    def test_invalid_url_is_rejected_before_yt_dlp(self):
        with self.assertRaises(ValueError):
            self.service.scan(" ")


def main():
    unittest.main()


if __name__ == "__main__":
    main()
