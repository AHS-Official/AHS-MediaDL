"""Structural checks for history page/dialog responsibility boundaries."""

import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HISTORY_PAGE = PROJECT_ROOT / "gui/pages/history_page.py"
HISTORY_DIALOGS = PROJECT_ROOT / "gui/components/dialogs/history_dialogs.py"


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _classes(tree: ast.Module) -> dict[str, ast.ClassDef]:
    return {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}


class TestHistoryDialogSeparation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page_tree = _parse(HISTORY_PAGE)
        cls.dialog_tree = _parse(HISTORY_DIALOGS)

    def test_history_page_contains_only_the_page_class(self):
        self.assertEqual(set(_classes(self.page_tree)), {"HistoryPage"})

    def test_history_dialogs_have_a_dedicated_component_module(self):
        self.assertEqual(
            set(_classes(self.dialog_tree)),
            {"DeleteConfirmDialog", "DetailsDialog"},
        )

    def test_history_page_imports_dialogs_from_the_dialog_component_module(self):
        imports = {
            node.module: {alias.name for alias in node.names}
            for node in self.page_tree.body
            if isinstance(node, ast.ImportFrom)
        }
        self.assertEqual(
            imports.get("gui.components.dialogs.history_dialogs"),
            {"DeleteConfirmDialog", "DetailsDialog"},
        )

    def test_history_dialog_module_does_not_depend_on_history_page(self):
        imported_modules = {
            node.module for node in self.dialog_tree.body if isinstance(node, ast.ImportFrom)
        }
        self.assertNotIn("gui.pages.history_page", imported_modules)

    def test_history_page_imports_icon_renderer_used_by_empty_state(self):
        imports = {
            node.module: {alias.name for alias in node.names}
            for node in self.page_tree.body
            if isinstance(node, ast.ImportFrom)
        }
        self.assertIn("get_colored_icon", imports.get("gui.icons", set()))

    def test_details_dialog_uses_injected_theme_manager_for_fallback_icons(self):
        details_dialog = _classes(self.dialog_tree)["DetailsDialog"]
        theme_color_calls = [
            node
            for node in ast.walk(details_dialog)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get_theme_color"
        ]
        self.assertGreaterEqual(len(theme_color_calls), 2)
        self.assertTrue(
            all(
                isinstance(call.func.value, ast.Attribute)
                and isinstance(call.func.value.value, ast.Name)
                and call.func.value.value.id == "self"
                and call.func.value.attr == "theme_manager"
                for call in theme_color_calls
            )
        )
        self.assertFalse(
            any(
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "self"
                and node.attr == "main_app"
                for node in ast.walk(details_dialog)
            ),
            "DetailsDialog must not access an undefined self.main_app attribute.",
        )


if __name__ == "__main__":
    unittest.main()
