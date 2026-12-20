import unittest
from unittest.mock import Mock, patch

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.yt_dlp_workers import InspectWorker, SingleInspectRunnable

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class _SettingsStub:
    def get(self, _key, default=None):
        return default


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required")
class TestSingleInspectRunnableCancellation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_runnable_forwards_cancel_check_to_ytdlp_service(self):
        callback = Mock()
        cancel_check = Mock(return_value=False)
        info = {"id": "video-1", "title": "Example", "duration": 42}
        settings = _SettingsStub()

        with patch("gui.workers.yt_dlp_workers.run_ytdlp_json", return_value=info) as run_json:
            runnable = SingleInspectRunnable(
                3, "dl: https://example.test/video", callback, cancel_check, settings=settings
            )
            runnable.run()

        run_json.assert_called_once_with(
            ["--flat-playlist", "https://example.test/video"],
            cancel_check=cancel_check,
            settings=settings,
        )
        callback.assert_called_once_with(3, "video-1", "Example", "https://example.test/video", 42)

    def test_pre_cancelled_runnable_does_not_start_ytdlp(self):
        callback = Mock()
        with patch("gui.workers.yt_dlp_workers.run_ytdlp_json") as run_json:
            runnable = SingleInspectRunnable(
                0, "https://example.test/video", callback, lambda: True, settings=_SettingsStub()
            )
            runnable.run()

        run_json.assert_not_called()
        callback.assert_not_called()

    def test_cancelled_ytdlp_error_does_not_report_url_failure(self):
        callback = Mock()
        state = {"cancelled": False}

        def cancel_during_inspection(*_args, **_kwargs):
            state["cancelled"] = True
            raise Exception("CANCELLED")

        with patch(
            "gui.workers.yt_dlp_workers.run_ytdlp_json",
            side_effect=cancel_during_inspection,
        ):
            runnable = SingleInspectRunnable(
                1,
                "https://example.test/video",
                callback,
                lambda: state["cancelled"],
                settings=_SettingsStub(),
            )
            runnable.run()

        callback.assert_not_called()

    def test_regular_inspection_error_keeps_failure_callback(self):
        callback = Mock()
        with patch(
            "gui.workers.yt_dlp_workers.run_ytdlp_json",
            side_effect=RuntimeError("network error"),
        ):
            runnable = SingleInspectRunnable(
                2, "https://example.test/video", callback, lambda: False, settings=_SettingsStub()
            )
            runnable.run()

        callback.assert_called_once_with(
            2,
            None,
            "https://example.test/video",
            "https://example.test/video",
            None,
        )


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required")
class TestInspectWorkerBatchCancellation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_batch_worker_propagates_cancellation_to_runnables(self):
        worker = InspectWorker(
            [
                "https://example.test/one",
                "https://example.test/two",
            ],
            settings=_SettingsStub(),
        )
        emitted = []
        worker.playlist_signal.connect(lambda *args: emitted.append(args))
        pool_instances = []

        class CancellingThreadPool:
            def __init__(self):
                self.runnables = []
                pool_instances.append(self)

            def setMaxThreadCount(self, _count):
                pass

            def start(self, runnable):
                self.runnables.append(runnable)

            def waitForDone(self):
                worker.cancel()
                for runnable in self.runnables:
                    runnable.run()

        with (
            patch("gui.workers.yt_dlp_workers.QThreadPool", CancellingThreadPool),
            patch("gui.workers.yt_dlp_workers.run_ytdlp_json") as run_json,
        ):
            worker.run()

        self.assertEqual(len(pool_instances), 1)
        self.assertEqual(len(pool_instances[0].runnables), 2)
        run_json.assert_not_called()
        self.assertEqual(emitted, [])


if __name__ == "__main__":
    unittest.main()
