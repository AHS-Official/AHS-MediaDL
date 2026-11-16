"""Regression tests for bounded search-thumbnail task lifetime."""

import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtWidgets import QApplication, QWidget

    from gui.controllers.search_results_controller import SearchResultsController
    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


class FakeSignal:
    def __init__(self):
        self.callback = None

    def connect(self, callback):
        self.callback = callback

    def emit(self, *args):
        if self.callback is not None:
            self.callback(*args)


class FakeThumbnailRunnable:
    def __init__(self, index, thumbnail):
        self.index = index
        self.thumbnail = thumbnail
        self.signals = type(
            "Signals",
            (),
            {"thumb_loaded": FakeSignal(), "thumb_finished": FakeSignal()},
        )()


class FakeThreadPool:
    def __init__(self):
        self.started = []

    def start(self, runnable):
        self.started.append(runnable)


if PYQT6_AVAILABLE:
    class SearchThumbnailHarness(QWidget):
        def __init__(self):
            super().__init__()
            self.search_card_widgets = [object() for _ in range(8)]
            self.update_search_card_thumbnail = MagicMock()
            self.controller = SearchResultsController(self, thumbnail_pool=FakeThreadPool())


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is required for search thumbnail lifecycle tests")
class TestSearchThumbnailLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = SearchThumbnailHarness()
        self.controller = self.page.controller
        self.runnable_patcher = patch(
            "gui.controllers.search_results_controller.ThumbnailRunnable",
            FakeThumbnailRunnable,
        )
        self.runnable_patcher.start()
        self.addCleanup(self.runnable_patcher.stop)

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()

    def _queue_requests(self, count, generation=0):
        for index in range(count):
            self.controller._thumb_queue.append(
                (generation, index, f"https://example.test/{index}.jpg")
            )

    def test_only_four_thumbnail_runnables_are_started_at_once(self):
        self._queue_requests(6)

        self.controller.schedule_thumbnails()

        self.assertEqual(len(self.controller._thumbnail_pool.started), 4)
        self.assertEqual(len(self.controller._thumb_runnables), 4)
        self.assertEqual(len(self.controller._thumb_queue), 2)

    def test_finished_runnable_is_released_and_next_request_starts(self):
        self._queue_requests(6)
        self.controller.schedule_thumbnails()
        first = self.controller._thumbnail_pool.started[0]

        first.signals.thumb_finished.emit(first.index)

        self.assertNotIn((0, first.index), self.controller._thumb_runnables)
        self.assertEqual(len(self.controller._thumbnail_pool.started), 5)
        self.assertEqual(len(self.controller._thumb_runnables), 4)
        self.assertEqual(len(self.controller._thumb_queue), 1)

    def test_all_requests_drain_after_success_or_failure_completion(self):
        self._queue_requests(6)
        self.controller.schedule_thumbnails()

        for index in range(6):
            runnable = self.controller._thumbnail_pool.started[index]
            runnable.signals.thumb_finished.emit(runnable.index)

        self.assertEqual(len(self.controller._thumbnail_pool.started), 6)
        self.assertEqual(self.controller._thumb_runnables, {})
        self.assertEqual(len(self.controller._thumb_queue), 0)

    def test_invalidating_results_drops_pending_work_but_retains_running_refs(self):
        self._queue_requests(6)
        self.controller.schedule_thumbnails()
        running = self.controller._thumbnail_pool.started[0]

        self.controller.invalidate_thumbnails()

        self.assertEqual(self.controller._thumb_generation, 1)
        self.assertEqual(len(self.controller._thumb_queue), 0)
        self.assertEqual(len(self.controller._thumb_runnables), 4)

        running.signals.thumb_loaded.emit(running.index, b"stale-image")
        self.page.update_search_card_thumbnail.assert_not_called()

        running.signals.thumb_finished.emit(running.index)
        self.assertNotIn((0, running.index), self.controller._thumb_runnables)
        self.assertEqual(len(self.controller._thumb_runnables), 3)

    def test_stale_queued_requests_are_discarded(self):
        self.controller._thumb_queue.append(
            (-1, 0, "https://example.test/stale.jpg")
        )
        self.controller._thumb_queue.append(
            (0, 1, "https://example.test/current.jpg")
        )

        self.controller.schedule_thumbnails()

        self.assertEqual(len(self.controller._thumbnail_pool.started), 1)
        self.assertEqual(self.controller._thumbnail_pool.started[0].index, 1)


if __name__ == "__main__":
    unittest.main()
