"""Structural tests for the active card-widget compatibility exports."""

import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestCardsStructure(unittest.TestCase):
    def test_cards_facade_exports_only_active_card_widgets(self):
        source = (PROJECT_ROOT / "gui/components/cards.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported_names = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        self.assertEqual(imported_names, {"DownloadCard", "HistoryCard"})

        all_assignment = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets)
        )
        self.assertEqual(set(ast.literal_eval(all_assignment.value)), {"DownloadCard", "HistoryCard"})


if __name__ == "__main__":
    unittest.main()
