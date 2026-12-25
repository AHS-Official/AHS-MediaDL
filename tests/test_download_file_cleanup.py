"""Tests for partial download-file cleanup."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from core.downloads.file_cleanup import cleanup_incomplete_download_files


class TestCleanupIncompleteDownloadFiles(unittest.TestCase):
    def test_removes_only_the_target_and_its_partial_fragments(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            folder = Path(temporary_directory)
            save_path = folder / "video.mp4"
            partial = folder / "video.f137.mp4.part"
            ytdl = folder / "video.f140.m4a.ytdl"
            unrelated_partial = folder / "another-video.mp4.part"
            unrelated_output = folder / "video-preview.jpg"

            for path in (
                save_path,
                partial,
                ytdl,
                unrelated_partial,
                unrelated_output,
            ):
                path.write_bytes(b"test")

            with patch("core.downloads.file_cleanup.time.sleep"):
                cleanup_incomplete_download_files(str(save_path))

            self.assertFalse(save_path.exists())
            self.assertFalse(partial.exists())
            self.assertFalse(ytdl.exists())
            self.assertTrue(unrelated_partial.exists())
            self.assertTrue(unrelated_output.exists())

    def test_missing_output_directory_is_ignored(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            save_path = Path(temporary_directory) / "missing" / "video.mp4"
            with patch("core.downloads.file_cleanup.time.sleep") as sleep:
                cleanup_incomplete_download_files(str(save_path))

        sleep.assert_called_once_with(0.3)

    def test_retries_file_removal_after_a_temporary_os_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            folder = Path(temporary_directory)
            save_path = folder / "video.mp4"
            partial = folder / "video.f137.mp4.part"
            partial.write_bytes(b"partial")
            real_remove = os.remove
            attempts = []

            def remove_with_one_temporary_failure(path):
                attempts.append(path)
                if len(attempts) == 1:
                    raise PermissionError("file is temporarily locked")
                real_remove(path)

            with (
                patch("core.downloads.file_cleanup.time.sleep") as sleep,
                patch(
                    "core.downloads.file_cleanup.os.remove",
                    side_effect=remove_with_one_temporary_failure,
                ),
            ):
                cleanup_incomplete_download_files(str(save_path))

            self.assertFalse(partial.exists())
            self.assertEqual(len(attempts), 2)
            self.assertEqual(
                sleep.call_args_list,
                [call(0.3), call(0.1)],
            )


if __name__ == "__main__":
    unittest.main()
