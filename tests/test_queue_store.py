"""Tests for durable queue snapshot storage and recovery scheduling."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest

from ahs_mediadl.core.models import DownloadStatus, DownloadTask
from ahs_mediadl.core.queue_manager import QueueManager
from ahs_mediadl.services.queue_persistence import QueuePersistence
from ahs_mediadl.storage.migrations import StorageSchemaError, UnsupportedSchemaVersionError
from ahs_mediadl.storage.queue_store import QueueStore


class ImmediateWorker:
    def __init__(self, callback):
        self.callback = callback

    def start(self):
        pass

    def request_pause(self):
        pass

    def request_cancel(self):
        pass


class HoldingWorker:
    def __init__(self, callback):
        self.callback = callback

    def start(self):
        pass

    def request_pause(self):
        pass

    def request_cancel(self):
        pass


class QueueStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = os.path.join(self.temp_dir.name, "queue.json")
        self.store = QueueStore(self.path)

    @staticmethod
    def task(task_id, status=DownloadStatus.QUEUED):
        return DownloadTask(
            id=task_id,
            url=f"https://example.invalid/{task_id}",
            title=task_id,
            download_dir="/tmp/downloads",
            status=status,
            extra_data={"thumbnail_url": f"https://img.invalid/{task_id}.jpg"},
        )

    def test_missing_queue_file_returns_empty_list(self):
        self.assertEqual(self.store.load(), [])

    def test_round_trip_preserves_order_metadata_and_only_recoverable_tasks(self):
        tasks = [
            self.task("first", DownloadStatus.DOWNLOADING),
            self.task("paused", DownloadStatus.PAUSED),
            self.task("done", DownloadStatus.COMPLETED),
            self.task("waiting", DownloadStatus.QUEUED),
        ]
        self.store.save(tasks)
        loaded = self.store.load()
        self.assertEqual([item["id"] for item in loaded], ["first", "paused", "waiting"])
        self.assertEqual(loaded[0]["status"], "downloading")
        self.assertEqual(loaded[1]["status"], "paused")
        self.assertEqual(loaded[0]["thumbnail_url"], "https://img.invalid/first.jpg")
        self.assertFalse(loaded[0]["cancel_requested"])

    def test_future_schema_is_rejected_without_overwriting_file(self):
        payload = {"schema_version": 45, "tasks": []}
        with open(self.path, "w", encoding="utf-8") as stream:
            json.dump(payload, stream)
        with self.assertRaises(UnsupportedSchemaVersionError):
            self.store.load()
        with open(self.path, encoding="utf-8") as stream:
            self.assertEqual(json.load(stream), payload)

    def test_malformed_json_is_rejected_without_changing_file(self):
        original = b"{invalid queue json"
        with open(self.path, "wb") as stream:
            stream.write(original)
        with self.assertRaises(StorageSchemaError):
            self.store.load()
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_duplicate_task_ids_are_rejected_before_write(self):
        with self.assertRaises(ValueError):
            self.store.save([self.task("same"), self.task("same")])
        self.assertFalse(os.path.exists(self.path))

    def test_queue_persistence_flushes_latest_snapshot(self):
        manager = QueueManager(lambda task, callback: ImmediateWorker(callback), max_concurrent=1)
        manager.add_task(self.task("one"))
        manager.add_task(self.task("two"))
        persistence = QueuePersistence(manager, self.store, delay_seconds=30)
        persistence.schedule_save()
        persistence.flush()
        self.assertEqual([item["id"] for item in self.store.load()], ["one", "two"])
        persistence.close()

    def test_close_flushes_and_prevents_later_scheduled_writes(self):
        manager = QueueManager(lambda task, callback: ImmediateWorker(callback), max_concurrent=1)
        manager.add_task(self.task("before-close"))
        persistence = QueuePersistence(manager, self.store, delay_seconds=30)
        persistence.schedule_save()
        persistence.close()
        manager.add_task(self.task("after-close"))
        persistence.schedule_save()
        self.assertEqual([item["id"] for item in self.store.load()], ["before-close"])

    def test_suspension_preserves_existing_snapshot(self):
        self.store.save([self.task("preserve")])
        with open(self.path, "rb") as stream:
            original = stream.read()
        manager = QueueManager(lambda task, callback: ImmediateWorker(callback))
        manager.add_task(self.task("new"))
        persistence = QueuePersistence(manager, self.store, delay_seconds=30)
        persistence.suspend()
        persistence.schedule_save()
        persistence.flush()
        persistence.close()
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), original)

    def test_saved_queue_restores_reordered_fifo_and_paused_state(self):
        source = QueueManager(lambda _task, callback: HoldingWorker(callback), max_concurrent=1)
        source.add_task(self.task("active", DownloadStatus.QUEUED))
        source.add_task(self.task("waiting-a"))
        source.add_task(self.task("waiting-b"))
        source.add_task(self.task("waiting-c"))
        source.add_task(self.task("paused"))
        source.pause("waiting-a")
        source.pause("paused")
        source.reorder_queued("waiting-c", 0)
        self.store.save(source.all_tasks())

        restored = QueueManager(lambda _task, callback: HoldingWorker(callback), max_concurrent=1)
        recovered = [DownloadTask.from_dict(item) for item in self.store.load()]
        restored.restore_tasks(recovered)

        self.assertEqual(
            tuple(task.id for task in restored.all_tasks()),
            ("active", "waiting-a", "waiting-c", "waiting-b", "paused"),
        )
        self.assertEqual(restored.active_ids, ("active",))
        self.assertEqual(restored.queue_ids, ("waiting-c", "waiting-b"))
        self.assertEqual(restored.get_task("waiting-a").status, DownloadStatus.PAUSED)
        self.assertEqual(restored.get_task("paused").status, DownloadStatus.PAUSED)

    def test_debounced_timer_eventually_writes_snapshot(self):
        manager = QueueManager(lambda task, callback: ImmediateWorker(callback), max_concurrent=1)
        manager.add_task(self.task("timer-task"))
        persistence = QueuePersistence(manager, self.store, delay_seconds=0.02)
        persistence.schedule_save()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not os.path.exists(self.path):
            time.sleep(0.01)
        persistence.close()
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual([item["id"] for item in self.store.load()], ["timer-task"])

    def test_repeated_progress_schedules_do_not_postpone_pending_snapshot(self):
        manager = QueueManager(lambda task, callback: ImmediateWorker(callback), max_concurrent=1)
        manager.add_task(self.task("throttle-task"))
        persistence = QueuePersistence(manager, self.store, delay_seconds=30)
        persistence.schedule_save()
        first_timer = persistence._timer
        persistence.schedule_save()
        self.assertIs(persistence._timer, first_timer)
        persistence.close()


if __name__ == "__main__":
    unittest.main()
