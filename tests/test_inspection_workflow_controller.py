"""Behavioral tests for the inspection-only workflow controller."""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


class FakeSignal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def disconnect(self, callback=None):
        if callback is None:
            self.callbacks.clear()
            return
        try:
            self.callbacks.remove(callback)
        except ValueError as exc:
            raise TypeError("slot is not connected") from exc

    def emit(self, *args):
        for callback in tuple(self.callbacks):
            callback(*args)


class FakeInspectWorker:
    signal_names = ("result_signal", "playlist_signal", "error_signal", "thumbnail_signal")

    def __init__(self, url, *, settings):
        self.url = url
        self.settings = settings
        self.started = False
        self.cancelled = False
        self.deleted = False
        self.finished = FakeSignal()
        for name in self.signal_names:
            setattr(self, name, FakeSignal())

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def deleteLater(self):
        self.deleted = True


class TestInspectionWorkflowController(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        worker_module = ModuleType("gui.workers.yt_dlp_workers")
        worker_module.InspectWorker = FakeInspectWorker
        source_path = ROOT / "gui/controllers/inspection_workflow_controller.py"
        spec = importlib.util.spec_from_file_location(
            "_ahs_test_inspection_workflow_controller", source_path
        )
        cls.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"gui.workers.yt_dlp_workers": worker_module}):
            spec.loader.exec_module(cls.module)

    def setUp(self):
        self.settings = object()
        self.callbacks = [Mock() for _ in range(4)]
        self.controller = self.module.InspectionWorkflowController(
            self.settings,
            inspect_result_callback=self.callbacks[0],
            inspect_playlist_callback=self.callbacks[1],
            inspect_error_callback=self.callbacks[2],
            inspect_thumbnail_callback=self.callbacks[3],
        )

    def test_start_inspection_connects_callbacks_and_releases_worker(self):
        worker = self.controller.start_inspection("https://example.test/video")

        self.assertIs(self.controller.inspect_worker, worker)
        self.assertEqual(worker.url, "https://example.test/video")
        self.assertIs(worker.settings, self.settings)
        self.assertTrue(worker.started)

        worker.result_signal.emit("title", 10, b"image", [], {}, {})
        self.callbacks[0].assert_called_once_with("title", 10, b"image", [], {}, {})

        worker.finished.emit()
        self.assertIsNone(self.controller.inspect_worker)
        self.assertTrue(worker.deleted)

    def test_starting_another_inspection_cancels_the_previous_worker(self):
        old_worker = self.controller.start_inspection("https://example.test/first")
        new_worker = self.controller.start_inspection("https://example.test/second")

        self.assertTrue(old_worker.cancelled)
        self.assertEqual(old_worker.result_signal.callbacks, [])
        self.assertIs(self.controller.inspect_worker, new_worker)
        self.assertTrue(new_worker.started)

    def test_cancel_active_workers_detaches_callbacks_and_requests_cancellation(self):
        worker = self.controller.start_inspection("https://example.test/video")
        self.controller.cancel_active_workers()

        self.assertTrue(worker.cancelled)
        self.assertIsNone(self.controller.inspect_worker)
        self.assertEqual(worker.result_signal.callbacks, [])
        worker.result_signal.emit("stale", 0, b"", [], {}, {})
        self.callbacks[0].assert_not_called()


if __name__ == "__main__":
    unittest.main()
