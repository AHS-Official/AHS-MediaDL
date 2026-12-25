import unittest
from unittest.mock import patch

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.yt_dlp_workers import InspectWorker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class _SettingsStub:
    def get(self, _key, default=None):
        return default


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
