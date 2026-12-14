from __future__ import annotations

import unittest

from ahs_mediadl.ui.queue_presentation import history_view_items


class HistoryViewPresentationTests(unittest.TestCase):
    def setUp(self):
        self.items = [
            {"id": "old", "status": "completed", "title": "Old video", "finished_at": 10},
            {"id": "failed", "status": "failed", "title": "Failed video", "finished_at": 30},
            {"id": "new", "status": "completed", "title": "New video", "finished_at": 20},
            {"id": "active", "status": "downloading", "title": "Active video"},
        ]

    def test_history_view_contains_only_completed_archive_items(self):
        self.assertEqual(
            [item["id"] for item in history_view_items(self.items)],
            ["new", "old"],
        )

    def test_history_view_search_matches_titles(self):
        self.assertEqual(
            [item["id"] for item in history_view_items(self.items, "old")],
            ["old"],
        )

    def test_history_view_does_not_match_urls(self):
        items = [{
            "id": "one", "status": "completed", "title": "Video",
            "url": "https://example.test/special-name", "finished_at": 1,
        }]
        self.assertEqual(history_view_items(items, "special-name"), [])

    def test_empty_history_query_returns_empty_list(self):
        self.assertEqual(history_view_items([], ""), [])


if __name__ == "__main__":
    unittest.main()
