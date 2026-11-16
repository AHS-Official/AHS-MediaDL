import unittest
from unittest.mock import Mock

try:
    from PyQt6.QtWidgets import QApplication

    from gui.workers.download_worker import DownloadWorker

    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


class _SettingsStub:
    def get(self, _key, default=None):
        return default


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is required for DownloadWorker")
class TestDownloadWorkerShutdown(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.worker = DownloadWorker(
            "https://example.test/video",
            "best",
            "/tmp/ahs-shutdown-test.mp4",
            settings=_SettingsStub(),
        )
        self.worker.cleanup_files = Mock()

    def test_regular_user_cancel_keeps_cleanup_behavior(self):
        self.worker.cancel()
        self.worker._cleanup_after_cancellation()
        self.worker.cleanup_files.assert_called_once_with()

    def test_shutdown_cancel_preserves_partial_files(self):
        self.worker.cancel(preserve_partial_files=True)
        self.worker._cleanup_after_cancellation()
        self.worker.cleanup_files.assert_not_called()

    def test_preservation_flag_cannot_be_cleared_by_later_cancel(self):
        self.worker.cancel(preserve_partial_files=True)
        self.worker.cancel()
        self.worker._cleanup_after_cancellation()
        self.worker.cleanup_files.assert_not_called()


if __name__ == "__main__":
    unittest.main()
