from __future__ import annotations

import unittest

from ahs_mediadl.ui.history_actions import (
    completed_history_ids,
    eligible_history_ids,
    remove_history_records,
    selected_completed_records,
)


class HistoryActionTests(unittest.TestCase):
    def setUp(self):
        self.items = [
            {"id": "done", "status": "completed", "filepath": "/tmp/done.mp4"},
            {"id": "failed", "status": "failed"},
            {"id": "queued", "status": "queued"},
            {"id": "paused", "status": "paused"},
            {"id": "cancelled", "status": "cancelled"},
        ]

    def test_eligible_ids_exclude_live_tasks(self):
        self.assertEqual(eligible_history_ids(self.items), {"done", "failed", "cancelled"})

    def test_completed_history_ids_exclude_failed_and_cancelled_records(self):
        self.assertEqual(completed_history_ids(self.items), {"done"})

    def test_completed_bulk_selection_ignores_live_and_noncompleted(self):
        chosen = selected_completed_records(self.items, {"done", "failed", "queued"})
        self.assertEqual([item["id"] for item in chosen], ["done"])

    def test_remove_history_never_removes_active_or_paused_tasks(self):
        remaining, removed = remove_history_records(self.items, {"done", "queued", "paused"})
        self.assertEqual([item["id"] for item in removed], ["done"])
        self.assertEqual({item["id"] for item in remaining}, {"failed", "queued", "paused", "cancelled"})

    def test_clear_all_terminal_history_leaves_live_queue_items(self):
        remaining, removed = remove_history_records(self.items, eligible_history_ids(self.items))
        self.assertEqual({item["id"] for item in removed}, {"done", "failed", "cancelled"})
        self.assertEqual({item["id"] for item in remaining}, {"queued", "paused"})


if __name__ == "__main__":
    unittest.main()
