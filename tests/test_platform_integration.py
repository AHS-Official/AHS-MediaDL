"""Tests for desktop integration that do not require a running Qt application."""

import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from services import platform_integration
from utils import platform as platform_utils


class FakeThemeManager:
    def __init__(self, accent_hex, end_hex):
        self.accent_hex = accent_hex
        self.end_hex = end_hex

    def get_accent_hex(self):
        return self.accent_hex

    def get_app_icon_gradient_end_hex(self):
        return self.end_hex


class TestLinuxStartupIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_home = tempfile.TemporaryDirectory()
        self.home_patch = patch.dict(os.environ, {"HOME": self.temp_home.name})
        self.platform_patch = patch.object(platform_integration.sys, "platform", "linux")
        self.home_patch.start()
        self.platform_patch.start()
        self.addCleanup(self.home_patch.stop)
        self.addCleanup(self.platform_patch.stop)
        self.autostart_path = (
            Path(self.temp_home.name) / ".config" / "autostart" / "AHS-MediaDL.desktop"
        )

    def tearDown(self):
        self.temp_home.cleanup()

    def test_enabling_startup_creates_desktop_entry(self):
        platform_integration.update_startup_shortcut(True)

        self.assertTrue(self.autostart_path.is_file())
        content = self.autostart_path.read_text(encoding="utf-8")
        self.assertIn("[Desktop Entry]", content)
        self.assertIn("AHS-MediaDL", content)
        self.assertIn("--startup", content)

    def test_disabling_startup_removes_desktop_entry(self):
        self.autostart_path.parent.mkdir(parents=True, exist_ok=True)
        self.autostart_path.write_text("[Desktop Entry]\n", encoding="utf-8")

        platform_integration.update_startup_shortcut(False)

        self.assertFalse(self.autostart_path.exists())

    def test_desktop_entry_icon_tracks_selected_accent(self):
        theme_manager = FakeThemeManager("#8b5cf6", "#4c1d95")
        platform_integration.create_linux_desktop_entry(theme_manager)

        desktop_path = (
            Path(self.temp_home.name)
            / ".local"
            / "share"
            / "applications"
            / "AHS-MediaDL.desktop"
        )
        icon_path = (
            Path(self.temp_home.name)
            / ".local"
            / "share"
            / "icons"
            / "hicolor"
            / "scalable"
            / "apps"
            / "com.ahs.mediadl.svg"
        )
        self.assertTrue(desktop_path.is_file())
        self.assertTrue(icon_path.is_file())
        self.assertIn(f"Icon={icon_path}", desktop_path.read_text(encoding="utf-8"))

        root = ET.parse(icon_path).getroot()
        background = next(
            element for element in root.iter()
            if element.tag.endswith("linearGradient") and element.get("id") == "bgGrad"
        )
        stops = [element for element in background if element.tag.endswith("stop")]
        self.assertEqual(stops[0].get("stop-color"), "#8b5cf6")
        self.assertEqual(stops[-1].get("stop-color"), "#4c1d95")

        platform_integration.update_linux_desktop_icon(FakeThemeManager("#10b981", "#064e3b"))
        updated_root = ET.parse(icon_path).getroot()
        updated_background = next(
            element for element in updated_root.iter()
            if element.tag.endswith("linearGradient") and element.get("id") == "bgGrad"
        )
        updated_stops = [
            element for element in updated_background if element.tag.endswith("stop")
        ]
        self.assertEqual(updated_stops[0].get("stop-color"), "#10b981")
        self.assertEqual(updated_stops[-1].get("stop-color"), "#064e3b")



class TestSystemThemeDetection(unittest.TestCase):
    def setUp(self):
        self.temp_home = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_home.cleanup)
        platform_utils._system_theme_cache["theme"] = None
        platform_utils._system_theme_cache["ts"] = 0.0

    def test_detects_dark_theme_from_gtk_env_without_subprocess(self):
        with (
            patch.object(platform_utils.sys, "platform", "linux"),
            patch.dict(os.environ, {"HOME": self.temp_home.name, "GTK_THEME": "Adwaita:dark"}),
            patch("subprocess.run") as run_mock,
        ):
            self.assertEqual(platform_utils.detect_system_theme(), "dark")
            run_mock.assert_not_called()

    def test_detects_dark_theme_from_kdeglobals_without_subprocess(self):
        kdeglobals = Path(self.temp_home.name) / ".config" / "kdeglobals"
        kdeglobals.parent.mkdir(parents=True, exist_ok=True)
        kdeglobals.write_text("[General]\nColorScheme=BreezeDark\n", encoding="utf-8")
        with (
            patch.object(platform_utils.sys, "platform", "linux"),
            patch.dict(os.environ, {"HOME": self.temp_home.name}, clear=False),
            patch("subprocess.run") as run_mock,
        ):
            os.environ.pop("GTK_THEME", None)
            self.assertEqual(platform_utils.detect_system_theme(), "dark")
            run_mock.assert_not_called()

if __name__ == "__main__":
    unittest.main()
