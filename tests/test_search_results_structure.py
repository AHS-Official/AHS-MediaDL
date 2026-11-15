"""Structural checks for the search-results controller boundary."""

import ast
from pathlib import Path
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestSearchResultsStructure(unittest.TestCase):
    def setUp(self):
        self.page_source = (
            PROJECT_ROOT / "gui" / "pages" / "search_page.py"
        ).read_text(encoding="utf-8")
        self.controller_source = (
            PROJECT_ROOT / "gui" / "controllers" / "search_results_controller.py"
        ).read_text(encoding="utf-8")
        self.page_tree = ast.parse(self.page_source)
        self.controller_tree = ast.parse(self.controller_source)

    def test_results_lifecycle_is_owned_by_controller(self):
        classes = {
            node.name: node
            for node in self.controller_tree.body
            if isinstance(node, ast.ClassDef)
        }
        self.assertIn("SearchResultsController", classes)
        methods = {
            node.name
            for node in classes["SearchResultsController"].body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertTrue(
            {
                "on_search_success",
                "on_load_more_success",
                "append_cards",
                "schedule_thumbnails",
                "invalidate_thumbnails",
                "on_search_error",
                "on_search_finished",
                "clear_results",
            }.issubset(methods)
        )

    def test_search_page_delegates_worker_signals_to_controller(self):
        page_class = next(
            node for node in self.page_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "SearchPage"
        )
        page_methods = {
            node.name: node
            for node in page_class.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertIn("search_results_controller", self.page_source)
        self.assertNotIn("def _append_search_cards(", self.page_source)
        self.assertNotIn("def _schedule_search_thumbnails(", self.page_source)
        self.assertIn(
            "self.search_workflow_controller.start_search(query)",
            ast.unparse(page_methods["perform_search"]),
        )
        self.assertNotIn("ThumbnailRunnable", self.page_source)
        self.assertNotIn("_thumb_queue", self.page_source)
        self.assertNotIn("QThreadPool", self.page_source)

    def test_worker_lifecycle_is_delegated_to_search_workflow_controller(self):
        self.assertIn(
            "self.search_workflow_controller.cancel_active_workers()",
            self.page_source,
        )
        self.assertNotIn("InspectWorker", self.page_source)
        self.assertNotIn("SearchWorker", self.page_source)


if __name__ == "__main__":
    unittest.main()
