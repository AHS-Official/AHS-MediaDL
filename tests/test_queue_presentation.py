from __future__ import annotations

import unittest

from ahs_mediadl.ui.queue_presentation import sort_items, status_counts, title_matches_query


class QueuePresentationTests(unittest.TestCase):
    def setUp(self):
        self.items = [
            {"id": "later", "status": "queued", "created_at": 30},
            {"id": "earlier-queued", "status": "queued", "created_at": 3},
            {"id": "done-old", "status": "completed", "created_at": 10, "finished_at": 15},
            {"id": "failed", "status": "failed", "created_at": 20},
            {"id": "running", "status": "downloading", "created_at": 5},
            {"id": "done-new", "status": "completed", "created_at": 12, "finished_at": 40},
            {"id": "paused", "status": "paused", "created_at": 25},
            {"id": "interrupted", "status": "interrupted", "created_at": 35},
        ]

    def test_counts_group_all_expected_statuses(self):
        self.assertEqual(
            status_counts(self.items),
            {"all": 8, "downloading": 4, "completed": 2, "failed": 2},
        )

    def test_queued_slots_follow_manager_order_without_moving_other_cards(self):
        ordered = sort_items(
            self.items,
            ["later", "earlier-queued", "running", "paused", "done-old", "done-new", "failed"],
        )
        self.assertEqual(
            [item["id"] for item in ordered],
            ["later", "running", "done-old", "done-new", "failed", "paused", "earlier-queued", "interrupted"],
        )

    def test_restored_older_history_stays_before_new_live_tasks(self):
        items = [
            {"id": "new-live", "status": "queued", "created_at": 100},
            {"id": "old-history", "status": "interrupted", "created_at": 10},
        ]
        ordered = sort_items(items, ["new-live"])
        self.assertEqual([item["id"] for item in ordered], ["old-history", "new-live"])

    def test_completed_filter_is_newest_completion_first(self):
        completed = [item for item in self.items if item["status"] == "completed"]
        ordered = sort_items(completed, filter_key="completed")
        self.assertEqual([item["id"] for item in ordered], ["done-new", "done-old"])

    def test_title_search_is_case_insensitive_and_does_not_search_url(self):
        item = {"title": "A Great Video", "url": "https://example.invalid/other"}
        self.assertTrue(title_matches_query(item, "great"))
        self.assertTrue(title_matches_query(item, " GREAT "))
        self.assertFalse(title_matches_query(item, "example.invalid"))
        self.assertTrue(title_matches_query(item, ""))


if __name__ == "__main__":
    unittest.main()
