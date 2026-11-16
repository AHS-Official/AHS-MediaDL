"""Tests for shared inspection-dialog lifecycle helpers."""

from types import ModuleType, SimpleNamespace
import sys
import unittest
from unittest.mock import MagicMock, patch

from gui.components.inspection_lifecycle import (
    cancel_inspection_worker,
    center_dialog_on_parent,
    show_inspection_error,
    start_inspection_worker,
)


class FakeSignal:
    def __init__(self):
        self.callbacks = []
        self.disconnected = False

    def connect(self, callback):
        self.callbacks.append(callback)

    def disconnect(self):
        self.disconnected = True


class FakeWorker:
    def __init__(self, url, settings=None):
        self.url = url
        self.settings = settings
        self.result_signal = FakeSignal()
        self.playlist_signal = FakeSignal()
        self.error_signal = FakeSignal()
        self.thumbnail_signal = FakeSignal()
        self.finished = FakeSignal()
        self.started = False
        self.cancelled = False
        self.running = True
        self.deleted = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def isRunning(self):
        return self.running

    def deleteLater(self):
        self.deleted = True


class TestInspectionDialogLifecycle(unittest.TestCase):
    def test_start_inspection_worker_connects_dialog_specific_handlers(self):
        worker_module = ModuleType("gui.workers.yt_dlp_workers")
        worker_module.InspectWorker = FakeWorker
        dialog = SimpleNamespace(
            url="https://example.test/list",
            main_app=SimpleNamespace(settings_manager=object()),
            on_inspect_error=MagicMock(),
            on_inspect_thumbnail_loaded=MagicMock(),
            inspect_worker=None,
        )
        on_result = MagicMock()
        on_playlist = MagicMock()

        with patch.dict(sys.modules, {"gui.workers.yt_dlp_workers": worker_module}):
            worker = start_inspection_worker(
                dialog, on_result=on_result, on_playlist=on_playlist
            )

        self.assertIs(dialog.inspect_worker, worker)
        self.assertEqual(worker.url, dialog.url)
        self.assertIs(worker.result_signal.callbacks[0], on_result)
        self.assertIs(worker.playlist_signal.callbacks[0], on_playlist)
        self.assertIs(worker.error_signal.callbacks[0], dialog.on_inspect_error)
        self.assertIs(
            worker.thumbnail_signal.callbacks[0], dialog.on_inspect_thumbnail_loaded
        )
        callback = worker.finished.callbacks[0]
        self.assertIs(callback.__self__, worker)
        self.assertIs(callback.__func__, FakeWorker.deleteLater)
        self.assertTrue(worker.started)

    def test_cancel_inspection_worker_cancels_and_disconnects_active_signals(self):
        worker = FakeWorker("https://example.test/video")
        dialog = SimpleNamespace(inspect_worker=worker)
        cancel_inspection_worker(dialog)
        self.assertTrue(worker.cancelled)
        self.assertTrue(worker.result_signal.disconnected)
        self.assertTrue(worker.playlist_signal.disconnected)
        self.assertTrue(worker.error_signal.disconnected)
        self.assertTrue(worker.thumbnail_signal.disconnected)
        self.assertIsNone(dialog.inspect_worker)

    def test_cancel_inspection_worker_keeps_completed_worker_disconnect_behavior(self):
        worker = FakeWorker("https://example.test/video")
        worker.running = False
        dialog = SimpleNamespace(inspect_worker=worker)
        cancel_inspection_worker(dialog)
        self.assertTrue(worker.cancelled)
        self.assertFalse(worker.result_signal.disconnected)
        self.assertIsNone(dialog.inspect_worker)

    def test_error_helper_switches_to_error_view(self):
        loading = MagicMock()
        scroll = MagicMock()
        error_label = MagicMock()
        error_widget = MagicMock()
        dialog = SimpleNamespace(
            loading_widget=loading,
            scroll_area=scroll,
            error_lbl=error_label,
            error_widget=error_widget,
            center_on_parent=MagicMock(),
        )
        show_inspection_error(dialog, "Inspection failed")
        loading.hide.assert_called_once_with()
        scroll.hide.assert_called_once_with()
        error_label.setText.assert_called_once_with("Inspection failed")
        error_widget.show.assert_called_once_with()
        dialog.center_on_parent.assert_called_once_with()

    def test_center_helper_positions_dialog_in_parent_center(self):
        parent_geometry = SimpleNamespace(
            x=lambda: 100,
            y=lambda: 80,
            width=lambda: 800,
            height=lambda: 600,
        )
        dialog_geometry = SimpleNamespace(width=lambda: 400, height=lambda: 300)
        parent_window = SimpleNamespace(geometry=lambda: parent_geometry)
        dialog = SimpleNamespace(
            window=lambda: parent_window,
            parentWidget=lambda: None,
            geometry=lambda: dialog_geometry,
            move=MagicMock(),
        )
        center_dialog_on_parent(dialog)
        dialog.move.assert_called_once_with(300, 230)


if __name__ == "__main__":
    unittest.main()
