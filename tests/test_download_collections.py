from __future__ import annotations

import os
import tempfile
import unittest

from ahs_mediadl.core.download_collections import (
    DownloadHistory, DownloadSession, legacy_unfinished_session_items,
)
from ahs_mediadl.storage.history_store import HistoryStore


class DownloadSessionTests(unittest.TestCase):
    def test_new_session_starts_empty(self):
        session = DownloadSession()
        self.assertEqual(session.items, [])

    def test_upsert_keeps_one_session_item_per_id(self):
        session = DownloadSession()
        session.upsert({"id": "one", "status": "queued", "title": "First"})
        session.upsert({"id": "one", "status": "downloading", "progress": 42})

        self.assertEqual(len(session.items), 1)
        self.assertEqual(session.items[0]["status"], "downloading")
        self.assertEqual(session.items[0]["title"], "First")
        self.assertEqual(session.items[0]["progress"], 42)

    def test_upsert_preserves_existing_list_reference(self):
        session = DownloadSession()
        items_reference = session.items
        session.upsert({"id": "one", "status": "queued"})
        session.remove({"one"})
        self.assertIs(session.items, items_reference)
        self.assertEqual(items_reference, [])

    def test_restored_tasks_can_be_added_without_reordering(self):
        session = DownloadSession()
        session.upsert({"id": "first", "status": "queued"}, prepend=False)
        session.upsert({"id": "second", "status": "paused"}, prepend=False)
        self.assertEqual([item["id"] for item in session.items], ["first", "second"])

    def test_remove_only_removes_requested_session_items(self):
        session = DownloadSession([
            {"id": "one", "status": "completed"},
            {"id": "two", "status": "queued"},
        ])
        removed = session.remove({"one"})
        self.assertEqual([item["id"] for item in removed], ["one"])
        self.assertEqual([item["id"] for item in session.items], ["two"])


class LegacyHistoryMigrationTests(unittest.TestCase):
    def test_old_unfinished_items_become_interrupted_session_items(self):
        migrated = legacy_unfinished_session_items([
            {"id": "active", "status": "downloading", "title": "Active"},
            {"id": "queued", "status": "queued"},
            {"id": "done", "status": "completed"},
            {"id": "failed", "status": "failed"},
            {"status": "paused", "title": "Missing ID"},
        ])
        self.assertEqual([item["id"] for item in migrated], ["active", "queued"])
        self.assertTrue(all(item["status"] == "interrupted" for item in migrated))
        self.assertTrue(all(item["cancel_requested"] is False for item in migrated))


class DownloadHistoryTests(unittest.TestCase):
    def test_history_load_keeps_only_completed_items(self):
        history = DownloadHistory([
            {"id": "done", "status": "completed"},
            {"id": "failed", "status": "failed"},
            {"id": "queued", "status": "queued"},
        ])
        self.assertEqual([item["id"] for item in history.items], ["done"])

    def test_completed_item_is_recorded_without_touching_session(self):
        session = DownloadSession()
        history = DownloadHistory()
        task = {"id": "done", "status": "completed", "title": "Finished"}

        session.upsert(task)
        self.assertTrue(history.record_completed(task))

        self.assertEqual([item["id"] for item in session.items], ["done"])
        self.assertEqual([item["id"] for item in history.items], ["done"])
        session.items[0]["title"] = "Changed in session"
        self.assertEqual(history.items[0]["title"], "Finished")

    def test_failed_or_active_items_are_not_archived(self):
        history = DownloadHistory()
        self.assertFalse(history.record_completed({"id": "failed", "status": "failed"}))
        self.assertFalse(history.record_completed({"id": "queued", "status": "queued"}))
        self.assertEqual(history.items, [])

    def test_recording_same_completed_task_twice_does_not_duplicate(self):
        history = DownloadHistory()
        history.record_completed({"id": "done", "status": "completed", "progress": 100})
        history.record_completed({"id": "done", "status": "completed", "filepath": "/tmp/done.mp4"})

        self.assertEqual(len(history.items), 1)
        self.assertEqual(history.items[0]["progress"], 100)
        self.assertEqual(history.items[0]["filepath"], "/tmp/done.mp4")

    def test_history_clear_does_not_mutate_session(self):
        session = DownloadSession([{"id": "done", "status": "completed"}])
        history = DownloadHistory([{"id": "done", "status": "completed"}])

        removed = history.clear()

        self.assertEqual([item["id"] for item in removed], ["done"])
        self.assertEqual([item["id"] for item in session.items], ["done"])
        self.assertEqual(history.items, [])

    def test_completed_history_survives_while_a_new_session_starts_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            store = HistoryStore(os.path.join(directory, "history.json"))
            first_session = DownloadSession()
            first_history = DownloadHistory()
            completed = {"id": "done", "status": "completed", "title": "Finished"}

            first_session.upsert(completed)
            first_history.record_completed(completed)
            store.save(first_history.items)

            next_session = DownloadSession()
            next_history = DownloadHistory(store.load())

            self.assertEqual(next_session.items, [])
            self.assertEqual([item["id"] for item in next_history.items], ["done"])

    def test_history_ignores_records_without_ids(self):
        history = DownloadHistory([{"status": "completed", "title": "No ID"}])
        self.assertEqual(history.items, [])


if __name__ == "__main__":
    unittest.main()
