import unittest
import warnings
from unittest.mock import MagicMock

try:
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    from managers.download_manager import DownloadManager

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


if PYSIDE6_AVAILABLE:

    class FakeWorker(QObject):
        finished = Signal()
        state_changed = Signal()

        def __init__(self, save_path, *, running=False, paused=False, pause_reason=None):
            super().__init__()
            self.save_path = save_path
            self.is_running = running
            self.is_paused = paused
            self.pause_reason = pause_reason
            self.is_cancelled = False
            self.preserve_partial_files = False
            self.is_connection_error = False
            self.start_count = 1 if running else 0
            self._manager_started = running

        def isRunning(self):
            return self.is_running

        def isFinished(self):
            return not self.is_running

        def wait(self, timeout=0):
            return not self.is_running

        def start(self):
            self.start_count += 1
            self.is_running = True
            self._manager_started = True

        def pause(self, reason="manual"):
            if self.is_cancelled:
                return
            self.is_paused = True
            self.pause_reason = reason if reason in {"manual", "network"} else "manual"
            self.state_changed.emit()

        def resume(self, expected_reason=None):
            if self.is_cancelled:
                return False
            if expected_reason is not None and self.pause_reason != expected_reason:
                return False
            self.is_paused = False
            self.pause_reason = None
            self.state_changed.emit()
            return True

        def cancel(self, preserve_partial_files=False):
            self.is_cancelled = True
            self.preserve_partial_files = bool(preserve_partial_files)
            self.is_paused = False
            self.pause_reason = None
            self.state_changed.emit()

    class FakeNetworkManager(QObject):
        connection_restored = Signal()
        connection_lost = Signal()

        def __init__(self, is_connected=True):
            super().__init__()
            self.is_connected = is_connected
            self.pending_callbacks = []
            self.polling_intervals = []

        def check_connection_async(self, callback=None):
            if callback is not None:
                self.pending_callbacks.append(callback)

        def start_polling(self, interval_ms=3000):
            self.polling_intervals.append(interval_ms)

        def resolve_check(self, currently_connected):
            previous = self.is_connected
            self.is_connected = currently_connected
            if previous != currently_connected:
                if currently_connected:
                    self.connection_restored.emit()
                else:
                    self.connection_lost.emit()

            callbacks = self.pending_callbacks
            self.pending_callbacks = []
            for callback in callbacks:
                callback(currently_connected)


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for DownloadManager")
class TestDownloadManager(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.mock_settings = MagicMock()
        self.mock_settings.get.return_value = "3"
        self.mock_network = MagicMock()

        self.dm = DownloadManager(self.mock_settings, self.mock_network, worker_factory=FakeWorker)

    def test_reorder_waiting_workers_updates_queue_order(self):
        first = FakeWorker("/tmp/first.mp4")
        second = FakeWorker("/tmp/second.mp4")
        third = FakeWorker("/tmp/third.mp4")
        self.dm.waiting_workers[:] = [first, second, third]

        self.assertTrue(self.dm.reorder_waiting_workers([third, first, second]))
        self.assertEqual(self.dm.waiting_workers, [third, first, second])
        self.assertFalse(self.dm.reorder_waiting_workers([third, first, second]))

    def test_reorder_rejects_incomplete_or_foreign_worker_lists(self):
        first = FakeWorker("/tmp/first.mp4")
        second = FakeWorker("/tmp/second.mp4")
        foreign = FakeWorker("/tmp/foreign.mp4")
        self.dm.waiting_workers[:] = [first, second]

        self.assertFalse(self.dm.reorder_waiting_workers([second]))
        self.assertFalse(self.dm.reorder_waiting_workers([second, foreign]))
        self.assertEqual(self.dm.waiting_workers, [first, second])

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

    def _use_single_download_slot(self):
        self.mock_settings.get.side_effect = lambda key, default=None: (
            "1" if key == "concurrent_type" else default
        )

    def test_manually_paused_queued_worker_waits_until_user_resumes(self):
        self._use_single_download_slot()
        worker = FakeWorker("/tmp/manual-paused.mp4")
        self.dm.add_worker(worker, start_immediately=False)

        worker.pause()
        self.dm.process_queue()

        self.assertEqual(worker.start_count, 0)
        self.assertEqual(self.dm.waiting_workers, [worker])

        worker.resume()

        self.assertEqual(worker.start_count, 1)
        self.assertEqual(self.dm.active_workers, [worker])
        self.assertEqual(self.dm.waiting_workers, [])

    def test_network_recovery_resumes_live_thread_without_starting_it_twice(self):
        self._use_single_download_slot()
        worker = FakeWorker("/tmp/network-paused.mp4", running=True)
        self.dm._track_worker(worker)
        self.dm.active_workers.append(worker)

        self.dm._on_connection_lost()
        self.assertTrue(worker.is_paused)
        self.assertEqual(worker.pause_reason, "network")
        self.assertEqual(self.dm.waiting_workers, [worker])

        self.dm._on_connection_restored()

        self.assertFalse(worker.is_paused)
        self.assertEqual(worker.start_count, 1)
        self.assertEqual(self.dm.active_workers, [worker])
        self.assertEqual(self.dm.waiting_workers, [])

    def test_network_recovery_does_not_override_manual_pause(self):
        self._use_single_download_slot()
        worker = FakeWorker("/tmp/manual-network.mp4", running=True)
        self.dm._track_worker(worker)
        self.dm.active_workers.append(worker)
        worker.pause(reason="manual")

        self.dm._on_connection_lost()
        self.dm._on_connection_restored()

        self.assertTrue(worker.is_paused)
        self.assertEqual(worker.pause_reason, "manual")
        self.assertEqual(self.dm.active_workers, [])
        self.assertEqual(self.dm.waiting_workers, [worker])

        worker.resume()
        self.assertEqual(worker.start_count, 1)
        self.assertEqual(self.dm.active_workers, [worker])
        self.assertEqual(self.dm.waiting_workers, [])

    def test_cancelling_queued_worker_removes_it_and_starts_next(self):
        self._use_single_download_slot()
        cancelled = FakeWorker("/tmp/cancelled.mp4")
        next_worker = FakeWorker("/tmp/next.mp4")
        self.dm.add_worker(cancelled, start_immediately=False)
        self.dm.add_worker(next_worker, start_immediately=False)

        cancelled.cancel()

        self.assertNotIn(cancelled, self.dm.waiting_workers)
        self.assertEqual(next_worker.start_count, 1)
        self.assertEqual(self.dm.active_workers, [next_worker])

    def test_cancel_all_cancels_active_queued_and_network_paused_workers(self):
        active = FakeWorker("/tmp/active.mp4")
        network_paused = FakeWorker(
            "/tmp/network-paused.mp4",
            running=True,
            paused=True,
            pause_reason="network",
        )
        queued = FakeWorker("/tmp/queued.mp4")

        self.dm.add_worker(active, start_immediately=True)
        self.dm._track_worker(network_paused)
        self.dm._track_worker(queued)
        self.dm.waiting_workers.extend([network_paused, queued])

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            self.dm.cancel_all()

        disconnect_warnings = [
            warning for warning in caught if "Failed to disconnect" in str(warning.message)
        ]
        self.assertEqual(disconnect_warnings, [])

        self.assertTrue(self.dm.is_shutting_down)
        self.assertTrue(active.is_cancelled)
        self.assertTrue(network_paused.is_cancelled)
        self.assertTrue(queued.is_cancelled)
        self.assertTrue(active.preserve_partial_files)
        self.assertTrue(network_paused.preserve_partial_files)
        self.assertTrue(queued.preserve_partial_files)
        self.assertEqual(self.dm.active_workers, [])
        self.assertEqual(self.dm.waiting_workers, [])
        self.assertEqual(set(self.dm.shutdown_workers), {active, network_paused})
        self.assertTrue(self.dm.has_running_workers())

        active.is_running = False
        network_paused.is_running = False
        self.assertFalse(self.dm.has_running_workers())

    def test_process_queue_does_not_start_workers_during_shutdown(self):
        worker = FakeWorker("/tmp/queued-during-shutdown.mp4")
        self.dm.add_worker(worker, start_immediately=False)

        self.dm.cancel_all()
        self.dm.process_queue()

        self.assertEqual(worker.start_count, 0)
        self.assertTrue(worker.is_cancelled)
        self.assertEqual(self.dm.active_workers, [])
        self.assertEqual(self.dm.waiting_workers, [])

    def _make_manager_with_fake_network(self, is_connected=True):
        network = FakeNetworkManager(is_connected=is_connected)
        manager = DownloadManager(self.mock_settings, network, worker_factory=FakeWorker)
        return manager, network

    def _finish_worker_with_connection_error(self, manager, worker):
        worker.is_connection_error = True
        manager.active_workers.append(worker)
        worker.finished.connect(manager.on_worker_finished)
        worker.finished.emit()

    def test_connection_error_uses_async_check_and_defers_queue(self):
        manager, network = self._make_manager_with_fake_network()
        self._use_single_download_slot()
        failed_worker = FakeWorker("/tmp/connection-error.mp4")
        queued_worker = FakeWorker("/tmp/queued-after-check.mp4")
        manager.waiting_workers.append(queued_worker)

        self._finish_worker_with_connection_error(manager, failed_worker)

        self.assertTrue(manager._connection_check_pending)
        self.assertEqual(len(network.pending_callbacks), 1)
        self.assertEqual(queued_worker.start_count, 0)

        network.resolve_check(True)

        self.assertFalse(manager._connection_check_pending)
        self.assertFalse(manager.is_paused_by_network)
        self.assertEqual(queued_worker.start_count, 1)
        self.assertEqual(manager.active_workers, [queued_worker])

    def test_offline_async_check_pauses_queue_and_starts_polling(self):
        manager, network = self._make_manager_with_fake_network()
        self._use_single_download_slot()
        failed_worker = FakeWorker("/tmp/offline-error.mp4")
        queued_worker = FakeWorker("/tmp/queued-offline.mp4")
        manager.waiting_workers.append(queued_worker)
        pause_events = []
        manager.network_paused.connect(lambda: pause_events.append(True))

        self._finish_worker_with_connection_error(manager, failed_worker)
        network.resolve_check(False)

        self.assertTrue(manager.is_paused_by_network)
        self.assertEqual(queued_worker.start_count, 0)
        self.assertEqual(network.polling_intervals, [5000])
        self.assertEqual(pause_events, [True])

    def test_multiple_connection_errors_share_one_pending_check(self):
        manager, network = self._make_manager_with_fake_network()
        first = FakeWorker("/tmp/first-connection-error.mp4")
        second = FakeWorker("/tmp/second-connection-error.mp4")

        self._finish_worker_with_connection_error(manager, first)
        self._finish_worker_with_connection_error(manager, second)

        self.assertTrue(manager._connection_check_pending)
        self.assertEqual(len(network.pending_callbacks), 1)

        network.resolve_check(True)
        self.assertFalse(manager._connection_check_pending)

    def test_connection_restored_signal_defers_queue_until_check_callback(self):
        manager, network = self._make_manager_with_fake_network(is_connected=False)
        self._use_single_download_slot()
        manager.is_paused_by_network = True
        failed_worker = FakeWorker("/tmp/network-was-down.mp4")
        queued_worker = FakeWorker(
            "/tmp/resume-after-check.mp4", paused=True, pause_reason="network"
        )
        manager.waiting_workers.append(queued_worker)

        self._finish_worker_with_connection_error(manager, failed_worker)
        self.assertTrue(manager._connection_check_pending)
        self.assertEqual(queued_worker.start_count, 0)

        network.resolve_check(True)

        self.assertFalse(manager._connection_check_pending)
        self.assertFalse(manager.is_paused_by_network)
        self.assertEqual(queued_worker.start_count, 1)
        self.assertEqual(manager.active_workers, [queued_worker])
        self.assertEqual(manager.waiting_workers, [])

    def test_non_connection_error_still_processes_queue_immediately(self):
        manager, network = self._make_manager_with_fake_network()
        self._use_single_download_slot()
        finished_worker = FakeWorker("/tmp/ordinary-failure.mp4")
        queued_worker = FakeWorker("/tmp/next-ordinary.mp4")
        manager.active_workers.append(finished_worker)
        manager.waiting_workers.append(queued_worker)
        finished_worker.finished.connect(manager.on_worker_finished)

        finished_worker.finished.emit()

        self.assertEqual(network.pending_callbacks, [])
        self.assertFalse(manager._connection_check_pending)
        self.assertEqual(queued_worker.start_count, 1)
        self.assertEqual(manager.active_workers, [queued_worker])

    def test_is_path_active(self):
        worker = MagicMock()
        worker.save_path = "/tmp/song.mp3"
        self.dm.add_worker(worker, start_immediately=False)

        self.assertTrue(self.dm.is_path_active("/tmp/song.mp3"))
        self.assertFalse(self.dm.is_path_active("/tmp/other.mp3"))


if __name__ == "__main__":
    unittest.main()
