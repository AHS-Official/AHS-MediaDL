"""Tests for cross-platform external binary discovery, updates, and extraction."""

import io
import json
import os
import stat
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from services.binary_manager import (
    FFMPEG_ESSENTIALS_ZIP_URL,
    FFMPEG_LINUX_X64_URL,
    YT_DLP_DOWNLOAD_URL,
    YT_DLP_LINUX_ARM64_URL,
    YT_DLP_LINUX_X64_URL,
    BinaryManager,
)

try:
    from PySide6.QtWidgets import QApplication, QMessageBox

    from gui.components.dialogs.setup_dialog import SetupDialog
    from gui.components.settings.engine_tools import EngineToolsWidget
    from gui.workers.binary_downloader import BinaryDownloaderWorker
    from utils.locales import tr

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class TestBinaryManagerService(unittest.TestCase):
    def test_source_preferences_select_managed_or_system_tools(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"
            managed_binary = app_root / "bin" / "yt-dlp"
            managed_binary.parent.mkdir(parents=True)
            managed_binary.write_bytes(b"managed")
            if os.name != "nt":
                managed_binary.chmod(0o755)

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value="/usr/bin/yt-dlp"),
            ):
                BinaryManager.set_preferences(yt_dlp="auto")
                self.assertEqual(
                    BinaryManager.get_binary_path("yt-dlp"), str(managed_binary.resolve())
                )
                BinaryManager.set_preferences(yt_dlp="system")
                self.assertEqual(BinaryManager.get_binary_path("yt-dlp"), "/usr/bin/yt-dlp")
                BinaryManager.set_preferences(yt_dlp="managed")
                self.assertEqual(
                    BinaryManager.get_binary_path("yt-dlp"), str(managed_binary.resolve())
                )
                self.assertEqual(BinaryManager.get_binary_source("yt-dlp"), "managed")
            BinaryManager.set_preferences(yt_dlp="auto", ffmpeg="auto")

    def test_managed_preference_does_not_fall_back_to_system_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch("services.binary_manager.get_app_root_dir", return_value=temp_dir),
                patch("services.binary_manager.get_data_dir", return_value=str(Path(temp_dir) / "data")),
                patch("services.binary_manager.shutil.which", return_value="/usr/bin/yt-dlp"),
            ):
                BinaryManager.set_preferences(yt_dlp="managed")
                self.assertIsNone(BinaryManager.get_binary_path("yt-dlp"))
            BinaryManager.set_preferences(yt_dlp="auto", ffmpeg="auto")

    def test_prefers_app_local_binary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"
            local_binary = app_root / "bin" / "yt-dlp"
            local_binary.parent.mkdir(parents=True)
            local_binary.touch()
            if os.name != "nt":
                local_binary.chmod(0o755)

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value="/usr/bin/yt-dlp"),
            ):
                self.assertEqual(
                    BinaryManager.get_binary_path("yt-dlp"),
                    str(local_binary.resolve()),
                )

    @unittest.skipUnless(os.name != "nt", "POSIX executable permission test")
    def test_skips_non_executable_local_binary_on_posix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"
            local_binary = app_root / "bin" / "yt-dlp"
            local_binary.parent.mkdir(parents=True)
            local_binary.touch()
            local_binary.chmod(0o644)

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value="/usr/bin/yt-dlp"),
            ):
                self.assertEqual(BinaryManager.get_binary_path("yt-dlp"), "/usr/bin/yt-dlp")

    def test_falls_back_to_system_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"
            system_binary = "/usr/bin/ffmpeg"

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value=system_binary),
            ):
                self.assertEqual(BinaryManager.get_binary_path("ffmpeg"), system_binary)

    def test_missing_binary_returns_none(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value=None),
            ):
                self.assertIsNone(BinaryManager.get_binary_path("yt-dlp"))

    def test_platform_and_arch_detection_and_urls(self):
        self.assertEqual(BinaryManager.get_platform_info("win32", "AMD64"), ("windows", "x64"))
        self.assertEqual(BinaryManager.get_platform_info("win32", "ARM64"), ("windows", "arm64"))
        self.assertEqual(BinaryManager.get_platform_info("linux", "x86_64"), ("linux", "x64"))
        self.assertEqual(BinaryManager.get_platform_info("linux", "aarch64"), ("linux", "arm64"))
        self.assertEqual(
            BinaryManager.get_platform_info("darwin", "arm64"), ("unsupported", "arm64")
        )

        self.assertTrue(BinaryManager.is_auto_download_supported("linux", "x86_64"))
        self.assertTrue(BinaryManager.is_auto_download_supported("linux", "aarch64"))
        self.assertTrue(BinaryManager.is_auto_download_supported("win32", "AMD64"))
        self.assertFalse(BinaryManager.is_auto_download_supported("darwin", "arm64"))
        self.assertFalse(BinaryManager.is_auto_download_supported("linux", "i686"))

        self.assertEqual(BinaryManager.get_executable_name("yt-dlp", "win32"), "yt-dlp.exe")
        self.assertEqual(BinaryManager.get_executable_name("yt-dlp.exe", "linux"), "yt-dlp")

        self.assertEqual(
            BinaryManager.get_yt_dlp_download_url("win32", "AMD64"), YT_DLP_DOWNLOAD_URL
        )
        self.assertEqual(
            BinaryManager.get_yt_dlp_download_url("linux", "x86_64"), YT_DLP_LINUX_X64_URL
        )
        self.assertEqual(
            BinaryManager.get_yt_dlp_download_url("linux", "aarch64"), YT_DLP_LINUX_ARM64_URL
        )
        self.assertIsNone(BinaryManager.get_yt_dlp_download_url("darwin", "arm64"))

    def test_ffmpeg_download_spec_for_windows_and_linux(self):
        self.assertEqual(
            BinaryManager.get_ffmpeg_download_spec("win32", "AMD64"),
            (FFMPEG_ESSENTIALS_ZIP_URL, "zip"),
        )

        fake_release = {
            "name": "autobuild-2026-12-01",
            "assets": [
                {
                    "name": "ffmpeg-n7.1-latest-linux64-gpl.tar.xz",
                    "browser_download_url": "https://example.test/ffmpeg-n7.1-linux64-gpl.tar.xz",
                },
                {
                    "name": "ffmpeg-n8.0-latest-linux64-gpl.tar.xz",
                    "browser_download_url": "https://example.test/ffmpeg-n8.0-linux64-gpl.tar.xz",
                },
            ],
        }
        fake_resp = MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.read.return_value = json.dumps(fake_release).encode("utf-8")

        with patch("services.binary_manager.urllib.request.urlopen", return_value=fake_resp):
            self.assertEqual(
                BinaryManager.get_ffmpeg_download_spec("linux", "x86_64"),
                ("https://example.test/ffmpeg-n8.0-linux64-gpl.tar.xz", "tar.xz"),
            )

        with patch(
            "services.binary_manager.urllib.request.urlopen", side_effect=OSError("offline")
        ):
            self.assertEqual(
                BinaryManager.get_ffmpeg_download_spec("linux", "x86_64"),
                (FFMPEG_LINUX_X64_URL, "tar.xz"),
            )

    def test_version_comparison_and_app_bin_detection(self):
        self.assertEqual(BinaryManager.compare_versions("2026.11.23", "2026.11.23"), 0)
        self.assertEqual(BinaryManager.compare_versions("2026.11.23", "2026.12.01"), -1)
        self.assertEqual(BinaryManager.compare_versions("7.1.1-1ubuntu1", "n7.1"), 1)
        self.assertEqual(BinaryManager.compare_versions("7.1", "n7.1.0"), 0)
        self.assertIsNone(BinaryManager.compare_versions("N-117987-g1234", "8.0"))
        self.assertIsNone(BinaryManager.compare_versions("Unknown", "8.0"))

        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"
            local_bin = app_root / "bin"
            local_bin.mkdir(parents=True)
            local_ffmpeg = local_bin / BinaryManager.get_executable_name("ffmpeg")
            local_ffmpeg.touch()
            if os.name != "nt":
                local_ffmpeg.chmod(0o755)

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value="/usr/bin/yt-dlp"),
            ):
                self.assertTrue(BinaryManager.is_binary_in_app_bin("ffmpeg"))
                self.assertFalse(BinaryManager.is_binary_in_app_bin("yt-dlp"))

    def test_import_binaries_from_folder_uses_platform_names(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            src_dir = Path(temp_dir) / "source"
            target_dir = Path(temp_dir) / "target_bin"
            src_dir.mkdir()
            target_dir.mkdir()

            ffmpeg_name = BinaryManager.get_executable_name("ffmpeg")
            ytdlp_name = BinaryManager.get_executable_name("yt-dlp")
            (src_dir / ffmpeg_name).write_bytes(b"ffmpeg-bin")
            (src_dir / ytdlp_name).write_bytes(b"ytdlp-bin")

            with patch.object(BinaryManager, "get_preferred_bin_dir", return_value=str(target_dir)):
                success, copied = BinaryManager.import_binaries_from_folder(str(src_dir))

            self.assertTrue(success)
            self.assertEqual(copied, [ffmpeg_name, ytdlp_name])
            for name in copied:
                dest = target_dir / name
                self.assertTrue(dest.is_file())
                if os.name != "nt":
                    self.assertTrue(bool(dest.stat().st_mode & stat.S_IXUSR))

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for BinaryDownloaderWorker")
    def test_extract_ffmpeg_tar_xz_extracts_executables(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            archive_path = tmp_path / "ffmpeg.tar.xz"
            out_dir = tmp_path / "out"
            out_dir.mkdir()

            ffmpeg_name = BinaryManager.get_executable_name("ffmpeg")
            ffprobe_name = BinaryManager.get_executable_name("ffprobe")

            with tarfile.open(archive_path, "w:xz") as tf:
                for rel_path, payload in [
                    (f"ffmpeg-pkg/bin/{ffmpeg_name}", b"fake-ffmpeg"),
                    (f"ffmpeg-pkg/bin/{ffprobe_name}", b"fake-ffprobe"),
                    ("ffmpeg-pkg/README.txt", b"ignore"),
                ]:
                    info = tarfile.TarInfo(rel_path)
                    info.size = len(payload)
                    tf.addfile(info, io.BytesIO(payload))

            worker = BinaryDownloaderWorker(download_yt_dlp=False, download_ffmpeg=True)
            worker._extract_ffmpeg_archive(str(archive_path), "tar.xz", str(out_dir))

            self.assertEqual((out_dir / ffmpeg_name).read_bytes(), b"fake-ffmpeg")
            self.assertEqual((out_dir / ffprobe_name).read_bytes(), b"fake-ffprobe")
            self.assertFalse((out_dir / "README.txt").exists())
            if os.name != "nt":
                self.assertTrue(bool((out_dir / ffmpeg_name).stat().st_mode & stat.S_IXUSR))

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for UI tool tests")
    def test_engine_tools_skips_download_when_up_to_date(self):
        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)

        theme_manager = MagicMock()
        theme_manager.get_accent_hex.return_value = "#f97316"
        download_manager = MagicMock(active_workers=[], waiting_workers=[], zombie_workers=[])

        with (
            patch(
                "gui.components.settings.engine_tools.BinaryManager.get_local_version",
                return_value="2026.11.23",
            ),
            patch(
                "gui.components.settings.engine_tools.BinaryManager.get_binary_path",
                return_value="/usr/bin/yt-dlp",
            ),
        ):
            widget = EngineToolsWidget(download_manager, theme_manager)

        with patch.object(widget, "_launch_download_worker") as launch_mock:
            widget._on_check_finished(
                "yt-dlp",
                {
                    "tool": "yt-dlp",
                    "local_path": "/usr/bin/yt-dlp",
                    "in_app_bin": False,
                    "local_version": "2026.11.23",
                    "remote_version": "2026.11.23",
                    "comparison": 0,
                    "supported": True,
                },
            )

        launch_mock.assert_not_called()
        self.assertEqual(
            widget._tool_widgets["yt-dlp"]["status"].text(),
            tr("tools_up_to_date").format("2026.11.23"),
        )
        self.assertTrue(widget._tool_widgets["yt-dlp"]["button"].isEnabled())

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for UI tool tests")
    def test_engine_tools_confirms_before_overriding_system_tool(self):
        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)

        theme_manager = MagicMock()
        theme_manager.get_accent_hex.return_value = "#f97316"
        download_manager = MagicMock(active_workers=[], waiting_workers=[], zombie_workers=[])

        with (
            patch(
                "gui.components.settings.engine_tools.BinaryManager.get_local_version",
                return_value="2026.10.01",
            ),
            patch(
                "gui.components.settings.engine_tools.BinaryManager.get_binary_path",
                return_value="/usr/bin/yt-dlp",
            ),
        ):
            widget = EngineToolsWidget(download_manager, theme_manager)

        with (
            patch(
                "gui.components.settings.engine_tools.QMessageBox.question",
                return_value=QMessageBox.StandardButton.No,
            ) as question_mock,
            patch.object(widget, "_launch_download_worker") as launch_mock,
        ):
            widget._on_check_finished(
                "yt-dlp",
                {
                    "tool": "yt-dlp",
                    "local_path": "/usr/bin/yt-dlp",
                    "in_app_bin": False,
                    "local_version": "2026.10.01",
                    "remote_version": "2026.11.23",
                    "comparison": -1,
                    "supported": True,
                },
            )

        question_mock.assert_called_once()
        launch_mock.assert_not_called()
        self.assertEqual(widget._tool_widgets["yt-dlp"]["status"].text(), tr("setup_cancelled"))

    @unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for SetupDialog tests")
    def test_setup_dialog_handles_unsupported_platform_without_downloading(self):
        app = QApplication.instance() or QApplication(sys.argv)
        self.assertIsNotNone(app)

        theme_manager = MagicMock()
        theme_manager.is_dark.return_value = True
        theme_manager.get_palette.return_value = {
            "bg_base": "#0b0f19",
            "bg_card": "#131926",
            "text_primary": "#f1f5f9",
        }
        theme_manager.get_accent_hex.return_value = "#f97316"

        with (
            patch(
                "gui.components.dialogs.setup_dialog.BinaryManager.get_missing_tools",
                return_value=["ffmpeg"],
            ),
            patch(
                "gui.components.dialogs.setup_dialog.BinaryManager.is_auto_download_supported",
                return_value=False,
            ),
            patch(
                "gui.components.dialogs.setup_dialog.BinaryManager.get_manual_install_hint",
                return_value="sudo apt install ffmpeg yt-dlp",
            ),
            patch("gui.components.dialogs.setup_dialog.BinaryDownloaderWorker") as worker_cls,
        ):
            dialog = SetupDialog(theme_manager=theme_manager)

        worker_cls.assert_not_called()
        self.assertIn(tr("tools_unsupported_platform"), dialog.lbl_status.text())
        self.assertIn("sudo apt install ffmpeg yt-dlp", dialog.lbl_status.text())
        self.assertFalse(dialog.btn_browse.isHidden())


if __name__ == "__main__":
    unittest.main()
