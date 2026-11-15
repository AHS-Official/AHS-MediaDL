"""Structural tests for the split card-widget modules."""

import ast
from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _top_level_classes(relative_path):
    source = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    return {
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }


class TestCardsStructure(unittest.TestCase):
    def test_each_card_has_a_dedicated_module(self):
        expected = {
            "gui/components/download_card.py": "DownloadCard",
            "gui/components/history_card.py": "HistoryCard",
            "gui/components/search_result_card.py": "SearchResultCard",
        }
        for path, class_name in expected.items():
            with self.subTest(path=path):
                self.assertEqual(_top_level_classes(path), {class_name})

    def test_cards_module_is_a_compatibility_facade(self):
        source = (PROJECT_ROOT / "gui/components/cards.py").read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
        self.assertFalse(
            any(isinstance(node, ast.ClassDef) for node in tree.body),
            "Card implementations must stay in their dedicated modules.",
        )
        imported_names = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        self.assertEqual(
            imported_names,
            {"DownloadCard", "HistoryCard", "SearchResultCard"},
        )

    def test_all_legacy_card_names_are_exported(self):
        source = (PROJECT_ROOT / "gui/components/cards.py").read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
        all_assignment = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "__all__"
                for target in node.targets
            )
        )
        exported = ast.literal_eval(all_assignment.value)
        self.assertEqual(
            set(exported),
            {"DownloadCard", "HistoryCard", "SearchResultCard"},
        )


if __name__ == "__main__":
    unittest.main()
