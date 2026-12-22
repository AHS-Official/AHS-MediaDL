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

    def test_single_inspection_retries_transient_network_failure(self):
        callback = Mock()
        settings = _SettingsStub()
        info = {"id": "recovered", "title": "Recovered video", "duration": 42}

        with (
            patch(
                "gui.workers.yt_dlp_workers.run_ytdlp_json",
                side_effect=[
                    RuntimeError("HTTP Error 503: Service Unavailable"),
                    info,
                ],
            ) as run_json,
            patch("services.yt_dlp_service.time.sleep"),
        ):
            runnable = SingleInspectRunnable(
                4,
                "https://example.test/video",
                callback,
                lambda: False,
                settings=settings,
            )
            runnable.run()

        self.assertEqual(run_json.call_count, 2)
        callback.assert_called_once_with(
            4,
            "recovered",
            "Recovered video",
            "https://example.test/video",
            42,
        )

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

    def test_batch_worker_stops_results_when_cancelled_during_scan(self):
        worker = InspectWorker(
            [
                "https://example.test/one",
                "https://example.test/two",
            ],
            settings=_SettingsStub(),
        )
        emitted = []

        worker.playlist_signal.connect(lambda *args: emitted.append(args))

        def cancel_during_scan(_service, urls, *, cancel_check):
            self.assertEqual(
                tuple(urls),
                (
                    "https://example.test/one",
                    "https://example.test/two",
                ),
            )
            self.assertFalse(cancel_check())
            worker.cancel()
            return ()

        with patch(
            "services.multi_url_service.MultiURLScanService.scan_many",
            autospec=True,
            side_effect=cancel_during_scan,
        ) as scan_many:
            worker.run()

        scan_many.assert_called_once()
        self.assertTrue(scan_many.call_args.kwargs["cancel_check"]())
        self.assertEqual(emitted, [])


if __name__ == "__main__":
    unittest.main()
