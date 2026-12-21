"""Behavioral tests for the search workflow controller without requiring Qt."""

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


class FakeWorker:
    signal_names = ()

    def __init__(self, *args, settings):
        self.args = args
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


class FakeInspectWorker(FakeWorker):
    signal_names = (
        "result_signal",
        "playlist_signal",
        "error_signal",
        "thumbnail_signal",
    )


class FakeSearchWorker(FakeWorker):
    signal_names = ("results_signal", "error_signal")


class TestSearchWorkflowController(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        worker_module = ModuleType("gui.workers.yt_dlp_workers")
        worker_module.InspectWorker = FakeInspectWorker
        worker_module.SearchWorker = FakeSearchWorker
        source_path = ROOT / "gui/controllers/search_workflow_controller.py"
        spec = importlib.util.spec_from_file_location(
            "_ahs_test_search_workflow_controller", source_path
        )
        cls.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"gui.workers.yt_dlp_workers": worker_module}):
            spec.loader.exec_module(cls.module)

    def setUp(self):
        self.settings = object()
        self.results = Mock()
        self.inspect_callbacks = [Mock() for _ in range(4)]
        self.controller = self.module.SearchWorkflowController(
            self.settings,
            inspect_result_callback=self.inspect_callbacks[0],
            inspect_playlist_callback=self.inspect_callbacks[1],
            inspect_error_callback=self.inspect_callbacks[2],
            inspect_thumbnail_callback=self.inspect_callbacks[3],
            search_results_controller=self.results,
        )

    def test_inspection_only_controller_does_not_require_search_results_ui(self):
        controller = self.module.SearchWorkflowController(
            self.settings,
            inspect_result_callback=self.inspect_callbacks[0],
            inspect_playlist_callback=self.inspect_callbacks[1],
            inspect_error_callback=self.inspect_callbacks[2],
            inspect_thumbnail_callback=self.inspect_callbacks[3],
        )

        worker = controller.start_inspection("https://example.test/video")

        self.assertTrue(worker.started)
        self.assertIs(controller.inspect_worker, worker)
        self.assertIsNone(controller.start_search("unused search"))
        self.assertIsNone(controller.start_search(append=True))

        controller.cancel_active_workers()
        self.assertTrue(worker.cancelled)
        self.assertIsNone(controller.inspect_worker)

    def test_start_inspection_connects_callbacks_and_releases_worker(self):
        worker = self.controller.start_inspection("https://example.test/video")

        self.assertIs(self.controller.inspect_worker, worker)
        self.assertEqual(worker.args, ("https://example.test/video",))
        self.assertIs(worker.settings, self.settings)
        self.assertTrue(worker.started)

        worker.result_signal.emit("title", 10, b"image", [], {}, {})
        self.inspect_callbacks[0].assert_called_once_with("title", 10, b"image", [], {}, {})

        worker.finished.emit()
        self.assertIsNone(self.controller.inspect_worker)
        self.assertTrue(worker.deleted)

    def test_start_search_uses_first_page_offsets_and_callbacks(self):
        worker = self.controller.start_search("  cats  ")

        self.assertEqual(worker.args, ("cats", 1, 1))
        self.assertIs(worker.settings, self.settings)
        self.assertTrue(worker.started)
        self.assertIs(self.controller.search_worker, worker)

        worker.results_signal.emit([{"title": "one"}])
        self.results.on_search_success.assert_called_once_with([{"title": "one"}])
        worker.finished.emit()
        self.results.on_search_finished.assert_called_once_with()
        self.assertIsNone(self.controller.search_worker)
        self.assertTrue(worker.deleted)

    def test_load_more_advances_video_and_playlist_offsets(self):
        self.controller.start_search("cats")
        worker = self.controller.start_search(append=True)

        self.assertEqual(worker.args, ("cats", 11, 6))
        worker.results_signal.emit([{"title": "next"}])
        self.results.on_load_more_success.assert_called_once_with([{"title": "next"}])

    def test_cancel_disconnects_callbacks_and_requests_worker_stop(self):
        worker = self.controller.start_search("cats")
        self.controller.cancel_active_workers()

        self.assertTrue(worker.cancelled)
        self.assertIsNone(self.controller.search_worker)
        worker.results_signal.emit([{"title": "stale"}])
        worker.finished.emit()
        self.results.on_search_success.assert_not_called()
        self.results.on_search_finished.assert_not_called()
        self.assertTrue(worker.deleted)

    def test_load_more_without_query_does_not_create_worker(self):
        self.assertIsNone(self.controller.start_search(append=True))


if __name__ == "__main__":
    unittest.main()
