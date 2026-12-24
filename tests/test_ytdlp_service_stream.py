"""Tests for line-oriented yt-dlp metadata extraction."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from services.yt_dlp_service import run_ytdlp_json_stream

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.yt_dlp_workers import InspectWorker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class _SettingsStub:
    def __init__(self, **values):
        self.values = values

    def get(self, key, default=None):
        return self.values.get(key, default)


class TestYtDlpJsonStream(unittest.TestCase):
    def _run_python_script(self, script, on_item, cancel_check=None):
        with (
            patch(
                "services.yt_dlp_service.BinaryManager.get_binary_path", return_value=sys.executable
            ),
            patch("services.yt_dlp_service.get_ytdlp_cli_args", return_value=[]),
        ):
            return run_ytdlp_json_stream(
                ["-c", script],
                on_item,
                cancel_check=cancel_check,
                settings=_SettingsStub(),
            )

    def test_emits_json_records_in_order_while_process_is_running(self):
        script = (
            "import json, time; "
            "print(json.dumps({'id': 'first'}), flush=True); "
            "time.sleep(1.0); "
            "print(json.dumps({'id': 'second'}), flush=True)"
        )
        items = []
        process_refs = []
        real_popen = subprocess.Popen

        def tracked_popen(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            process_refs.append(process)
            return process

        def on_item(item):
            items.append(item)
            if item["id"] == "first":
                self.assertIsNone(process_refs[0].poll())

        with patch("services.yt_dlp_service.subprocess.Popen", side_effect=tracked_popen) as popen:
            count = self._run_python_script(script, on_item)

        self.assertEqual(count, 2)
        self.assertEqual([item["id"] for item in items], ["first", "second"])
        command = popen.call_args.args[0]
        self.assertEqual(command[-1], "--dump-json")
        self.assertNotIn("--dump-single-json", command)
        if os.name == "posix":
            self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_reports_nonzero_exit_with_stderr_text(self):
        script = "import sys; sys.stderr.write('test extraction failure'); sys.exit(7)"
        with self.assertRaisesRegex(Exception, "test extraction failure"):
            self._run_python_script(script, lambda _item: None)

    def test_rejects_malformed_json_output(self):
        with self.assertRaisesRegex(Exception, "Failed to parse yt-dlp JSON output line 1"):
            self._run_python_script("print('not-json')", lambda _item: None)

    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_cancellation_stops_streaming_process(self):
        script = "import time; time.sleep(30)"
        cancel_at = time.monotonic() + 0.25
        with self.assertRaisesRegex(Exception, "CANCELLED"):
            self._run_python_script(
                script,
                lambda _item: None,
                cancel_check=lambda: time.monotonic() >= cancel_at,
            )

    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_cancellation_kills_child_after_stream_leader_exits(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            marker_path = os.path.join(temp_dir, "child-survived.txt")
            child_script = (
                "import pathlib, time; "
                "time.sleep(0.8); "
                f"pathlib.Path({marker_path!r}).write_text('survived')"
            )
            parent_script = (
                "import json, subprocess, sys; "
                f"subprocess.Popen([sys.executable, '-c', {child_script!r}]); "
                "print(json.dumps({'ready': True}), flush=True)"
            )
            process_refs = []
            real_popen = subprocess.Popen

            def tracked_popen(*args, **kwargs):
                process = real_popen(*args, **kwargs)
                process_refs.append(process)
                return process

            cancel_requested = []

            def on_item(_item):
                deadline = time.monotonic() + 2.0
                while process_refs[0].poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertIsNotNone(process_refs[0].poll())
                cancel_requested.append(True)

            with (
                patch(
                    "services.yt_dlp_service.BinaryManager.get_binary_path",
                    return_value=sys.executable,
                ),
                patch("services.yt_dlp_service.get_ytdlp_cli_args", return_value=[]),
                patch("services.yt_dlp_service.subprocess.Popen", side_effect=tracked_popen),
                self.assertRaisesRegex(Exception, "CANCELLED"),
            ):
                run_ytdlp_json_stream(
                    ["-c", parent_script],
                    on_item,
                    cancel_check=lambda: bool(cancel_requested),
                    settings=_SettingsStub(),
                )

            time.sleep(1.0)
            self.assertFalse(
                os.path.exists(marker_path), "child process survived group cancellation"
            )


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for InspectWorker tests")
class TestInspectWorkerStreaming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _run_worker(self, worker, streamed_items, show_thumbnails=False, fallback=None):
        stream = patch("gui.workers.yt_dlp_workers.run_ytdlp_json_stream")
        legacy = patch("gui.workers.yt_dlp_workers.run_ytdlp_json", return_value=fallback)
        stream_mock = stream.start()
        legacy_mock = legacy.start()
        worker.settings = _SettingsStub(show_thumbnails=show_thumbnails, mix_playlist_limit=50)

        def emit_records(_args, callback, cancel_check=None, *, settings):
            for item in streamed_items:
                callback(item)
            return len(streamed_items)

        stream_mock.side_effect = emit_records
        try:
            worker.run()
        finally:
            stream.stop()
            legacy.stop()
        return stream_mock, legacy_mock

    def test_playlist_metadata_is_compacted_and_order_preserved(self):
        worker = InspectWorker(
            "https://example.test/playlist",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        emitted = []
        worker.playlist_signal.connect(lambda *args: emitted.append(args))
        records = [
            {
                "id": "one",
                "title": "First video",
                "playlist_title": "Example playlist",
                "playlist_id": "list-id",
                "playlist_index": 1,
                "ie_key": "Youtube",
                "url": "one",
                "playlist_uploader": "Playlist owner",
                "thumbnail": "https://img.example/one.jpg",
                "duration": 12,
            },
            {
                "id": "private",
                "title": "[Private video]",
                "playlist_title": "Example playlist",
                "playlist_index": 2,
            },
            {
                "id": "live",
                "title": "Live item",
                "playlist_title": "Example playlist",
                "playlist_index": 3,
                "live_status": "is_live",
            },
            {
                "id": "four",
                "title": "Fourth video",
                "ie_key": "Vimeo",
                "playlist_title": "Example playlist",
                "playlist_index": 4,
                "url": "https://video.example/four",
                "uploader": "Video creator",
                "view_count": 123,
                "release_date": "20260101",
            },
            {
                "id": "opaque",
                "title": "Unresolvable item",
                "ie_key": "UnknownExtractor",
                "url": "opaque-id",
                "playlist_title": "Example playlist",
                "playlist_index": 5,
            },
        ]

        stream_mock, legacy_mock = self._run_worker(worker, records)

        self.assertEqual(len(emitted), 1)
        title, image_data, entries = emitted[0]
        self.assertEqual(title, "Example playlist")
        self.assertEqual(image_data, b"")
        self.assertEqual([entry["id"] for entry in entries], ["one", "four"])
        self.assertEqual(entries[0]["url"], "https://www.youtube.com/watch?v=one")
        self.assertEqual(entries[1]["url"], "https://video.example/four")
        self.assertEqual(entries[0]["uploader"], "Playlist owner")
        self.assertEqual(entries[1]["uploader"], "Video creator")
        self.assertEqual(entries[1]["upload_date"], "20260101")
        stream_mock.assert_called_once()
        stream_args = stream_mock.call_args.args[0]
        self.assertIn("--lazy-playlist", stream_args)
        legacy_mock.assert_not_called()

    def test_auto_playlist_limit_is_preserved_with_lazy_extraction(self):
        worker = InspectWorker(
            "https://www.youtube.com/watch?v=seed&%6cist=%52%44example",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        emitted = []
        worker.playlist_signal.connect(lambda *args: emitted.append(args))
        records = [
            {
                "id": "one",
                "title": "First video",
                "playlist_title": "Mix playlist",
                "playlist_id": "RDexample",
                "playlist_index": 1,
                "ie_key": "Youtube",
                "url": "one",
            }
        ]

        stream_mock, legacy_mock = self._run_worker(worker, records)

        self.assertEqual(len(emitted), 1)
        stream_args = stream_mock.call_args.args[0]
        self.assertIn("--lazy-playlist", stream_args)
        self.assertIn("--playlist-end", stream_args)
        limit_index = stream_args.index("--playlist-end")
        self.assertEqual(stream_args[limit_index + 1], "50")
        legacy_mock.assert_not_called()


    def test_empty_stream_playlist_fallback_resolves_each_extractor_url(self):
        worker = InspectWorker(
            "https://example.test/mixed-playlist",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        emitted = []
        worker.playlist_signal.connect(lambda *args: emitted.append(args))
        fallback = {
            "title": "Mixed playlist",
            "entries": [
                {
                    "id": "youtube123",
                    "title": "YouTube item",
                    "ie_key": "Youtube",
                    "url": "youtube123",
                },
                {
                    "id": "vimeo123",
                    "title": "Vimeo item",
                    "ie_key": "Vimeo",
                    "url": "https://vimeo.com/123",
                },
                {
                    "id": "opaque123",
                    "title": "Unknown item",
                    "ie_key": "UnknownExtractor",
                    "url": "opaque123",
                },
            ],
        }

        stream_mock, legacy_mock = self._run_worker(worker, [], fallback=fallback)

        self.assertEqual(len(emitted), 1)
        entries = emitted[0][2]
        self.assertEqual(
            [entry["url"] for entry in entries],
            [
                "https://www.youtube.com/watch?v=youtube123",
                "https://vimeo.com/123",
            ],
        )
        self.assertEqual([entry["id"] for entry in entries], ["youtube123", "vimeo123"])
        stream_mock.assert_called_once()
        legacy_mock.assert_called_once()

    def test_single_video_still_uses_full_metadata_record(self):
        worker = InspectWorker(
            "https://example.test/video",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        emitted = []
        worker.result_signal.connect(lambda *args: emitted.append(args))
        item = {
            "id": "video-id",
            "title": "Single video",
            "duration": 90,
            "formats": [
                {"height": 1080, "vcodec": "h264", "filesize": 1000},
                {
                    "vcodec": "none",
                    "acodec": "mp4a",
                    "abr": 128,
                    "ext": "m4a",
                    "format_id": "140",
                    "filesize": 100,
                },
            ],
            "uploader": "Creator",
            "view_count": 456,
            "upload_date": "20260202",
        }

        stream_mock, legacy_mock = self._run_worker(worker, [item])

        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0], "Single video")
        self.assertEqual(emitted[0][1], 90)
        self.assertEqual(emitted[0][5]["uploader"], "Creator")
        stream_mock.assert_called_once()
        legacy_mock.assert_not_called()

    def test_streaming_inspection_retries_without_duplicate_partial_metadata(self):
        worker = InspectWorker(
            "https://example.test/video",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        emitted = []
        worker.result_signal.connect(lambda *args: emitted.append(args))
        attempts = []

        def fail_once_then_succeed(_args, callback, cancel_check=None, *, settings):
            attempts.append(True)
            if len(attempts) == 1:
                callback({"id": "partial", "title": "Partial result"})
                raise RuntimeError("HTTP Error 503: Service Unavailable")

            callback(
                {
                    "id": "recovered",
                    "title": "Recovered result",
                    "duration": 42,
                    "formats": [
                        {
                            "format_id": "18",
                            "height": 720,
                            "vcodec": "avc1",
                            "acodec": "mp4a",
                        }
                    ],
                }
            )
            return 1

        with (
            patch(
                "gui.workers.yt_dlp_workers.run_ytdlp_json_stream",
                side_effect=fail_once_then_succeed,
            ) as stream,
            patch("services.yt_dlp_service.time.sleep"),
        ):
            worker.run()

        self.assertEqual(stream.call_count, 2)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0], "Recovered result")
        self.assertEqual(emitted[0][1], 42)

    def test_final_inspection_failure_is_logged_and_reported(self):
        worker = InspectWorker(
            "https://example.test/video",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        errors = []
        worker.error_signal.connect(errors.append)

        with (
            patch(
                "gui.workers.yt_dlp_workers.run_ytdlp_json_stream",
                side_effect=RuntimeError("HTTP Error 503: Service Unavailable"),
            ) as stream,
            patch("services.yt_dlp_service.time.sleep"),
            self.assertLogs("AHS-MediaDL", level="ERROR") as captured,
        ):
            worker.run()

        self.assertEqual(stream.call_count, 3)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].endswith("HTTP Error 503: Service Unavailable"))
        self.assertEqual(len(captured.records), 1)
        self.assertIsNotNone(captured.records[0].exc_info)

    def test_empty_playlist_uses_legacy_empty_result_fallback(self):
        worker = InspectWorker(
            "https://example.test/empty-playlist",
            settings=_SettingsStub(show_thumbnails=False, mix_playlist_limit=50),
        )
        emitted = []
        worker.playlist_signal.connect(lambda *args: emitted.append(args))

        stream_mock, legacy_mock = self._run_worker(
            worker,
            [],
            fallback={"title": "Empty playlist", "entries": [], "thumbnail": None},
        )

        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0], "Empty playlist")
        self.assertEqual(emitted[0][2], [])
        stream_mock.assert_called_once()
        legacy_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
