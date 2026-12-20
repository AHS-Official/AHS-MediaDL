"""Tests for DownloadCard worker signal connection lifecycle."""

import os
import unittest
import warnings
from unittest.mock import MagicMock, Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication

from gui.components.download_card import DownloadCard


class FakeWorker(QObject):
    progress_signal = Signal(int)
    status_signal = Signal(str)
    finished_signal = Signal(str)
    progress_details_signal = Signal(str, str, str, int)
    download_state_changed = Signal(str)
    thumb_loaded_signal = Signal(bytes)

    def __init__(self):
        super().__init__()
        self.download_state = None
        self.needs_thumbnail = False


class TestDownloadCardWorkerConnections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.icon_patch = patch(
            "gui.components.download_card.get_colored_icon",
            return_value=QIcon(),
        )
        self.icon_patch.start()
        self.addCleanup(self.icon_patch.stop)

        self.card = DownloadCard(
            "Example download",
            QPixmap(120, 70),
            theme_manager=MagicMock(),
        )
        self.addCleanup(self.card.deleteLater)

    def test_initial_worker_attachment_does_not_emit_disconnect_warnings(self):
        worker = FakeWorker()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            self.card.attach_worker(worker)

        disconnect_warnings = [
            warning
            for warning in caught
            if "Failed to disconnect" in str(warning.message)
        ]
        self.assertEqual(disconnect_warnings, [])

        worker.progress_signal.emit(35)
        self.assertEqual(self.card.current_percent, 35)

        worker.progress_details_signal.emit("1 MB", "2 MB/s", "00:01", 1)
        self.assertEqual(self.card.status_label.text(), "1 MB • 35%")

    def test_attaching_the_same_worker_twice_does_not_duplicate_connections(self):
        worker = FakeWorker()
        progress_slot = Mock(wraps=self.card.update_progress)
        self.card.update_progress = progress_slot

        self.card.attach_worker(worker)
        self.card.attach_worker(worker)
        worker.progress_signal.emit(42)

        progress_slot.assert_called_once_with(42)

    def test_replacing_worker_disconnects_previous_connections_safely(self):
        first_worker = FakeWorker()
        second_worker = FakeWorker()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            self.card.attach_worker(first_worker)
            self.card.attach_worker(second_worker)

        disconnect_warnings = [
            warning
            for warning in caught
            if "Failed to disconnect" in str(warning.message)
        ]
        self.assertEqual(disconnect_warnings, [])

        first_worker.progress_signal.emit(20)
        self.assertEqual(self.card.current_percent, 0)

        second_worker.progress_signal.emit(75)
        self.assertEqual(self.card.current_percent, 75)

        original_status = self.card.status_label.text()
        first_worker.progress_details_signal.emit("old", "old speed", "old ETA", 1)
        self.assertEqual(self.card.status_label.text(), original_status)

        second_worker.progress_details_signal.emit("new", "new speed", "new ETA", 2)
        self.assertEqual(self.card.status_label.text(), "new • 75%")


if __import__("__main__").__name__ == "__main__":
    unittest.main()
