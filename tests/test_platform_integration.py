"""Tests for desktop integration that do not require a running Qt application."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from services import platform_integration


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


if __name__ == "__main__":
    unittest.main()
