"""Tests for external binary discovery without Qt dependencies."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from services.binary_manager import BinaryManager


class TestBinaryManagerService(unittest.TestCase):
    def test_prefers_app_local_binary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_root = Path(temp_dir) / "app"
            data_root = Path(temp_dir) / "data"
            local_binary = app_root / "bin" / "yt-dlp"
            local_binary.parent.mkdir(parents=True)
            local_binary.touch()

            with (
                patch("services.binary_manager.get_app_root_dir", return_value=str(app_root)),
                patch("services.binary_manager.get_data_dir", return_value=str(data_root)),
                patch("services.binary_manager.shutil.which", return_value="/usr/bin/yt-dlp"),
            ):
                self.assertEqual(
                    BinaryManager.get_binary_path("yt-dlp"),
                    str(local_binary.resolve()),
                )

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


if __name__ == "__main__":
    unittest.main()
