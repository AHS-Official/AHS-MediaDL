from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ReleaseScriptSmokeTests(unittest.TestCase):
    def test_uninstaller_removes_app_runtime_but_preserves_user_data_and_tools(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            data_home = home / ".local" / "share"
            app_home = data_home / "ahs-mediadl"
            (app_home / "venv" / "bin").mkdir(parents=True)
            (app_home / "bin").mkdir(parents=True)
            (app_home / "venv" / "bin" / "python").write_text("runtime", encoding="utf-8")
            (app_home / "bin" / "ffmpeg").write_text("tool", encoding="utf-8")
            applications = data_home / "applications"
            applications.mkdir(parents=True)
            (applications / "com.ahs.MediaDL.desktop").write_text("launcher", encoding="utf-8")
            icons = data_home / "icons" / "hicolor" / "scalable" / "apps"
            icons.mkdir(parents=True)
            (icons / "com.ahs.MediaDL.svg").write_text("icon", encoding="utf-8")
            bin_home = home / ".local" / "bin"
            bin_home.mkdir(parents=True)
            (bin_home / "ahs-mediadl").write_text("wrapper", encoding="utf-8")
            config = home / ".config" / "ahs-mediadl"
            config.mkdir(parents=True)
            (config / "history.json").write_text("history", encoding="utf-8")
            downloads = home / "Downloads" / "AHS-MediaDL"
            downloads.mkdir(parents=True)
            (downloads / "media.mp4").write_text("download", encoding="utf-8")

            env = os.environ.copy()
            env.update(HOME=str(home), XDG_DATA_HOME=str(data_home))
            result = subprocess.run(
                ["bash", str(ROOT / "scripts" / "uninstall-user.sh")],
                cwd=ROOT, env=env, capture_output=True, text=True, check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(app_home.joinpath("venv").exists())
            self.assertTrue(app_home.joinpath("bin", "ffmpeg").is_file())
            self.assertFalse(applications.joinpath("com.ahs.MediaDL.desktop").exists())
            self.assertFalse(icons.joinpath("com.ahs.MediaDL.svg").exists())
            self.assertFalse(bin_home.joinpath("ahs-mediadl").exists())
            self.assertTrue(config.joinpath("history.json").is_file())
            self.assertTrue(downloads.joinpath("media.mp4").is_file())

    def test_installer_fails_before_creating_user_files_when_gtk_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            fake_python = home / "python-without-gtk"
            fake_python.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            fake_python.chmod(0o755)
            data_home = home / ".local" / "share"
            env = os.environ.copy()
            env.update(HOME=str(home), XDG_DATA_HOME=str(data_home), PYTHON=str(fake_python))

            result = subprocess.run(
                ["bash", str(ROOT / "scripts" / "install-user.sh")],
                cwd=ROOT, env=env, capture_output=True, text=True, check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("GTK4, libadwaita, or PyGObject is missing", result.stderr)
            self.assertFalse(data_home.joinpath("ahs-mediadl").exists())

    def test_release_checklist_is_included_and_mentions_fedora_smoke_tests(self):
        checklist = ROOT / "docs" / "RELEASE-CHECKLIST.md"
        self.assertTrue(checklist.is_file())
        content = checklist.read_text(encoding="utf-8")
        self.assertIn("Fedora desktop smoke test", content)
        self.assertIn("Uninstall", content)
        self.assertIn("license", content.lower())


if __name__ == "__main__":
    unittest.main()
