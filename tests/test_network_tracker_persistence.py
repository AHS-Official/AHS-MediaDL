import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    from PyQt6.QtWidgets import QApplication
    from managers.network_manager import NetworkTracker
    from gui.main_window import VideoDownloader
    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is required for network tracker persistence tests")
class TestNetworkTrackerPersistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        previous = NetworkTracker._instance
        if previous is not None:
            try:
                previous.save_timer.stop()
            except RuntimeError:
                pass

        NetworkTracker._instance = None
        NetworkTracker._initialized = False
        self.settings = Mock()
        self.settings.get.return_value = 4096
        self.settings.save.return_value = True

        with patch("managers.network_manager.SettingsManager", return_value=self.settings):
            self.tracker = NetworkTracker()
        self.tracker.save_timer.stop()

    def tearDown(self):
        self.tracker.save_timer.stop()
        NetworkTracker._instance = None
        NetworkTracker._initialized = False

    def _record_download_bytes(self, speed_bps=1024):
        self.tracker.last_update_time = time.time() - 1.0
        self.tracker.set_current_speed(speed_bps)

    def test_persistence_timer_uses_longer_interval(self):
        self.assertEqual(self.tracker.save_timer.interval(), 60_000)

    def test_idle_timer_tick_does_not_write_unchanged_statistics(self):
        self.assertTrue(self.tracker.flush_pending_stats())
        self.settings.set.assert_not_called()
        self.settings.save.assert_not_called()

    def test_statistics_are_buffered_and_saved_only_when_dirty(self):
        self._record_download_bytes()
        expected_total = self.tracker.all_time_rx

        self.assertTrue(self.tracker._stats_dirty)
        self.settings.set.assert_not_called()
        self.settings.save.assert_not_called()

        self.assertTrue(self.tracker.flush_pending_stats())

        self.settings.set.assert_called_once_with(
            "all_time_rx", expected_total, save_immediately=False
        )
        self.settings.save.assert_called_once_with()
        self.assertFalse(self.tracker._stats_dirty)

    def test_failed_save_keeps_statistics_dirty_for_retry(self):
        self.settings.save.side_effect = [False, True]
        self._record_download_bytes()

        self.assertFalse(self.tracker.flush_pending_stats())
        self.assertTrue(self.tracker._stats_dirty)

        self.assertTrue(self.tracker.flush_pending_stats())
        self.assertFalse(self.tracker._stats_dirty)
        self.assertEqual(self.settings.save.call_count, 2)

    def test_shutdown_flushes_pending_statistics_before_final_close(self):
        fake_tracker = SimpleNamespace(
            flush_pending_stats=Mock(return_value=True),
            save_timer=SimpleNamespace(stop=Mock()),
        )
        fake_window = SimpleNamespace(
            download_manager=SimpleNamespace(has_running_workers=Mock(return_value=False)),
            _shutdown_timer=SimpleNamespace(stop=Mock()),
            _shutdown_complete=False,
            close=Mock(),
        )

        class TrackerProxy:
            _instance = fake_tracker

        with patch("managers.network_manager.NetworkTracker", TrackerProxy):
            VideoDownloader._poll_graceful_shutdown(fake_window)

        fake_tracker.flush_pending_stats.assert_called_once_with()
        fake_tracker.save_timer.stop.assert_called_once_with()
        self.assertTrue(fake_window._shutdown_complete)
        fake_window.close.assert_called_once_with()

    def test_shutdown_does_not_flush_while_download_workers_are_running(self):
        fake_tracker = SimpleNamespace(
            flush_pending_stats=Mock(return_value=True),
            save_timer=SimpleNamespace(stop=Mock()),
        )
        fake_window = SimpleNamespace(
            download_manager=SimpleNamespace(has_running_workers=Mock(return_value=True)),
            _shutdown_timer=SimpleNamespace(stop=Mock()),
            _shutdown_complete=False,
            close=Mock(),
        )

        class TrackerProxy:
            _instance = fake_tracker

        with patch("managers.network_manager.NetworkTracker", TrackerProxy):
            VideoDownloader._poll_graceful_shutdown(fake_window)

        fake_tracker.flush_pending_stats.assert_not_called()
        fake_tracker.save_timer.stop.assert_not_called()
        fake_window._shutdown_timer.stop.assert_not_called()
        self.assertFalse(fake_window._shutdown_complete)
        fake_window.close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
