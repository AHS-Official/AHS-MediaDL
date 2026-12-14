"""Tests for playlist folder organization, folder name sanitization, and item numbering."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from ahs_mediadl.config import AppSettings, ConfigManager
from ahs_mediadl.downloader import build_ytdlp_command
from ahs_mediadl.models import (
    DownloadItem,
    DownloadOptions,
    PresetType,
    resolve_playlist_output_dir,
    sanitize_folder_name,
)


class TestPlaylistFolder(unittest.TestCase):
    def test_sanitize_folder_name(self) -> None:
        self.assertEqual(sanitize_folder_name("My Playlist: 2026 / Best*"), "My Playlist_ 2026 _ Best_")
        self.assertEqual(sanitize_folder_name("  ...   "), "Playlist")
        self.assertEqual(sanitize_folder_name(""), "Playlist")
        self.assertEqual(sanitize_folder_name(".."), "Playlist")
        self.assertEqual(sanitize_folder_name("  كورس   البرمجة  "), "كورس البرمجة")
        long_title = "a" * 200
        self.assertEqual(len(sanitize_folder_name(long_title)), 120)

    def test_resolve_playlist_output_dir(self) -> None:
        self.assertEqual(
            resolve_playlist_output_dir("/tmp/Downloads", "Course: Part 1/2", create_subfolder=True),
            "/tmp/Downloads/Course_ Part 1_2",
        )
        self.assertEqual(
            resolve_playlist_output_dir("/tmp/Downloads", "Course", create_subfolder=False),
            "/tmp/Downloads",
        )

    def test_settings_defaults_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            mgr = ConfigManager(cfg_path)
            self.assertTrue(mgr.settings.create_playlist_folder)
            self.assertTrue(mgr.settings.number_playlist_items)

            mgr.settings.create_playlist_folder = False
            mgr.settings.number_playlist_items = False
            mgr.save()

            reloaded = ConfigManager(cfg_path)
            self.assertFalse(reloaded.settings.create_playlist_folder)
            self.assertFalse(reloaded.settings.number_playlist_items)

    def test_build_command_creates_playlist_dir_and_numbers_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = AppSettings(download_dir=tmp)
            playlist_dir = resolve_playlist_output_dir(tmp, "Mix - Python Tips", create_subfolder=True)

            numbered_item = DownloadItem(
                url="https://youtu.be/vid1",
                options=DownloadOptions(
                    preset=PresetType.VIDEO_720P,
                    output_dir=playlist_dir,
                    playlist_index=3,
                    playlist_index_width=2,
                ),
            )
            cmd = build_ytdlp_command(numbered_item, settings)
            self.assertTrue(os.path.isdir(playlist_dir))
            self.assertEqual(cmd[cmd.index("-P") + 1], playlist_dir)
            self.assertEqual(cmd[cmd.index("-o") + 1], "03 - %(title)s.%(ext)s")

            wide_item = DownloadItem(
                url="https://youtu.be/vid12",
                options=DownloadOptions(
                    preset=PresetType.BEST_AUDIO,
                    output_dir=playlist_dir,
                    playlist_index=12,
                    playlist_index_width=3,
                ),
            )
            wide_cmd = build_ytdlp_command(wide_item, settings)
            self.assertEqual(wide_cmd[wide_cmd.index("-o") + 1], "012 - %(title)s.%(ext)s")

            unnumbered_item = DownloadItem(
                url="https://youtu.be/vid_plain",
                options=DownloadOptions(
                    preset=PresetType.BEST_VIDEO,
                    output_dir=playlist_dir,
                    playlist_index=None,
                ),
            )
            plain_cmd = build_ytdlp_command(unnumbered_item, settings)
            self.assertEqual(plain_cmd[plain_cmd.index("-o") + 1], "%(title)s.%(ext)s")


if __name__ == "__main__":
    unittest.main()
