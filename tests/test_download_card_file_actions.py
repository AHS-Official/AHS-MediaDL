"""Tests for resolving DownloadCard output files when the saved extension differs."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication

from gui.components.download_card import DownloadCard


class TestDownloadCardFileActions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.expected_path = self.folder / "sample.mp4"
        self.icon_patch = patch(
            "gui.components.download_card.get_colored_icon",
            return_value=QIcon(),
        )
        self.icon_patch.start()
        self.addCleanup(self.icon_patch.stop)
        self.card = DownloadCard(
            "Sample video",
            QPixmap(),
            save_path=str(self.expected_path),
            theme_manager=MagicMock(),
        )
        self.addCleanup(self.card.deleteLater)

    def test_exact_output_path_takes_precedence(self):
        self.expected_path.write_bytes(b"video")
        alternate_path = self.folder / "sample.webm"
        alternate_path.write_bytes(b"alternate")

        self.assertEqual(self.card._find_existing_media_file(), str(self.expected_path))

    def test_alternate_extension_is_found_without_selecting_subtitles(self):
        (self.folder / "sample.en.srt").write_text("subtitle", encoding="utf-8")
        (self.folder / "sample.vtt").write_text("subtitle", encoding="utf-8")
        actual_path = self.folder / "sample.webm"
        actual_path.write_bytes(b"video")

        self.assertEqual(self.card._find_existing_media_file(), str(actual_path))

    def test_play_and_open_actions_keep_their_distinct_selection_modes(self):
        actual_path = self.folder / "sample.mkv"
        actual_path.write_bytes(b"video")

        with patch("utils.platform.open_file_or_folder") as open_file:
            self.card.action_play_file()
            open_file.assert_called_once_with(str(actual_path), select_file=False)

            open_file.reset_mock()
            self.card.action_open_folder()
            open_file.assert_called_once_with(str(actual_path), select_file=True)

    def test_actions_fall_back_to_the_output_folder_when_media_file_is_missing(self):
        with patch("utils.platform.open_file_or_folder") as open_file:
            self.card.action_play_file()
            open_file.assert_called_once_with(str(self.folder))

            open_file.reset_mock()
            self.card.action_open_folder()
            open_file.assert_called_once_with(str(self.folder))


if __name__ == "__main__":
    unittest.main()
