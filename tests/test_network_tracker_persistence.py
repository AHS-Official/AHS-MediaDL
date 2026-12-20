import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    from PySide6.QtWidgets import QApplication

    from gui.main_window import VideoDownloader
    from managers.network_manager import NetworkTracker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for network tracker persistence tests")
class TestNetworkTrackerPersistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.settings = Mock()
        self.settings.get.return_value = 4096
        self.settings.save.return_value = True

        self.tracker = NetworkTracker(self.settings)
        self.tracker.save_timer.stop()

    def tearDown(self):
        self.tracker.save_timer.stop()

    def _record_download_bytes(self, speed_bps=1024):
        self.tracker.last_update_time = time.time() - 1.0
        self.tracker.set_current_speed(speed_bps)

    def test_each_tracker_has_an_independent_lifecycle(self):
        another_settings = Mock()
        another_settings.get.return_value = 0
        another_tracker = NetworkTracker(another_settings)
        try:
            self.assertIsNot(self.tracker, another_tracker)
            self.assertIs(self.tracker.settings, self.settings)
            self.assertIs(another_tracker.settings, another_settings)
        finally:
            another_tracker.save_timer.stop()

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
            network_tracker=fake_tracker,
            _shutdown_timer=SimpleNamespace(stop=Mock()),
            _shutdown_complete=False,
            close=Mock(),
        )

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
            network_tracker=fake_tracker,
            _shutdown_timer=SimpleNamespace(stop=Mock()),
            _shutdown_complete=False,
            close=Mock(),
        )

        VideoDownloader._poll_graceful_shutdown(fake_window)

        fake_tracker.flush_pending_stats.assert_not_called()
        fake_tracker.save_timer.stop.assert_not_called()
        fake_window._shutdown_timer.stop.assert_not_called()
        self.assertFalse(fake_window._shutdown_complete)
        fake_window.close.assert_not_called()

    def test_missing_settings_provider_is_rejected(self):
        with self.assertRaises(ValueError):
            NetworkTracker(None)

    def test_first_speed_sample_uses_half_second_and_keeps_history_bounded(self):
        self.tracker.rx_history = list(range(60))
        with patch("managers.network_manager.time.time", return_value=100.0):
            self.tracker.set_current_speed(200)

        self.assertEqual(self.tracker.session_rx, 100)
        self.assertEqual(self.tracker.all_time_rx, 4196)
        self.assertEqual(len(self.tracker.rx_history), 60)
        self.assertEqual(self.tracker.rx_history[-1], 200)
        self.assertEqual(self.tracker.rx_history[0], 1)

    def test_invalid_or_stale_time_delta_uses_half_second_fallback(self):
        self.tracker.last_update_time = 100.0
        with patch("managers.network_manager.time.time", return_value=106.0):
            self.tracker.set_current_speed(100)
        self.assertEqual(self.tracker.session_rx, 50)

        self.tracker.last_update_time = 100.0
        with patch("managers.network_manager.time.time", return_value=99.0):
            self.tracker.set_current_speed(100)
        self.assertEqual(self.tracker.session_rx, 100)

    def test_get_stats_returns_a_copy_of_receive_history(self):
        stats = self.tracker.get_stats()
        stats["rx_history"].append(999)

        self.assertEqual(len(self.tracker.rx_history), 60)
        self.assertNotIn(999, self.tracker.rx_history)

    def test_timer_save_callback_delegates_to_pending_flush(self):
        with patch.object(self.tracker, "flush_pending_stats", return_value=True) as flush:
            self.tracker._save_all_time_stats()

        flush.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
