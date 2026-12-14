"""Deterministic tests for the UI-independent queue manager."""

from __future__ import annotations

import unittest

from ahs_mediadl.core.models import DownloadStatus, DownloadTask
from ahs_mediadl.core.queue_manager import (
    DEFAULT_CONCURRENT_DOWNLOADS,
    DuplicateTaskError,
    QueueEventType,
    QueueManager,
    WorkerEvent,
    WorkerEventType,
)


class FakeWorker:
    def __init__(self, task, callback, *, start_error=None):
        self.task = task
        self.callback = callback
        self.start_error = start_error
        self.started = False
        self.pause_requests = 0
        self.cancel_requests = 0

    def start(self):
        if self.start_error:
            raise self.start_error
        self.started = True

    def request_pause(self):
        self.pause_requests += 1

    def request_cancel(self):
        self.cancel_requests += 1

    def emit(self, event_type, **kwargs):
        return self.callback(WorkerEvent(self.task.id, event_type, **kwargs))


class FakeWorkerFactory:
    def __init__(self):
        self.workers = {}
        self.start_errors = {}

    def __call__(self, task, callback):
        worker = FakeWorker(task, callback, start_error=self.start_errors.get(task.id))
        self.workers.setdefault(task.id, []).append(worker)
        return worker

    def latest(self, task_id):
        return self.workers[task_id][-1]


