from __future__ import annotations

import unittest

from ahs_mediadl.services.playlist_service import DEFAULT_PLAYLIST_SETTINGS
from ahs_mediadl.ui.settings import DEFAULT_SETTINGS
from ahs_mediadl.ui.settings_presentation import SETTINGS_SECTIONS


class SettingsUiContractTests(unittest.TestCase):
    def test_all_six_existing_settings_sections_remain_available(self):
        keys = [section[0] for section in SETTINGS_SECTIONS]
        self.assertEqual(
            keys,
            ["general", "downloads", "quick", "playlist", "tools", "advanced"],
        )
        self.assertEqual(len(keys), len(set(keys)))

    def test_each_settings_section_has_an_icon_title_and_description(self):
        for key, icon_name, title, description in SETTINGS_SECTIONS:
            with self.subTest(section=key):
                self.assertTrue(icon_name.endswith("-symbolic"))
                self.assertTrue(title.strip())
                self.assertTrue(description.strip())

    def test_every_known_setting_has_a_settings_ui_binding(self):
        from pathlib import Path

        source_path = (
            Path(__file__).resolve().parents[1]
            / "src" / "ahs_mediadl" / "ui" / "settings_view.py"
        )
        source = source_path.read_text(encoding="utf-8")
        known_keys = set(DEFAULT_SETTINGS) | set(DEFAULT_PLAYLIST_SETTINGS)
        missing = sorted(key for key in known_keys if f'"{key}"' not in source)
        self.assertEqual(missing, [])

    def test_settings_card_icon_uses_a_centered_container(self):
        from pathlib import Path

        source_path = (
            Path(__file__).resolve().parents[1]
            / "src" / "ahs_mediadl" / "ui" / "settings_view.py"
        )
        source = source_path.read_text(encoding="utf-8")
        self.assertIn("icon_well = Gtk.CenterBox()", source)
        self.assertIn("icon_well.set_center_widget(image)", source)
        self.assertIn("image.set_valign(Gtk.Align.CENTER)", source)


if __name__ == "__main__":
    unittest.main()
