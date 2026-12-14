from __future__ import annotations

import os
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ReleaseAssetsTests(unittest.TestCase):
    def test_desktop_entry_declares_launcher_and_icon(self):
        desktop = (ROOT / "data/com.ahs.MediaDL.desktop").read_text(encoding="utf-8")
        self.assertIn("[Desktop Entry]", desktop)
        self.assertRegex(desktop, r"(?m)^Exec=ahs-mediadl$")
        self.assertRegex(desktop, r"(?m)^Icon=com\.ahs\.MediaDL$")
        self.assertRegex(desktop, r"(?m)^Terminal=false$")

    def test_application_icon_is_valid_svg(self):
        icon = ROOT / "data/icons/hicolor/scalable/apps/com.ahs.MediaDL.svg"
        parsed = ET.parse(icon)
        self.assertTrue(parsed.getroot().tag.endswith("svg"))

    def test_user_installation_scripts_are_present_and_conservative(self):
        installer = (ROOT / "scripts/install-user.sh").read_text(encoding="utf-8")
        uninstaller = (ROOT / "scripts/uninstall-user.sh").read_text(encoding="utf-8")
        self.assertIn("--no-deps --upgrade --force-reinstall", installer)
        self.assertIn("--system-site-packages", installer)
        self.assertNotRegex(installer, r"(?m)^\s*sudo\s")
        self.assertIn('rm -rf "$APP_HOME/venv"', uninstaller)
        self.assertNotIn('rm -rf "$APP_HOME"', uninstaller)
        self.assertIn("User settings, history, downloads", uninstaller)

    def test_release_build_script_runs_tests_and_checksums(self):
        script = (ROOT / "scripts/build-release.sh").read_text(encoding="utf-8")
        self.assertIn("unittest discover", script)
        self.assertIn("compileall", script)
        self.assertIn("pip wheel --no-deps", script)
        self.assertIn("sha256sum", script)

    def test_project_does_not_implicitly_install_media_tools(self):
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertRegex(project, r"(?m)^dependencies\s*=\s*\[\s*\]")
        self.assertIn('system-ytdlp = ["yt-dlp"]', project)

    def test_readme_documents_explicit_tool_consent_and_preserved_data(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("does not install or update those tools silently", readme)
        self.assertIn("preserves", readme)
        self.assertIn("scripts/install-user.sh", readme)
        self.assertIn("scripts/uninstall-user.sh", readme)

    def test_release_scripts_are_executable(self):
        for script in ("install-user.sh", "uninstall-user.sh", "build-release.sh"):
            path = ROOT / "scripts" / script
            self.assertTrue(path.is_file())
            self.assertTrue(os.access(path, os.X_OK), script)


if __name__ == "__main__":
    unittest.main()
