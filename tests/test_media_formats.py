"""Tests for shared yt-dlp media format selectors."""

import unittest

from utils.media_formats import (
    build_audio_format_selector,
    build_video_format_selector,
)


class TestVideoFormatSelector(unittest.TestCase):
    def test_best_quality_is_the_default(self):
        self.assertEqual(
            build_video_format_selector(),
            "bestvideo+bestaudio/best",
        )

    def test_height_limit_is_applied_to_both_fallbacks(self):
        self.assertEqual(
            build_video_format_selector(max_height=720),
            "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        )

    def test_worst_quality_takes_precedence(self):
        self.assertEqual(
            build_video_format_selector(max_height=720, worst=True),
            "worstvideo+worstaudio/worst",
        )


class TestAudioFormatSelector(unittest.TestCase):
    def test_best_quality_is_the_default(self):
        self.assertEqual(
            build_audio_format_selector(),
            "audio:bestaudio:m4a:128",
        )

    def test_worst_quality_selects_lowest_audio_format(self):
        self.assertEqual(
            build_audio_format_selector(worst=True),
            "audio:worstaudio:m4a:128",
        )


if __name__ == "__main__":
    unittest.main()
