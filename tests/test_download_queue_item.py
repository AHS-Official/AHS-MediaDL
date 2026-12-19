"""Regression tests for DownloadQueueItem worker lifecycle races."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QObject, Signal

from gui import widgets as widgets_module
from gui.widgets import DownloadQueueItem


class PendingDownloadWorker(QObject):
    progress_update = Signal(int, str, str, str)
    status_update = Signal(str)
    finished = Signal()

    instances = []

    def __init__(self, **_kwargs):
        super().__init__()
        self.outcome = None
        self.error_message = None
        self.pause_requested = False
        self.cancel_requested = False
        self.finished_flag = False
        self.start_called = False
        type(self).instances.append(self)

    def start(self):
        # Simulate a QThread that has been scheduled but has not entered run() yet.
        self.start_called = True

    def isRunning(self):
        return False

    def isFinished(self):
        return self.finished_flag

    def pause_download(self):
        self.pause_requested = True

    def cancel_download(self):
        self.cancel_requested = True

    def cleanup_temp_files(self):
        pass


@pytest.fixture
def pending_workers(monkeypatch, qapp):
    PendingDownloadWorker.instances = []
    monkeypatch.setattr(widgets_module, "DownloadThread", PendingDownloadWorker)
    return PendingDownloadWorker.instances


def make_queue_item():
    return DownloadQueueItem(
        url="https://example.invalid/video",
        format_id="best",
        title="Example video",
    )


def test_start_download_keeps_worker_that_has_not_started(pending_workers):
    item = make_queue_item()

    item.start_download()
    worker = item.dl_thread
    item.start_download()

    assert worker is not None
    assert worker.start_called
    assert item.dl_thread is worker
    assert len(pending_workers) == 1
    assert item.state == "downloading"


def test_pause_requests_stop_before_worker_enters_run(pending_workers):
    item = make_queue_item()
    item.start_download()
    worker = item.dl_thread

    item.toggle_pause()

    assert item.state == "pausing"
    assert worker.pause_requested
    assert item.dl_thread is worker


def test_cancel_requests_stop_before_worker_enters_run(pending_workers):
    item = make_queue_item()
    item.start_download()
    worker = item.dl_thread

    item.cancel_action()

    assert item.state == "cancelling"
    assert worker.cancel_requested
    assert item.dl_thread is worker


def test_pause_processes_worker_that_finished_before_signal_slot(pending_workers):
    item = make_queue_item()
    item.start_download()
    worker = item.dl_thread
    worker.outcome = "success"
    worker.finished_flag = True
    item.download_finished = lambda: setattr(item, "state", "completed")

    item.toggle_pause()

    assert item.state == "completed"
    assert item.dl_thread is None
