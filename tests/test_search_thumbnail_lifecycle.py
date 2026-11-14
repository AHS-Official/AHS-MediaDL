"""Regression tests for bounded search-thumbnail task lifetime."""

import os
import unittest
from collections import deque
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtWidgets import QApplication, QWidget
    from gui.pages.search_page import SearchPage, SearchThumbnailCallback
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
        _schedule_search_thumbnails = SearchPage._schedule_search_thumbnails
        _on_search_thumb_finished = SearchPage._on_search_thumb_finished
        _on_thumb_if_current = SearchPage._on_thumb_if_current
        _invalidate_search_thumbnails = SearchPage._invalidate_search_thumbnails

        def __init__(self):
            super().__init__()
            self._thumb_generation = 1
            self._thumb_runnables = {}
            self._thumb_queue = deque()
            self._max_search_thumbnail_requests = 4
            self._thumbnail_pool = FakeThreadPool()
            self.search_card_widgets = [object() for _ in range(8)]
            self.update_search_card_thumbnail = MagicMock()


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is required for search thumbnail lifecycle tests")
class TestSearchThumbnailLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = SearchThumbnailHarness()
        self.runnable_patcher = patch(
            "gui.pages.search_page.ThumbnailRunnable", FakeThumbnailRunnable
        )
        self.runnable_patcher.start()
        self.addCleanup(self.runnable_patcher.stop)

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()

    def _queue_requests(self, count, generation=1):
        for index in range(count):
            self.page._thumb_queue.append((generation, index, f"https://example.test/{index}.jpg"))

    def test_only_four_thumbnail_runnables_are_started_at_once(self):
        self._queue_requests(6)

        self.page._schedule_search_thumbnails()

        self.assertEqual(len(self.page._thumbnail_pool.started), 4)
        self.assertEqual(len(self.page._thumb_runnables), 4)
        self.assertEqual(len(self.page._thumb_queue), 2)

    def test_finished_runnable_is_released_and_next_request_starts(self):
        self._queue_requests(6)
        self.page._schedule_search_thumbnails()
        first = self.page._thumbnail_pool.started[0]

        first.signals.thumb_finished.emit(first.index)

        self.assertNotIn((1, first.index), self.page._thumb_runnables)
        self.assertEqual(len(self.page._thumbnail_pool.started), 5)
        self.assertEqual(len(self.page._thumb_runnables), 4)
        self.assertEqual(len(self.page._thumb_queue), 1)

    def test_all_requests_drain_after_success_or_failure_completion(self):
        self._queue_requests(6)
        self.page._schedule_search_thumbnails()

        for index in range(6):
            runnable = self.page._thumbnail_pool.started[index]
            runnable.signals.thumb_finished.emit(runnable.index)

        self.assertEqual(len(self.page._thumbnail_pool.started), 6)
        self.assertEqual(self.page._thumb_runnables, {})
        self.assertEqual(len(self.page._thumb_queue), 0)

    def test_invalidating_results_drops_pending_work_but_retains_running_refs(self):
        self._queue_requests(6)
        self.page._schedule_search_thumbnails()
        running = self.page._thumbnail_pool.started[0]

        self.page._invalidate_search_thumbnails()

        self.assertEqual(self.page._thumb_generation, 2)
        self.assertEqual(len(self.page._thumb_queue), 0)
        self.assertEqual(len(self.page._thumb_runnables), 4)

        running.signals.thumb_loaded.emit(running.index, b"stale-image")
        self.page.update_search_card_thumbnail.assert_not_called()

        running.signals.thumb_finished.emit(running.index)
        self.assertNotIn((1, running.index), self.page._thumb_runnables)
        self.assertEqual(len(self.page._thumb_runnables), 3)

    def test_stale_queued_requests_are_discarded(self):
        self.page._thumb_queue.append((0, 0, "https://example.test/stale.jpg"))
        self.page._thumb_queue.append((1, 1, "https://example.test/current.jpg"))

        self.page._schedule_search_thumbnails()

        self.assertEqual(len(self.page._thumbnail_pool.started), 1)
        self.assertEqual(self.page._thumbnail_pool.started[0].index, 1)


if __name__ == "__main__":
    unittest.main()