class QueueManagerTests(unittest.TestCase):
    def setUp(self):
        self.factory = FakeWorkerFactory()
        self.cleaned = []
        self.events = []
        self.manager = QueueManager(
            self.factory,
            max_concurrent=2,
            partial_cleanup=lambda task: self.cleaned.append(task.id),
            on_event=self.events.append,
        )

    @staticmethod
    def task(task_id, status=DownloadStatus.QUEUED):
        return DownloadTask(
            id=task_id,
            url=f"https://example.invalid/{task_id}",
            title=task_id,
            download_dir="/tmp/downloads",
            status=status,
        )

    def add(self, *ids):
        for task_id in ids:
            self.manager.add_task(self.task(task_id))

    def emit(self, task_id, event_type, **kwargs):
        return self.factory.latest(task_id).emit(event_type, **kwargs)

    def test_default_concurrency_is_three(self):
        manager = QueueManager(FakeWorkerFactory())
        self.assertEqual(manager.max_concurrent, DEFAULT_CONCURRENT_DOWNLOADS)

    def test_add_starts_fifo_up_to_limit(self):
        self.add("a", "b", "c")
        self.assertEqual(self.manager.active_ids, ("a", "b"))
        self.assertEqual(self.manager.queue_ids, ("c",))
        self.assertTrue(self.factory.latest("a").started)
        self.assertTrue(self.factory.latest("b").started)
        self.assertNotIn("c", self.factory.workers)

    def test_completed_worker_releases_slot_and_starts_next(self):
        self.add("a", "b", "c")
        self.emit("a", WorkerEventType.COMPLETED, filepath="/tmp/a.mp4")
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("b", "c"))
        self.assertEqual(self.manager.queue_ids, ())

    def test_completed_playlist_task_persists_subtitle_status(self):
        self.add("a")
        self.emit("a", WorkerEventType.COMPLETED, filepath="/tmp/a.mp4", subtitle_status="ar (manual)")
        task = self.manager.get_task("a")
        self.assertEqual(task.extra_data["subtitle_status"], "ar (manual)")

    def test_failed_worker_releases_slot_and_other_tasks_continue(self):
        self.add("a", "b", "c")
        self.emit("a", WorkerEventType.FAILED, error="network failed")
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.FAILED)
        self.assertEqual(self.manager.active_ids, ("b", "c"))
        self.assertEqual(self.manager.get_task("b").status, DownloadStatus.DOWNLOADING)

    def test_progress_is_clamped_and_snapshot_is_detached(self):
        self.add("a")
        self.emit("a", WorkerEventType.PROGRESS, progress=1.7, speed_text="2 MB/s")
        snapshot = self.manager.get_task("a")
        self.assertEqual(snapshot.progress, 1.0)
        self.assertEqual(snapshot.speed_text, "2 MB/s")
        snapshot.title = "changed outside"
        self.assertEqual(self.manager.get_task("a").title, "a")

    def test_processing_event_changes_state(self):
        self.add("a")
        self.emit("a", WorkerEventType.PROCESSING)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.PROCESSING)

    def test_pause_running_releases_slot_only_after_acknowledgement(self):
        self.add("a", "b", "c")
        self.assertTrue(self.manager.pause("a"))
        self.assertEqual(self.factory.latest("a").pause_requests, 1)
        self.assertEqual(self.manager.active_count, 2)
        self.emit("a", WorkerEventType.PAUSED)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.PAUSED)
        self.assertEqual(self.manager.active_ids, ("b", "c"))

    def test_pause_queued_task_then_resume_waits_for_slot(self):
        self.add("a", "b", "c")
        self.assertTrue(self.manager.pause("c"))
        self.assertEqual(self.manager.get_task("c").status, DownloadStatus.PAUSED)
        self.assertTrue(self.manager.resume("c"))
        self.assertEqual(self.manager.get_task("c").status, DownloadStatus.QUEUED)
        self.assertEqual(self.manager.queue_ids, ("c",))
        self.emit("a", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.get_task("c").status, DownloadStatus.DOWNLOADING)

    def test_resume_running_paused_task_starts_new_worker(self):
        self.add("a", "b", "c")
        self.manager.pause("a")
        self.emit("a", WorkerEventType.PAUSED)
        self.assertTrue(self.manager.resume("a"))
        # Existing active tasks still occupy both slots, so resume waits.
        self.assertEqual(len(self.factory.workers["a"]), 1)
        self.emit("b", WorkerEventType.COMPLETED)
        self.assertEqual(len(self.factory.workers["a"]), 2)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)

    def test_pause_all_pauses_waiting_and_requests_active(self):
        self.add("a", "b", "c")
        self.assertEqual(self.manager.pause_all(), 3)
        self.assertEqual(self.manager.get_task("c").status, DownloadStatus.PAUSED)
        self.assertEqual(self.factory.latest("a").pause_requests, 1)
        self.assertEqual(self.factory.latest("b").pause_requests, 1)
        self.emit("a", WorkerEventType.PAUSED)
        self.emit("b", WorkerEventType.PAUSED)
        self.assertEqual(self.manager.active_count, 0)
        self.assertEqual(self.manager.resume_all(), 3)
        self.assertEqual(self.manager.active_count, 2)
        self.assertEqual(self.manager.queue_ids, ("c",))

    def test_cancel_queued_marks_cancelled_and_cleans_partial(self):
        self.add("a", "b", "c")
        self.assertTrue(self.manager.cancel("c"))
        self.assertEqual(self.manager.get_task("c").status, DownloadStatus.CANCELLED)
        self.assertIn("c", self.cleaned)
        self.assertEqual(self.manager.queue_ids, ())

    def test_cancel_active_waits_for_worker_ack_and_then_cleans(self):
        self.add("a", "b", "c")
        self.assertTrue(self.manager.cancel("a"))
        self.assertEqual(self.factory.latest("a").cancel_requests, 1)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        self.emit("a", WorkerEventType.CANCELLED)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.CANCELLED)
        self.assertIn("a", self.cleaned)
        self.assertEqual(self.manager.active_ids, ("b", "c"))

    def test_cancel_precedes_a_late_pause_ack(self):
        self.add("a", "b")
        self.manager.pause("a")
        self.manager.cancel("a")
        self.assertFalse(self.emit("a", WorkerEventType.PAUSED))
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        self.emit("a", WorkerEventType.CANCELLED)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.CANCELLED)

    def test_cancel_all_cancels_waiting_and_requests_running(self):
        self.add("a", "b", "c")
        self.assertEqual(self.manager.cancel_all(), 3)
        self.assertEqual(self.manager.get_task("c").status, DownloadStatus.CANCELLED)
        self.assertEqual(self.factory.latest("a").cancel_requests, 1)
        self.emit("a", WorkerEventType.CANCELLED)
        self.emit("b", WorkerEventType.CANCELLED)
        self.assertEqual(self.manager.active_count, 0)
        self.assertCountEqual(self.cleaned, ["a", "b", "c"])

    def test_clear_queue_removes_only_queued_tasks(self):
        self.add("a", "b", "c")
        removed = self.manager.clear_queue()
        self.assertEqual(removed, ("c",))
        self.assertIsNone(self.manager.get_task("c"))
        self.assertIsNotNone(self.manager.get_task("a"))
        self.assertEqual(self.manager.active_count, 2)

    def test_remove_queued_task_does_not_remove_active_or_paused(self):
        self.add("a", "b", "c")
        self.assertFalse(self.manager.remove_queued("a"))
        self.assertTrue(self.manager.remove_queued("c"))
        self.assertIsNone(self.manager.get_task("c"))

    def test_retry_keeps_original_display_and_queue_position(self):
        self.manager.set_max_concurrent(1)
        self.add("a", "b", "c")
        self.emit("a", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("b",))
        self.emit("b", WorkerEventType.FAILED, error="temporary")
        self.assertEqual(self.manager.active_ids, ("c",))
        self.add("d")
        self.assertTrue(self.manager.retry("b"))
        # b retains its original position, ahead of d once c releases its slot.
        self.assertEqual(self.manager.queue_ids, ("b", "d"))
        self.emit("c", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("b",))
        retried = self.manager.get_task("b")
        self.assertEqual(retried.status, DownloadStatus.DOWNLOADING)
        self.assertEqual(retried.error, "")
        self.assertEqual(retried.progress, 0.0)

    def test_retry_many_preserves_task_order_and_settings(self):
        self.add("a", "b", "c")
        self.emit("a", WorkerEventType.FAILED, error="x")
        self.emit("b", WorkerEventType.FAILED, error="y")
        self.manager.set_max_concurrent(1)
        self.assertEqual(self.manager.retry_many(), 2)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.QUEUED)
        self.assertEqual(self.manager.get_task("b").status, DownloadStatus.QUEUED)
        self.assertEqual(self.manager.get_task("b").download_dir, "/tmp/downloads")
        self.emit("c", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        self.assertEqual(self.manager.get_task("b").status, DownloadStatus.QUEUED)

    def test_reorder_changes_only_relative_queue_order(self):
        self.add("a", "b", "c", "d")
        self.manager.reorder("d", 2)
        self.assertEqual(self.manager.queue_ids, ("d", "c"))
        self.emit("a", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("b", "d"))
        self.emit("b", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("d", "c"))

    def test_reorder_queued_changes_only_queued_subsequence(self):
        self.manager.set_max_concurrent(1)
        self.add("active", "b", "c", "d")

        self.assertEqual(self.manager.active_ids, ("active",))
        self.assertEqual(self.manager.queue_ids, ("b", "c", "d"))
        self.assertTrue(self.manager.reorder_queued("d", 0))
        self.assertEqual(self.manager.queue_ids, ("d", "b", "c"))
        self.assertEqual(self.manager.active_ids, ("active",))
        self.assertEqual(
            tuple(task.id for task in self.manager.all_tasks()),
            ("active", "d", "b", "c"),
        )
        self.emit("active", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("d",))
        self.assertEqual(self.manager.queue_ids, ("b", "c"))

    def test_reorder_queued_preserves_active_and_terminal_positions(self):
        self.manager.set_max_concurrent(1)
        self.add("done", "active", "b", "c")
        self.emit("done", WorkerEventType.COMPLETED)

        self.assertEqual(self.manager.active_ids, ("active",))
        self.assertEqual(self.manager.queue_ids, ("b", "c"))
        self.assertTrue(self.manager.reorder_queued("c", 0))
        self.assertEqual(
            tuple(task.id for task in self.manager.all_tasks()),
            ("done", "active", "c", "b"),
        )
        self.assertEqual(self.manager.active_ids, ("active",))

    def test_reorder_queued_rejects_nonqueued_tasks_and_bad_indexes(self):
        self.manager.set_max_concurrent(1)
        self.add("active", "waiting")

        self.assertFalse(self.manager.reorder_queued("active", 0))
        with self.assertRaises(IndexError):
            self.manager.reorder_queued("waiting", 1)
        with self.assertRaises(TypeError):
            self.manager.reorder_queued("waiting", True)

    def test_lowering_limit_does_not_interrupt_running_workers(self):
        self.add("a", "b", "c")
        self.manager.set_max_concurrent(1)
        self.assertEqual(self.manager.active_count, 2)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        self.emit("a", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("b",))
        self.assertEqual(self.manager.queue_ids, ("c",))
        self.emit("b", WorkerEventType.COMPLETED)
        self.assertEqual(self.manager.active_ids, ("c",))

    def test_concurrency_limit_validation(self):
        with self.assertRaises(ValueError):
            self.manager.set_max_concurrent(0)
        with self.assertRaises(ValueError):
            self.manager.set_max_concurrent(11)
        with self.assertRaises(TypeError):
            self.manager.set_max_concurrent(True)

    def test_duplicate_task_id_is_rejected(self):
        self.manager.add_task(self.task("a"))
        with self.assertRaises(DuplicateTaskError):
            self.manager.add_task(self.task("a"))

    def test_restore_requeues_active_tasks_and_preserves_explicit_pause(self):
        manager = QueueManager(self.factory, max_concurrent=1)
        restored = manager.restore_tasks((
            self.task("was-running", DownloadStatus.DOWNLOADING),
            self.task("was-paused", DownloadStatus.PAUSED),
            self.task("was-waiting", DownloadStatus.QUEUED),
        ))

        self.assertEqual(
            tuple(task.id for task in manager.all_tasks()),
            ("was-running", "was-paused", "was-waiting"),
        )
        self.assertEqual(manager.get_task("was-running").status, DownloadStatus.DOWNLOADING)
        self.assertEqual(manager.get_task("was-paused").status, DownloadStatus.PAUSED)
        self.assertEqual(manager.get_task("was-waiting").status, DownloadStatus.QUEUED)
        self.assertEqual(manager.active_ids, ("was-running",))
        self.assertEqual(manager.queue_ids, ("was-waiting",))
        self.assertEqual(len(restored), 3)

    def test_restore_is_atomic_when_duplicate_or_terminal_task_is_supplied(self):
        manager = QueueManager(self.factory)
        with self.assertRaises(DuplicateTaskError):
            manager.restore_tasks((self.task("same"), self.task("same")))
        self.assertEqual(manager.all_tasks(), ())

        with self.assertRaises(ValueError):
            manager.restore_tasks((self.task("completed", DownloadStatus.COMPLETED),))
        self.assertEqual(manager.all_tasks(), ())

    def test_non_queued_task_cannot_be_added(self):
        with self.assertRaises(ValueError):
            self.manager.add_task(self.task("a", DownloadStatus.PAUSED))

    def test_worker_start_error_marks_failed_and_advances_queue(self):
        self.factory.start_errors["a"] = RuntimeError("boom")
        self.add("a", "b")
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.FAILED)
        self.assertIn("boom", self.manager.get_task("a").error)
        self.assertEqual(self.manager.get_task("b").status, DownloadStatus.DOWNLOADING)

    def test_pause_requested_during_worker_start_is_delivered_after_start(self):
        factory = FakeWorkerFactory()
        holder = {}
        requested = {"done": False}

        def observe(event):
            if (
                not requested["done"]
                and event.type is QueueEventType.TASK_UPDATED
                and event.task is not None
                and event.task.status is DownloadStatus.DOWNLOADING
            ):
                requested["done"] = True
                holder["manager"].pause(event.task_id)

        manager = QueueManager(factory, on_event=observe)
        holder["manager"] = manager
        manager.add_task(self.task("a"))
        self.assertTrue(factory.latest("a").started)
        self.assertEqual(factory.latest("a").pause_requests, 1)
        self.assertEqual(manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        factory.latest("a").emit(WorkerEventType.PAUSED)
        self.assertEqual(manager.get_task("a").status, DownloadStatus.PAUSED)

    def test_cancel_requested_during_worker_start_is_delivered_after_start(self):
        factory = FakeWorkerFactory()
        holder = {}
        requested = {"done": False}

        def observe(event):
            if (
                not requested["done"]
                and event.type is QueueEventType.TASK_UPDATED
                and event.task is not None
                and event.task.status is DownloadStatus.DOWNLOADING
            ):
                requested["done"] = True
                holder["manager"].cancel(event.task_id)

        manager = QueueManager(factory, on_event=observe)
        holder["manager"] = manager
        manager.add_task(self.task("a"))
        self.assertTrue(factory.latest("a").started)
        self.assertEqual(factory.latest("a").cancel_requests, 1)
        factory.latest("a").emit(WorkerEventType.CANCELLED)
        self.assertEqual(manager.get_task("a").status, DownloadStatus.CANCELLED)

    def test_add_task_owns_a_deep_copy_of_metadata(self):
        source = self.task("a")
        source.extra_data["metadata"] = {"labels": ["original"]}
        self.manager.add_task(source)
        source.extra_data["metadata"]["labels"].append("mutated")
        self.assertEqual(
            self.manager.get_task("a").extra_data["metadata"]["labels"],
            ["original"],
        )

    def test_stale_event_from_released_worker_is_ignored(self):
        self.add("a")
        self.emit("a", WorkerEventType.COMPLETED)
        self.assertFalse(self.emit("a", WorkerEventType.PROGRESS, progress=0.9))

    def test_late_event_from_previous_run_is_ignored_after_resume(self):
        self.add("a", "b")
        old_worker = self.factory.latest("a")
        self.assertTrue(self.manager.pause("a"))
        old_worker.emit(WorkerEventType.PAUSED)
        self.assertTrue(self.manager.resume("a"))
        # b still occupies the other slot, so a remains queued until b ends.
        self.emit("b", WorkerEventType.COMPLETED)
        new_worker = self.factory.latest("a")
        self.assertIsNot(old_worker, new_worker)
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        self.assertFalse(old_worker.emit(WorkerEventType.COMPLETED, filepath="/tmp/stale.mp4"))
        self.assertEqual(self.manager.get_task("a").status, DownloadStatus.DOWNLOADING)
        self.assertTrue(new_worker.emit(WorkerEventType.COMPLETED, filepath="/tmp/current.mp4"))
        self.assertEqual(self.manager.get_task("a").filepath, "/tmp/current.mp4")

    def test_observer_exception_does_not_break_queue(self):
        factory = FakeWorkerFactory()
        manager = QueueManager(factory, on_event=lambda _event: (_ for _ in ()).throw(RuntimeError("observer")))
        with self.assertLogs("ahs_mediadl.core.queue_manager", level="ERROR"):
            manager.add_task(self.task("a"))
        self.assertEqual(manager.get_task("a").status, DownloadStatus.DOWNLOADING)

    def test_cleanup_failure_is_reported_not_fatal(self):
        events = []
        factory = FakeWorkerFactory()
        manager = QueueManager(
            factory,
            partial_cleanup=lambda _task: (_ for _ in ()).throw(OSError("cannot delete")),
            on_event=events.append,
        )
        manager.add_task(self.task("a"))
        manager.cancel("a")
        with self.assertLogs("ahs_mediadl.core.queue_manager", level="ERROR"):
            factory.latest("a").emit(WorkerEventType.CANCELLED)
        self.assertTrue(any(event.type is QueueEventType.CLEANUP_ERROR for event in events))
        self.assertEqual(manager.get_task("a").status, DownloadStatus.CANCELLED)


    def test_remove_terminal_failed_task_cleans_partials_and_forgets_task(self):
        self.add("a", "b")
        self.emit("a", WorkerEventType.FAILED, error="network failed")

        self.assertTrue(self.manager.remove_terminal("a"))
        self.assertIsNone(self.manager.get_task("a"))
        self.assertEqual(self.cleaned, ["a"])
        self.assertTrue(any(
            event.type is QueueEventType.TASK_REMOVED and event.task_id == "a"
            for event in self.events
        ))
        self.assertEqual(self.manager.active_ids, ("b",))

    def test_remove_terminal_refuses_live_and_completed_tasks(self):
        self.add("active")
        self.assertFalse(self.manager.remove_terminal("active"))
        self.emit("active", WorkerEventType.COMPLETED, filepath="/tmp/active.mp4")
        self.assertFalse(self.manager.remove_terminal("active"))
        self.assertIsNotNone(self.manager.get_task("active"))

    def test_invalid_worker_event_is_rejected(self):
        self.add("a")
        with self.assertRaises(TypeError):
            self.manager.handle_worker_event("completed")


if __name__ == "__main__":
    unittest.main()
