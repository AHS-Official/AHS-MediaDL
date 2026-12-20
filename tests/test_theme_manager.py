"""Tests for settings-backed theme resolution without a global settings singleton."""

import unittest
from unittest.mock import patch

from managers.theme_manager import ThemeManager
from utils.theme import ACCENTS, DARK, LIGHT


class FakeSettingsProvider:
    def __init__(self, **values):
        self.values = {"theme": "dark", "accent_theme": "orange", **values}

    def get(self, key, default=None):
        return self.values.get(key, default)


class TestThemeManager(unittest.TestCase):
    def test_reads_theme_and_accent_from_injected_provider(self):
        manager = ThemeManager(FakeSettingsProvider(theme="dark", accent_theme="blue"))

        self.assertEqual(manager.get_actual_theme(), "dark")
        self.assertTrue(manager.is_dark())
        self.assertEqual(manager.get_accent_hex(), ACCENTS["blue"]["accent_hex"])

    def test_explicit_theme_override_takes_precedence_until_cleared(self):
        manager = ThemeManager(FakeSettingsProvider(theme="light"))
        manager.set_theme_mode("dark")
        self.assertTrue(manager.is_dark())

        manager.set_theme_mode(None)
        self.assertFalse(manager.is_dark())

    def test_invalid_accent_preserves_legacy_blue_fallback(self):
        manager = ThemeManager(FakeSettingsProvider(theme="dark", accent_theme="invalid"))

        self.assertEqual(manager.get_accent_hex(), ACCENTS["blue"]["accent_hex"])

    def test_theme_color_preserves_existing_icon_colors(self):
        dark_manager = ThemeManager(FakeSettingsProvider(theme="dark"))
        light_manager = ThemeManager(FakeSettingsProvider(theme="light"))

        self.assertEqual(dark_manager.get_theme_color(), "#f1f5f9")
        self.assertEqual(light_manager.get_theme_color(), "#0f172a")

    def test_auto_theme_uses_system_theme_detection(self):
        manager = ThemeManager(FakeSettingsProvider(theme="auto"))
        with patch("managers.theme_manager.detect_system_theme", return_value="dark"):
            self.assertEqual(manager.get_actual_theme(), "dark")

    def test_stylesheet_uses_selected_accent_and_direction(self):
        manager = ThemeManager(FakeSettingsProvider(theme="dark", accent_theme="green"))
        stylesheet = manager.get_style(is_rtl=True)

        self.assertIn(ACCENTS["green"]["accent_hex"], stylesheet)
        self.assertIn("text-align: right", stylesheet)

    def test_requires_a_settings_provider(self):
        with self.assertRaises(ValueError):
            ThemeManager(None)

    def test_palette_tracks_resolved_light_and_dark_modes(self):
        dark_manager = ThemeManager(FakeSettingsProvider(theme="dark"))
        light_manager = ThemeManager(FakeSettingsProvider(theme="light"))

        self.assertIs(dark_manager.get_palette(), DARK)
        self.assertIs(light_manager.get_palette(), LIGHT)

    def test_accent_hover_color_uses_selected_accent(self):
        manager = ThemeManager(FakeSettingsProvider(accent_theme="green"))

        self.assertEqual(
            manager.get_accent_hover_hex(),
            ACCENTS["green"]["accent_hover_hex"],
        )

    def test_app_icon_gradient_end_tracks_selected_accent(self):
        for accent_name in ("orange", "blue", "purple", "green"):
            with self.subTest(accent=accent_name):
                manager = ThemeManager(FakeSettingsProvider(accent_theme=accent_name))
                self.assertEqual(
                    manager.get_app_icon_gradient_end_hex(),
                    ACCENTS[accent_name]["app_icon_gradient_end_hex"],
                )


if __name__ == "__main__":
    unittest.main()
