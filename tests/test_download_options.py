from __future__ import annotations

import unittest

from ahs_mediadl.ui.download_options import (
    DEFAULT_DOWNLOAD_OPTIONS,
    download_options_from_settings,
    normalize_download_options,
)


class DownloadOptionsTests(unittest.TestCase):
    def test_default_options_are_safe_and_do_not_embed_subtitles(self):
        result = normalize_download_options({})
        self.assertEqual(result, DEFAULT_DOWNLOAD_OPTIONS)
        self.assertFalse(result["embed_subtitles"])
        self.assertEqual(result["video_container"], "auto")

    def test_valid_options_are_preserved(self):
        result = normalize_download_options({
            "embed_thumbnail": False,
            "embed_metadata": False,
            "embed_subtitles": True,
            "video_container": "mkv",
            "subtitle_format": "ass",
            "audio_format": "flac",
        })
        self.assertEqual(result, {
            "embed_thumbnail": False,
            "embed_metadata": False,
            "embed_subtitles": True,
            "video_container": "mkv",
            "subtitle_format": "ass",
            "audio_format": "flac",
        })

    def test_invalid_values_fall_back_to_safe_defaults(self):
        result = normalize_download_options({
            "embed_thumbnail": "false",
            "embed_metadata": None,
            "embed_subtitles": 1,
            "video_container": "avi",
            "subtitle_format": "smi",
            "audio_format": "unknown",
        })
        self.assertEqual(result, DEFAULT_DOWNLOAD_OPTIONS)

    def test_persisted_settings_are_normalized_for_dialog_defaults(self):
        result = download_options_from_settings({"video_container": "mp4", "audio_format": "opus"})
        self.assertEqual(result["video_container"], "mp4")
        self.assertEqual(result["audio_format"], "opus")
        self.assertTrue(result["embed_thumbnail"])

    def test_input_mapping_is_not_mutated(self):
        source = {"video_container": "mkv"}
        normalize_download_options(source)
        self.assertEqual(source, {"video_container": "mkv"})


if __name__ == "__main__":
    unittest.main()
