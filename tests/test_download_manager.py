import unittest
from unittest.mock import MagicMock

try:
    from PyQt6.QtCore import QCoreApplication
    from managers.download_manager import DownloadManager
    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is required for DownloadManager")
class TestDownloadManager(unittest.TestCase):

    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.mock_settings = MagicMock()
        self.mock_settings.get.return_value = "3"
        self.mock_network = MagicMock()

        self.dm = DownloadManager(self.mock_settings, self.mock_network)

    def test_max_concurrent_custom(self):
        self.mock_settings.get.side_effect = lambda key, default=None: {
            "concurrent_type": "custom",
            "custom_concurrent_value": 5,
        }.get(key, default)

        self.dm.update_max_concurrent()
        self.assertEqual(self.dm.max_concurrent, 5)

    def test_add_worker_increments_duplicate_paths(self):
        worker1 = MagicMock()
        worker1.save_path = "/tmp/video.mp4"
        self.dm.add_worker(worker1, start_immediately=False)

        worker2 = MagicMock()
        worker2.save_path = "/tmp/video.mp4"
        self.dm.add_worker(worker2, start_immediately=False)

        self.assertEqual(worker1.save_path, "/tmp/video.mp4")
        self.assertEqual(worker2.save_path, "/tmp/video_1.mp4")
        self.assertEqual(len(self.dm.waiting_workers), 2)

    def test_is_path_active(self):
        worker = MagicMock()
        worker.save_path = "/tmp/song.mp3"
        self.dm.add_worker(worker, start_immediately=False)

        self.assertTrue(self.dm.is_path_active("/tmp/song.mp3"))
        self.assertFalse(self.dm.is_path_active("/tmp/other.mp3"))


if __name__ == "__main__":
    unittest.main()

