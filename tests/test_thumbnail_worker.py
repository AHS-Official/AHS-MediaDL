"""Tests for the isolated playlist thumbnail runnable."""

import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.thumbnail_worker import ThumbnailRunnable

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for thumbnail runnable tests")
class TestThumbnailRunnable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_download_emits_image_and_completion_signals(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"image-data"
        loaded = []
        finished = []
        runnable = ThumbnailRunnable(7, "https://cdn.example.test/thumb.jpg")
        runnable.signals.thumb_loaded.connect(lambda index, data: loaded.append((index, data)))
        runnable.signals.thumb_finished.connect(finished.append)

        with patch(
            "gui.workers.thumbnail_worker.urllib.request.urlopen",
            return_value=response,
        ) as urlopen:
            runnable.run()

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://cdn.example.test/thumb.jpg")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 10)
        self.assertEqual(loaded, [(7, b"image-data")])
        self.assertEqual(finished, [7])

    def test_protocol_relative_and_video_id_thumbnail_inputs_are_preserved(self):
        cases = (
            ("//cdn.example.test/thumb.jpg", "https://cdn.example.test/thumb.jpg"),
            ("video-123", "https://img.youtube.com/vi/video-123/hqdefault.jpg"),
        )
        for thumbnail_value, expected_url in cases:
            with self.subTest(thumbnail_value=thumbnail_value):
                response = MagicMock()
                response.__enter__.return_value = response
                response.read.return_value = b"image-data"
                runnable = ThumbnailRunnable(2, thumbnail_value)
                with patch(
                    "gui.workers.thumbnail_worker.urllib.request.urlopen",
                    return_value=response,
                ) as urlopen:
                    runnable.run()
                self.assertEqual(urlopen.call_args.args[0].full_url, expected_url)

    def test_empty_value_skips_network_and_still_emits_completion(self):
        finished = []
        runnable = ThumbnailRunnable(3, "")
        runnable.signals.thumb_finished.connect(finished.append)

        with patch("gui.workers.thumbnail_worker.urllib.request.urlopen") as urlopen:
            runnable.run()

        urlopen.assert_not_called()
        self.assertEqual(finished, [3])

    def test_network_error_emits_completion_without_an_image(self):
        loaded = []
        finished = []
        runnable = ThumbnailRunnable(5, "https://cdn.example.test/broken.jpg")
        runnable.signals.thumb_loaded.connect(lambda *args: loaded.append(args))
        runnable.signals.thumb_finished.connect(finished.append)

        with patch(
            "gui.workers.thumbnail_worker.urllib.request.urlopen",
            side_effect=OSError("network unavailable"),
        ):
            runnable.run()

        self.assertEqual(loaded, [])
        self.assertEqual(finished, [5])


if __name__ == "__main__":
    unittest.main()
