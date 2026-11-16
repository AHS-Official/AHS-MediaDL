"""Structural tests for dedicated settings section widgets."""

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = ROOT / "gui/components/settings/sections"


class TestSettingsSectionsStructure(unittest.TestCase):
    def test_all_five_settings_sections_have_dedicated_modules(self):
        expected = {
            "general.py": "GeneralSettingsSection",
            "appearance.py": "AppearanceSettingsSection",
            "downloads.py": "DownloadsSettingsSection",
            "subtitles.py": "SubtitlesSettingsSection",
            "output.py": "OutputSettingsSection",
        }
        for filename, class_name in expected.items():
            path = SECTIONS / filename
            self.assertTrue(path.is_file(), filename)
            tree = ast.parse(path.read_text(encoding="utf-8"))
            self.assertIn(class_name, {
                node.name for node in tree.body if isinstance(node, ast.ClassDef)
            })

    def test_settings_page_composes_sections_instead_of_building_controls(self):
        source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        self.assertIn("GeneralSettingsSection", source)
        self.assertIn("AppearanceSettingsSection", source)
        self.assertIn("DownloadsSettingsSection", source)
        self.assertIn("SubtitlesSettingsSection", source)
        self.assertIn("OutputSettingsSection", source)
        self.assertNotIn("ToggleSwitch(", source)
        self.assertNotIn("QFontDatabase.families()", source)

    def test_download_section_emits_actions_to_the_page(self):
        source = (SECTIONS / "downloads.py").read_text(encoding="utf-8")
        for signal_name in (
            "settings_changed",
            "browse_path_requested",
            "speed_unit_toggle_requested",
            "browse_cookies_requested",
        ):
            self.assertIn(signal_name, source)

    def test_general_section_exposes_reset_request(self):
        source = (SECTIONS / "general.py").read_text(encoding="utf-8")
        self.assertIn("reset_requested = pyqtSignal()", source)
        self.assertIn("self.reset_requested.emit", source)

    def test_section_widgets_share_a_single_group_box_implementation(self):
        base_source = (SECTIONS / "base.py").read_text(encoding="utf-8")
        self.assertIn("class SettingsSectionBase(QWidget)", base_source)
        for path in SECTIONS.glob("*.py"):
            if path.name in {"base.py", "__init__.py"}:
                continue
            source = path.read_text(encoding="utf-8")
            self.assertIn("SettingsSectionBase", source, path.name)


if __name__ == "__main__":
    unittest.main()
