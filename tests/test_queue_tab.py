"""Regression tests for DownloadsTab queue scheduling."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QWidget

from gui.tabs import tab_queue as queue_module
from gui.tabs.tab_queue import DownloadsTab


class FakeQueueItem(QWidget):
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.state = "waiting"
        self.is_downloading = False
        self.start_count = 0

    def start_download(self):
        self.start_count += 1
        self.state = "downloading"
        self.is_downloading = True


@pytest.fixture
def queue_tab(monkeypatch, qapp):
    monkeypatch.setitem(queue_module.app_config, "concurrent_downloads", 2)
    tab = DownloadsTab()
    yield tab
    tab.speed_timer.stop()
    tab.close()


def add_queue_items(tab, items):
    for item in items:
        insert_index = max(0, tab.queue_layout.count() - 1)
        tab.queue_layout.insertWidget(insert_index, item)


def test_queue_respects_concurrency_limit_and_starts_next_waiting_item(queue_tab):
    items = [FakeQueueItem("first"), FakeQueueItem("second"), FakeQueueItem("third")]
    add_queue_items(queue_tab, items)

    active_counts = []
    queue_tab.active_count_changed.connect(active_counts.append)

    queue_tab.manage_queue()

    assert [item.state for item in items] == [
        "downloading",
        "downloading",
        "waiting",
    ]
    assert [item.start_count for item in items] == [1, 1, 0]
    assert queue_tab.active_downloads == 2
    assert active_counts[-1] == 2

    items[0].state = "completed"
    items[0].is_downloading = False
    queue_tab.on_download_item_completed()

    assert [item.state for item in items] == [
        "completed",
        "downloading",
        "downloading",
    ]
    assert [item.start_count for item in items] == [1, 1, 1]
    assert queue_tab.active_downloads == 2
    assert active_counts[-1] == 2



def test_queue_waits_for_worker_that_is_scheduled_but_not_running(queue_tab):
    class PendingWorker:
        def isFinished(self):
            return False

        def isRunning(self):
            return False

    item = FakeQueueItem("starting")
    item.dl_thread = PendingWorker()
    add_queue_items(queue_tab, [item])

    assert queue_tab.has_running_downloads() is True

    item.dl_thread = None
    assert queue_tab.has_running_downloads() is False
