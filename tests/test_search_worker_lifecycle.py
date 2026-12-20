"""Lifecycle and filtering tests for the background SearchWorker."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.yt_dlp_workers import SearchWorker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class _SettingsStub:
    def get(self, _key, default=None):
        return default


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for SearchWorker lifecycle tests")
class TestSearchWorkerLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_search_filters_unavailable_videos_and_interleaves_playlists(self):
        worker = SearchWorker(
            "cats & dogs", video_offset=4, playlist_offset=5, settings=_SettingsStub()
        )
        results = []
        worker.results_signal.connect(results.append)
        video_info = {
            "entries": [
                {
                    "id": "video-1",
                    "title": "First video",
                    "duration": 90,
                    "thumbnails": [{"url": "https://img.test/video-1.jpg"}],
                    "channel": "Video channel",
                },
                None,
                {"id": "private", "title": "[private video]", "duration": 90},
                {"id": "live", "title": "Live video", "duration": 90, "is_live": True},
                {
                    "id": "upcoming",
                    "title": "Upcoming video",
                    "duration": 90,
                    "live_status": "is_upcoming",
                },
                {"id": "unknown", "title": "Unknown duration", "duration": None},
                {"id": "empty", "title": "", "duration": 90},
                {
                    "id": "video-2",
                    "title": "Second video",
                    "duration": 120,
                    "url": "https://video.test/2",
                },
            ]
        }
        playlist_info = {
            "entries": [
                {
                    "id": "playlist-1",
                    "title": "First playlist",
                    "video_count": 8,
                    "thumbnails": [{"url": "https://img.test/playlist.jpg"}],
                    "channel": "Playlist channel",
                },
                {"id": "empty-playlist", "title": ""},
            ]
        }

        with patch(
            "gui.workers.yt_dlp_workers.run_ytdlp_json",
            side_effect=[video_info, playlist_info],
        ) as run_json:
            worker.run()

        self.assertEqual(len(results), 1)
        merged = results[0]
        self.assertEqual(
            [(item["id"], item["is_playlist"]) for item in merged],
            [("video-1", False), ("video-2", False), ("playlist-1", True)],
        )
        self.assertEqual(merged[0]["url"], "https://www.youtube.com/watch?v=video-1")
        self.assertEqual(merged[0]["thumbnail"], "https://img.test/video-1.jpg")
        self.assertEqual(merged[0]["uploader"], "Video channel")
        self.assertEqual(merged[2]["url"], "https://www.youtube.com/playlist?list=playlist-1")
        self.assertEqual(merged[2]["view_count"], 8)

        calls = run_json.call_args_list
        self.assertEqual(
            calls[0].args[0],
            ["--flat-playlist", "--playlist-items", "4:13", "ytsearch500:cats & dogs"],
        )
        self.assertEqual(calls[1].args[0][2], "5:9")
        self.assertIn("search_query=cats+%26+dogs", calls[1].args[0][3])

    def test_cancel_before_run_does_not_start_metadata_extraction(self):
        worker = SearchWorker("query", settings=_SettingsStub())
        results = []
        errors = []
        worker.results_signal.connect(results.append)
        worker.error_signal.connect(errors.append)
        worker.cancel()

        with patch("gui.workers.yt_dlp_workers.run_ytdlp_json") as run_json:
            worker.run()

        run_json.assert_not_called()
        self.assertEqual(results, [])
        self.assertEqual(errors, [])

    def test_cancellation_after_video_search_skips_playlist_search_and_emission(self):
        worker = SearchWorker("query", settings=_SettingsStub())
        results = []
        worker.results_signal.connect(results.append)

        def cancel_after_first_request(_args, *, cancel_check, settings):
            worker.cancel()
            return {"entries": [{"id": "video", "title": "Video", "duration": 60}]}

        with patch(
            "gui.workers.yt_dlp_workers.run_ytdlp_json",
            side_effect=cancel_after_first_request,
        ) as run_json:
            worker.run()

        run_json.assert_called_once()
        self.assertEqual(results, [])

    def test_search_errors_are_emitted_when_worker_is_not_cancelled(self):
        worker = SearchWorker("query", settings=_SettingsStub())
        errors = []
        worker.error_signal.connect(errors.append)

        with patch(
            "gui.workers.yt_dlp_workers.run_ytdlp_json",
            side_effect=RuntimeError("search backend unavailable"),
        ):
            worker.run()

        self.assertEqual(errors, ["search backend unavailable"])

    def test_error_after_cancellation_is_not_reported_to_the_ui(self):
        worker = SearchWorker("query", settings=_SettingsStub())
        errors = []
        worker.error_signal.connect(errors.append)

        def cancel_then_fail(*_args, **_kwargs):
            worker.cancel()
            raise RuntimeError("expected shutdown")

        with patch("gui.workers.yt_dlp_workers.run_ytdlp_json", side_effect=cancel_then_fail):
            worker.run()

        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
