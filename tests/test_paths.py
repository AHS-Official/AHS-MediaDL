"""Tests for application and user-data path resolution."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from utils import paths
from utils.paths import get_default_output_directory, get_unique_output_path


class TestCompiledDetection(unittest.TestCase):
    def test_is_compiled_returns_false_in_development(self):
        with patch.dict(paths.sys.__dict__):
            paths.sys.__dict__.pop("frozen", None)
            paths.sys.__dict__.pop("__compiled__", None)
            with patch.dict(paths.__dict__):
                paths.__dict__.pop("__compiled__", None)
                self.assertFalse(paths.is_compiled())

    def test_is_compiled_detects_frozen_attribute(self):
        with patch.object(paths.sys, "frozen", True, create=True):
            self.assertTrue(paths.is_compiled())

    def test_is_compiled_detects_sys_compiled_attribute(self):
        with (
            patch.dict(paths.sys.__dict__),
            patch.dict(paths.__dict__),
        ):
            paths.sys.__dict__["frozen"] = False
            paths.sys.__dict__["__compiled__"] = True
            paths.__dict__.pop("__compiled__", None)
            self.assertTrue(paths.is_compiled())

    def test_is_compiled_detects_module_compiled_global(self):
        with (
            patch.dict(paths.sys.__dict__),
            patch.dict(paths.__dict__),
        ):
            paths.sys.__dict__["frozen"] = False
            paths.sys.__dict__.pop("__compiled__", None)
            paths.__dict__["__compiled__"] = True
            self.assertTrue(paths.is_compiled())


class TestApplicationPaths(unittest.TestCase):
    def test_get_app_root_dir_uses_workspace_in_development(self):
        expected = os.path.dirname(os.path.dirname(os.path.abspath(paths.__file__)))
        with patch.object(paths, "is_compiled", return_value=False):
            self.assertEqual(paths.get_app_root_dir(), expected)

    def test_get_app_root_dir_uses_executable_directory_when_compiled(self):
        executable = "/opt/ahs/AHS-MediaDL"
        with (
            patch.object(paths, "is_compiled", return_value=True),
            patch.object(paths.sys, "executable", executable),
        ):
            self.assertEqual(paths.get_app_root_dir(), "/opt/ahs")

    def test_resource_path_prefers_existing_pyinstaller_bundle_resource(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            resource = Path(temp_dir) / "assets" / "icon.ico"
            resource.parent.mkdir()
            resource.write_bytes(b"icon")
            with patch.object(paths.sys, "_MEIPASS", temp_dir, create=True):
                self.assertEqual(paths.resource_path("assets/icon.ico"), str(resource))

    def test_resource_path_falls_back_when_bundle_resource_is_missing(self):
        with (
            patch.object(paths.sys, "_MEIPASS", "/bundle", create=True),
            patch.object(paths.os.path, "exists", return_value=False),
            patch.object(paths, "get_app_root_dir", return_value="/application"),
        ):
            self.assertEqual(paths.resource_path("assets/icon.ico"), "/application/assets/icon.ico")

    def test_resource_path_uses_application_root_without_meipass(self):
        with patch.dict(paths.sys.__dict__):
            paths.sys.__dict__.pop("_MEIPASS", None)
            with patch.object(paths, "get_app_root_dir", return_value="/application"):
                self.assertEqual(
                    paths.resource_path("data/file.json"), "/application/data/file.json"
                )


class TestDefaultOutputDirectory(unittest.TestCase):
    def test_default_path_uses_downloads_directory(self):
        with patch("utils.paths.os.path.expanduser", return_value="/home/test"):
            self.assertEqual(
                get_default_output_directory({}),
                "/home/test/Downloads",
            )

    def test_custom_path_is_used_for_custom_destination(self):
        settings = {"download_path_type": "custom", "custom_path": "/media/downloads"}
        self.assertEqual(get_default_output_directory(settings), "/media/downloads")

    def test_always_ask_uses_last_save_directory_or_downloads_fallback(self):
        settings = {"download_path_type": "always_ask"}
        self.assertEqual(
            get_default_output_directory(settings, last_save_dir="/tmp/last"),
            "/tmp/last",
        )
        with patch("utils.paths.os.path.expanduser", return_value="/home/test"):
            self.assertEqual(get_default_output_directory(settings), "/home/test/Downloads")

    def test_audio_destination_overrides_general_destination_when_enabled(self):
        settings = {
            "download_path_type": "custom",
            "custom_path": "/media/video",
            "separate_audio_dir": True,
            "audio_dir": "/media/music",
        }
        self.assertEqual(get_default_output_directory(settings, is_audio=True), "/media/music")
        self.assertEqual(get_default_output_directory(settings, is_audio=False), "/media/video")


class TestUniqueOutputPath(unittest.TestCase):
    def test_returns_original_filename_when_path_is_available(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(
                get_unique_output_path(temp_dir, "track.mp3"),
                os.path.join(temp_dir, "track.mp3"),
            )

    def test_skips_existing_and_reserved_filename_candidates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            existing_path = Path(temp_dir) / "track.mp3"
            existing_path.touch()
            reserved_path = os.path.join(temp_dir, "track_1.mp3")

            self.assertEqual(
                get_unique_output_path(
                    temp_dir,
                    "track.mp3",
                    reserved_paths={reserved_path},
                ),
                os.path.join(temp_dir, "track_2.mp3"),
            )


class TestUserDataPaths(unittest.TestCase):
    def test_get_data_dir_uses_workspace_in_development(self):
        with (
            patch.object(paths, "is_compiled", return_value=False),
            patch.object(paths, "get_app_root_dir", return_value="/workspace"),
            patch.object(paths.os, "makedirs") as make_dirs,
        ):
            self.assertEqual(paths.get_data_dir(), "/workspace")
            make_dirs.assert_not_called()

    def test_get_data_dir_uses_windows_appdata_when_compiled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch.object(paths, "is_compiled", return_value=True),
                patch.object(paths.sys, "platform", "win32"),
                patch.dict(os.environ, {"APPDATA": temp_dir}),
            ):
                expected = os.path.join(temp_dir, "AHS-MediaDL")
                self.assertEqual(paths.get_data_dir(), expected)
                self.assertTrue(os.path.isdir(expected))

    def test_get_data_dir_falls_back_to_home_when_windows_appdata_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch.object(paths, "is_compiled", return_value=True),
                patch.object(paths.sys, "platform", "win32"),
                patch.dict(os.environ, {}, clear=True),
                patch.object(paths.os.path, "expanduser", return_value=temp_dir),
            ):
                expected = os.path.join(temp_dir, "AHS-MediaDL")
                self.assertEqual(paths.get_data_dir(), expected)
                self.assertTrue(os.path.isdir(expected))

    def test_get_data_dir_uses_linux_user_data_location_when_compiled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            home = os.path.join(temp_dir, "home")
            os.mkdir(home)
            with (
                patch.object(paths, "is_compiled", return_value=True),
                patch.object(paths.sys, "platform", "linux"),
                patch.object(
                    paths.os.path,
                    "expanduser",
                    return_value=os.path.join(home, ".local/share/AHS-MediaDL"),
                ),
            ):
                expected = os.path.join(home, ".local/share/AHS-MediaDL")
                self.assertEqual(paths.get_data_dir(), expected)
                self.assertTrue(os.path.isdir(expected))

    def test_get_data_path_joins_relative_path_to_data_directory(self):
        with patch.object(paths, "get_data_dir", return_value="/user/data"):
            self.assertEqual(paths.get_data_path("settings.json"), "/user/data/settings.json")


if __name__ == "__main__":
    unittest.main()
