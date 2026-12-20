import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import MagicMock

try:
    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtWidgets import QApplication, QWidget

    from gui.main_window import VideoDownloader
    from managers.download_manager import DownloadManager

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


if PYSIDE6_AVAILABLE:

    class FakeWorker(QObject):
        state_changed = Signal()

        def __init__(self, percent=0, *, running=True, paused=False, cancelled=False):
            super().__init__()
            self.last_percent = percent
            self.current_speed_bps = 0.0
            self.running = running
            self.is_paused = paused
            self.is_cancelled = cancelled

        def isRunning(self):
            return self.running

    class FakeProgressButton:
        def __init__(self):
            self.calls = []

        def set_progress(self, value, is_active=False):
            self.calls.append((value, is_active))

    class FakeWindow(QWidget):
        def __init__(self):
            super().__init__()
            self.download_manager = SimpleNamespace(active_workers=[])
            self.global_progress_timer = QTimer(self)
            self._global_state_refresh_timer = QTimer(self)
            self._global_state_refresh_timer.setSingleShot(True)
            self._global_state_refresh_timer.setInterval(50)
            self.btn_dl_progress = FakeProgressButton()
            self.page_downloads = SimpleNamespace(
                check_empty_state=MagicMock(),
                get_download_cards=MagicMock(
                    side_effect=AssertionError("card scan should not run")
                ),
            )
            self.state_refreshes = 0

        def _get_live_active_workers(self):
            return VideoDownloader._get_live_active_workers(self)

        def _schedule_global_download_state_refresh(self):
            self.state_refreshes += 1

        def _on_global_worker_state_changed(self):
            return VideoDownloader._on_global_worker_state_changed(self)


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for global progress refresh tests")
class TestGlobalProgressRefresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = FakeWindow()

    def tearDown(self):
        self.window.global_progress_timer.stop()
        self.window._global_state_refresh_timer.stop()
        self.window.close()

    def test_global_progress_uses_active_workers_not_all_cards(self):
        self.window.download_manager.active_workers = [
            FakeWorker(20),
            FakeWorker(40),
            FakeWorker(90, paused=True),
            FakeWorker(80, cancelled=True),
            FakeWorker(70, running=False),
        ]

        VideoDownloader.update_global_progress_ui(self.window)

        self.assertEqual(self.window.btn_dl_progress.calls[-1], (30.0, True))
        self.window.page_downloads.get_download_cards.assert_not_called()
        self.window.page_downloads.check_empty_state.assert_not_called()

    def test_global_progress_resets_when_no_worker_is_active(self):
        self.window.download_manager.active_workers = [FakeWorker(75, paused=True)]

        VideoDownloader.update_global_progress_ui(self.window)

        self.assertEqual(self.window.btn_dl_progress.calls[-1], (0.0, False))

    def test_global_progress_excludes_workers_that_reached_completion(self):
        self.window.download_manager.active_workers = [FakeWorker(100)]

        VideoDownloader.update_global_progress_ui(self.window)

        self.assertEqual(self.window.btn_dl_progress.calls[-1], (0.0, False))

    def test_timer_runs_only_while_an_active_worker_exists(self):
        worker = FakeWorker(10)
        self.window.download_manager.active_workers = [worker]

        VideoDownloader._sync_global_progress_timer(self.window)
        self.assertTrue(self.window.global_progress_timer.isActive())
        self.assertEqual(self.window.global_progress_timer.interval(), 500)

        worker.is_paused = True
        VideoDownloader._sync_global_progress_timer(self.window)
        self.assertFalse(self.window.global_progress_timer.isActive())

    def test_registered_queued_worker_state_changes_are_observed(self):
        worker = FakeWorker()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            VideoDownloader._on_global_worker_added(self.window, worker)
            VideoDownloader._on_global_worker_added(self.window, worker)
            worker.state_changed.emit()

        disconnect_warnings = [
            warning for warning in caught if "Failed to disconnect" in str(warning.message)
        ]
        self.assertEqual(disconnect_warnings, [])
        self.assertEqual(self.window.state_refreshes, 1)

    def test_state_refresh_is_coalesced_by_single_shot_timer(self):
        VideoDownloader._schedule_global_download_state_refresh(self.window)
        VideoDownloader._schedule_global_download_state_refresh(self.window)
        VideoDownloader._schedule_global_download_state_refresh(self.window)

        self.assertTrue(self.window._global_state_refresh_timer.isActive())
        self.assertTrue(self.window._global_state_refresh_timer.isSingleShot())
        self.assertEqual(self.window._global_state_refresh_timer.interval(), 50)

    def test_download_manager_emits_worker_added_for_queued_worker(self):
        settings = MagicMock()
        settings.get.return_value = "3"
        network = MagicMock()
        manager = DownloadManager(settings, network, worker_factory=FakeWorker)
        worker = FakeWorker()
        worker.save_path = "/tmp/global-progress-test.mp4"
        received = []
        manager.worker_added.connect(received.append)

        manager.add_worker(worker, start_immediately=False)

        self.assertEqual(received, [worker])
        self.assertEqual(manager.waiting_workers, [worker])


if __name__ == "__main__":
    unittest.main()
