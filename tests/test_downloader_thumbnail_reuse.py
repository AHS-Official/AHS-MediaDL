"""Regression tests for reusing thumbnail metadata during downloads."""

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.download_worker import DownloadWorker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, size=-1):
        if size < 0:
            data, self.data = self.data, b""
            return data

        data, self.data = self.data[:size], self.data[size:]
        return data


class _SettingsStub:
    def get(self, _key, default=None):
        return default


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for DownloadWorker thumbnail tests")
class TestDownloadWorkerThumbnailReuse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_worker(self, thumbnail_url=None):
        worker = DownloadWorker(
            "https://www.youtube.com/watch?v=video123",
            "best",
            "/tmp/video.mp4",
            thumbnail_url=thumbnail_url,
            settings=_SettingsStub(),
        )
        worker.needs_thumbnail = True
        worker._run_download_process = Mock()
        worker._finalize_download = Mock()
        return worker

    def test_known_thumbnail_url_skips_extra_ytdlp_extraction(self):
        worker = self._make_worker("https://img.example.test/video.jpg")
        received = []
        worker.thumb_loaded_signal.connect(received.append)

        with (
            patch("gui.workers.download_worker.run_ytdlp_json") as extract,
            patch(
                "gui.workers.download_worker.urllib.request.urlopen",
                return_value=FakeResponse(b"thumbnail-bytes"),
            ) as open_url,
        ):
            worker._execute_download([], "Video")

        extract.assert_not_called()
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://img.example.test/video.jpg")
        self.assertEqual(received, [b"thumbnail-bytes"])

    def test_missing_thumbnail_url_keeps_legacy_metadata_fallback(self):
        worker = self._make_worker()
        received = []
        worker.thumb_loaded_signal.connect(received.append)

        with (
            patch(
                "gui.workers.download_worker.run_ytdlp_json",
                return_value={"thumbnail": "https://img.example.test/fallback.jpg"},
            ) as extract,
            patch(
                "gui.workers.download_worker.urllib.request.urlopen",
                return_value=FakeResponse(b"fallback-bytes"),
            ) as open_url,
        ):
            worker._execute_download([], "Video")

        extract.assert_called_once()
        args, kwargs = extract.call_args
        self.assertEqual(args, (["--flat-playlist", worker.url],))
        self.assertIs(kwargs["settings"], worker.settings)
        self.assertTrue(callable(kwargs["cancel_check"]))
        self.assertFalse(kwargs["cancel_check"]())
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://img.example.test/fallback.jpg")
        self.assertEqual(received, [b"fallback-bytes"])

    def test_protocol_relative_thumbnail_url_is_normalized_without_extraction(self):
        worker = self._make_worker("//img.example.test/video.jpg")

        with (
            patch("gui.workers.download_worker.run_ytdlp_json") as extract,
            patch(
                "gui.workers.download_worker.urllib.request.urlopen",
                return_value=FakeResponse(b"thumbnail-bytes"),
            ) as open_url,
        ):
            worker._execute_download([], "Video")

        extract.assert_not_called()
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://img.example.test/video.jpg")

    def test_worker_receives_known_thumbnail_url_from_factory(self):
        from unittest.mock import MagicMock

        from gui.controllers.download_controller import DownloadController

        card = MagicMock()
        app = MagicMock()
        settings = _SettingsStub()
        app.settings_manager = settings
        thumbnail_url = "https://img.example.test/from-metadata.jpg"

        with (
            patch("gui.components.cards.DownloadCard", return_value=card),
            patch("gui.workers.download_worker.DownloadWorker") as worker_factory,
        ):
            DownloadController(app).create_download_card(
                url="https://example.test/video",
                title="Video",
                format_code="best",
                save_path="/tmp/video.mp4",
                thumbnail_url=thumbnail_url,
            )

        self.assertEqual(card.thumbnail_url, thumbnail_url)
        self.assertEqual(worker_factory.call_args.kwargs["thumbnail_url"], thumbnail_url)
        self.assertIs(worker_factory.call_args.kwargs["settings"], settings)


if __name__ == "__main__":
    unittest.main()
