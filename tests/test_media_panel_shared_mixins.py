"""Tests for shared behavior extracted from media preview panels."""

import ast
import unittest
from pathlib import Path
from unittest.mock import patch

from gui.components import media_panel_mixins
from gui.components.media_panel_mixins import MediaPanelSharedMixin

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHARED_METHODS = {
    "_load_remember_state",
    "_on_cancel_clicked",
    "_on_download_clicked",
    "_apply_tab_styles",
}


class FakeControl:
    def __init__(self, checked=False):
        self.checked = checked
        self.stylesheet = None
        self.icon = None
        self.pixmap = None

    def setStyleSheet(self, value):
        self.stylesheet = value

    def setIcon(self, value):
        self.icon = value

    def setPixmap(self, value):
        self.pixmap = value

    def isChecked(self):
        return self.checked

    def setChecked(self, value):
        self.checked = value


class FakeIcon:
    def pixmap(self, *_args):
        return "fake-pixmap"


class FakeThemeManager:
    def is_dark(self):
        return True

    def get_actual_theme(self):
        return "dark"

    def get_accent_hex(self):
        return "#f97316"

    def get_accent_palette(self):
        return {"accent": "#f97316", "accent_hover": "#ea580c"}


class FakeSettings:
    def get(self, key, default=None):
        self.last_request = (key, default)
        return True


class TestMediaPanelSharedMixins(unittest.TestCase):
    def test_concrete_panels_inherit_shared_mixin_without_duplicate_methods(self):
        for relative_path, class_name in (
            ("gui/components/single_video_panel.py", "SingleVideoPanel"),
            ("gui/components/playlist_panel.py", "PlaylistPanel"),
        ):
            tree = ast.parse((PROJECT_ROOT / relative_path).read_text(encoding="utf-8"))
            panel = next(
                node
                for node in tree.body
                if isinstance(node, ast.ClassDef) and node.name == class_name
            )
            base_names = {base.id for base in panel.bases if isinstance(base, ast.Name)}
            self.assertIn("MediaPanelSharedMixin", base_names)
            defined_methods = {
                node.name for node in panel.body if isinstance(node, ast.FunctionDef)
            }
            self.assertTrue(SHARED_METHODS.isdisjoint(defined_methods))

            update_theme = next(
                node
                for node in panel.body
                if isinstance(node, ast.FunctionDef) and node.name == "update_theme"
            )
            shared_theme_calls = [
                node
                for node in ast.walk(update_theme)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "_apply_shared_visual_theme"
            ]
            self.assertEqual(len(shared_theme_calls), 1)

    def test_shared_visual_theme_applies_common_controls(self):
        panel = MediaPanelSharedMixin()
        panel.main_app = type("FakeApp", (), {"theme_manager": FakeThemeManager()})()
        panel.is_dialog = False
        for name in (
            "hero_card",
            "badge_frame",
            "divider_top",
            "divider_bottom",
            "folder_path_input",
            "folder_change_btn",
            "cancel_btn",
            "download_btn",
            "title_label",
            "folder_header_lbl",
            "remember_choice_cb",
            "folder_header_icon",
            "tab_container",
        ):
            setattr(panel, name, FakeControl())
        panel.tab_video_btn = FakeControl(checked=True)
        panel.tab_audio_btn = FakeControl(checked=False)
        badge_label = FakeControl()

        with patch.object(media_panel_mixins, "get_colored_icon", return_value=FakeIcon()):
            result = panel._apply_shared_visual_theme(badge_label)

        self.assertTrue(result[0])
        self.assertEqual(result[1], "#f97316")
        self.assertIn("#0d1527", panel.hero_card.stylesheet)
        self.assertIn("#f97316", badge_label.stylesheet)
        self.assertIsNotNone(panel.folder_path_input.stylesheet)
        self.assertIsNotNone(panel.folder_change_btn.stylesheet)
        self.assertIsNotNone(panel.cancel_btn.stylesheet)
        self.assertIsNotNone(panel.download_btn.stylesheet)
        self.assertIsNotNone(panel.folder_header_icon.pixmap)
        self.assertIsNotNone(panel.cancel_btn.icon)
        self.assertIsNotNone(panel.download_btn.icon)
        self.assertIn("#ffffff", panel.tab_video_btn.stylesheet)
        self.assertIn("transparent", panel.tab_audio_btn.stylesheet)

    def test_dialog_mode_keeps_hero_card_transparent(self):
        panel = MediaPanelSharedMixin()
        panel.main_app = type("FakeApp", (), {"theme_manager": FakeThemeManager()})()
        panel.is_dialog = True
        for name in (
            "hero_card",
            "badge_frame",
            "divider_top",
            "folder_path_input",
            "folder_change_btn",
            "cancel_btn",
            "download_btn",
            "title_label",
            "folder_header_lbl",
            "remember_choice_cb",
            "folder_header_icon",
            "tab_container",
        ):
            setattr(panel, name, FakeControl())
        panel.tab_video_btn = FakeControl(checked=True)
        panel.tab_audio_btn = FakeControl()
        with patch.object(media_panel_mixins, "get_colored_icon", return_value=FakeIcon()):
            panel._apply_shared_visual_theme(FakeControl())
        self.assertIn("background-color: transparent", panel.hero_card.stylesheet)

    def test_remember_state_is_loaded_through_shared_behavior(self):
        panel = MediaPanelSharedMixin()
        settings = FakeSettings()
        panel.main_app = type("FakeApp", (), {"settings_manager": settings})()
        panel.remember_choice_cb = FakeControl()
        panel._load_remember_state()
        self.assertTrue(panel.remember_choice_cb.checked)
        self.assertEqual(settings.last_request, ("remember_format_choice", False))


if __name__ == "__main__":
    unittest.main()
