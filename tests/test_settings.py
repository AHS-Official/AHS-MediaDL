from __future__ import annotations

import os
import unittest

from ahs_mediadl.ui.settings import (
    AUDIO_FORMATS,
    DEFAULT_SETTINGS,
    normalize_settings,
    reset_known_settings,
)


class SettingsTests(unittest.TestCase):
    def test_defaults_are_added_without_losing_unknown_keys(self):
        settings = normalize_settings({"future_feature": {"enabled": True}})
        self.assertEqual(settings["download_dir"], os.path.abspath(os.path.expanduser(DEFAULT_SETTINGS["download_dir"])))
        self.assertEqual(settings["language"], "ar")
        self.assertTrue(settings["prefer_mp4"])
        self.assertTrue(settings["embed_thumbnail"])
        self.assertTrue(settings["embed_metadata"])
        self.assertFalse(settings["embed_subtitles"])
        self.assertEqual(settings["video_container"], "auto")
        self.assertEqual(settings["subtitle_format"], "srt")
        self.assertEqual(settings["retry_attempts"], 3)
        self.assertEqual(settings["yt_dlp_preference"], "auto")
        self.assertEqual(settings["ffmpeg_preference"], "auto")
        self.assertEqual(settings["future_feature"], {"enabled": True})

    def test_invalid_values_fall_back_to_safe_defaults(self):
        settings = normalize_settings({
            "download_dir": "  ",
            "prefer_mp4": "yes",
            "max_concurrent_downloads": 99,
            "retry_attempts": 4,
            "quick_video_max_height": 9999,
            "quick_audio_format": "unknown",
            "video_container": "avi",
            "subtitle_format": "invalid",
            "embed_subtitles": "yes",
            "language": "xx",
        })
        self.assertEqual(settings["max_concurrent_downloads"], 3)
        self.assertEqual(settings["language"], "ar")
        self.assertEqual(settings["retry_attempts"], 3)
        self.assertIsNone(settings["quick_video_max_height"])
        self.assertEqual(settings["quick_audio_format"], "mp3")
        self.assertEqual(settings["video_container"], "auto")
        self.assertEqual(settings["subtitle_format"], "srt")
        self.assertFalse(settings["embed_subtitles"])
        self.assertEqual(settings["yt_dlp_preference"], "auto")
        self.assertEqual(settings["ffmpeg_preference"], "auto")
        self.assertIn(settings["audio_format"], AUDIO_FORMATS)

    def test_application_language_accepts_arabic_and_english(self):
        self.assertEqual(normalize_settings({"language": "en"})["language"], "en")
        self.assertEqual(normalize_settings({"language": "AR"})["language"], "ar")

    def test_quick_quality_best_and_supported_heights(self):
        self.assertIsNone(normalize_settings({"quick_video_max_height": "best"})["quick_video_max_height"])
        self.assertEqual(normalize_settings({"quick_video_max_height": 1080})["quick_video_max_height"], 1080)

    def test_playlist_settings_have_safe_defaults_and_distinct_languages(self):
        settings = normalize_settings({})
        self.assertFalse(settings["playlist_smart_subtitles"])
        self.assertEqual(settings["playlist_primary_language"], "ar")
        self.assertEqual(settings["playlist_secondary_language"], "en")
        self.assertNotEqual(settings["playlist_primary_language"], settings["playlist_secondary_language"])
        self.assertEqual(settings["playlist_mix_limit"], 25)

    def test_playlist_custom_mix_limit_is_normalized(self):
        settings = normalize_settings({
            "playlist_mix_limit": "custom",
            "playlist_mix_custom_limit": 250,
        })
        self.assertEqual(settings["playlist_mix_limit"], "custom")
        self.assertEqual(settings["playlist_mix_custom_limit"], 250)

    def test_normal_and_quick_audio_preferences_are_independent(self):
        settings = normalize_settings({"audio_format": "flac", "quick_audio_format": "opus"})
        self.assertEqual(settings["audio_format"], "flac")
        self.assertEqual(settings["quick_audio_format"], "opus")

    def test_tool_preferences_are_validated(self):
        settings = normalize_settings({"yt_dlp_preference": "managed", "ffmpeg_preference": "system"})
        self.assertEqual(settings["yt_dlp_preference"], "managed")
        self.assertEqual(settings["ffmpeg_preference"], "system")
        invalid = normalize_settings({"yt_dlp_preference": "sudo", "ffmpeg_preference": None})
        self.assertEqual(invalid["yt_dlp_preference"], "auto")
        self.assertEqual(invalid["ffmpeg_preference"], "auto")

    def test_restore_defaults_resets_known_values_but_preserves_future_values(self):
        restored = reset_known_settings({
            "download_dir": "/tmp/custom",
            "system_notifications": True,
            "future_setting": "keep",
        })
        self.assertEqual(restored["download_dir"], os.path.abspath(os.path.expanduser(DEFAULT_SETTINGS["download_dir"])))
        self.assertFalse(restored["system_notifications"])
        self.assertEqual(restored["future_setting"], "keep")


if __name__ == "__main__":
    unittest.main()
