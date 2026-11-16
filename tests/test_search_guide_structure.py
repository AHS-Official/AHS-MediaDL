"""Structural checks for the extracted search guide dashboard."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestSearchGuideStructure(unittest.TestCase):
    def setUp(self):
        self.page_source = (ROOT / "gui/pages/search_page.py").read_text(encoding="utf-8")
        self.widget_source = (ROOT / "gui/components/search_guide.py").read_text(encoding="utf-8")
        self.page_tree = ast.parse(self.page_source)
        self.widget_tree = ast.parse(self.widget_source)

    def test_dashboard_widget_owns_its_ui_theme_and_translation(self):
        widget_class = next(
            node
            for node in self.widget_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "SearchGuideWidget"
        )
        methods = {node.name for node in widget_class.body if isinstance(node, ast.FunctionDef)}
        self.assertTrue(
            {
                "_build_ui",
                "check_clipboard_link",
                "update_icon_colors",
                "update_theme",
                "retranslate_ui",
            }.issubset(methods)
        )

    def test_search_page_composes_dashboard_and_connects_actions(self):
        page_class = next(
            node
            for node in self.page_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "SearchPage"
        )
        init_ui = next(
            node
            for node in page_class.body
            if isinstance(node, ast.FunctionDef) and node.name == "initUI"
        )
        source = ast.unparse(init_ui)
        self.assertIn("SearchGuideWidget", source)
        self.assertIn("quick_paste_requested.connect", source)
        self.assertIn("quick_search_requested.connect", source)
        self.assertIn("quick_settings_requested.connect", source)
        self.assertIn("platform_selected.connect", source)
        self.assertIn("clipboard_link_requested.connect", source)

    def test_dashboard_ui_is_not_built_inside_search_page(self):
        self.assertNotIn("QGridLayout", self.page_source)
        self.assertNotIn("def update_guide_theme(", self.page_source)
        self.assertNotIn("def on_clipboard_card_clicked(", self.page_source)
        for obsolete_attribute in (
            "guide_welcome_title",
            "btn_quick_paste",
            "btn_quick_search",
            "btn_quick_settings",
            "platform_cards",
        ):
            self.assertNotIn(obsolete_attribute, self.page_source)

    def test_theme_and_language_updates_are_delegated_to_dashboard(self):
        page_class = next(
            node
            for node in self.page_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "SearchPage"
        )
        methods = {
            node.name: ast.unparse(node)
            for node in page_class.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertIn(
            "self.guide_dashboard.update_icon_colors(icon_color)", methods["update_icon_colors"]
        )
        self.assertIn("self.guide_dashboard.update_theme()", methods["update_accent_colors"])
        self.assertIn("self.guide_dashboard.retranslate_ui()", methods["retranslate_ui"])


if __name__ == "__main__":
    unittest.main()
