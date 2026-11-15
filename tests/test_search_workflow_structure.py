"""Structural checks for search and inspection worker orchestration."""

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestSearchWorkflowStructure(unittest.TestCase):
    def setUp(self):
        self.page_source = (ROOT / "gui/pages/search_page.py").read_text(encoding="utf-8")
        self.controller_source = (
            ROOT / "gui/controllers/search_workflow_controller.py"
        ).read_text(encoding="utf-8")
        self.page_tree = ast.parse(self.page_source)
        self.controller_tree = ast.parse(self.controller_source)

    def test_workflow_controller_owns_worker_creation_and_state(self):
        classes = {
            node.name: node
            for node in self.controller_tree.body
            if isinstance(node, ast.ClassDef)
        }
        self.assertIn("SearchWorkflowController", classes)
        methods = {
            node.name
            for node in classes["SearchWorkflowController"].body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertTrue(
            {
                "cancel_active_workers",
                "start_inspection",
                "start_search",
                "_cancel_worker",
            }.issubset(methods)
        )
        self.assertIn("InspectWorker", self.controller_source)
        self.assertIn("SearchWorker", self.controller_source)

    def test_search_page_delegates_worker_creation(self):
        page_class = next(
            node for node in self.page_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "SearchPage"
        )
        methods = {
            node.name: ast.unparse(node)
            for node in page_class.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertNotIn("InspectWorker", self.page_source)
        self.assertNotIn("SearchWorker", self.page_source)
        self.assertIn("search_workflow_controller.start_inspection(url)", methods["inspect_url"])
        self.assertIn(
            "search_workflow_controller.start_inspection(urls)",
            methods["inspect_custom_links"],
        )
        self.assertIn(
            "search_workflow_controller.start_search(query)",
            methods["perform_search"],
        )
        self.assertIn(
            "search_workflow_controller.start_search(append=True)",
            methods["load_more_results"],
        )

    def test_search_offsets_and_query_are_not_owned_by_the_page(self):
        for attribute in ("self.current_query", "self.video_offset", "self.playlist_offset"):
            self.assertNotIn(attribute, self.page_source)
        for attribute in ("self.current_query", "self.video_offset", "self.playlist_offset"):
            self.assertIn(attribute, self.controller_source)

    def test_search_results_controller_does_not_own_worker_references(self):
        source = (ROOT / "gui/controllers/search_results_controller.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("page.search_worker", source)


if __name__ == "__main__":
    unittest.main()
