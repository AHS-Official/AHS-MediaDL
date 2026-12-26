"""Tests for shared yt-dlp media format selectors."""

import unittest

from utils.media_formats import (
    build_audio_format_selector,
    build_quick_format_selector,
    build_video_format_selector,
    resolve_quick_audio_format_id,
    resolve_quick_video_format_id,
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


class TestQuickFormatSelector(unittest.TestCase):
    def test_video_mode_uses_requested_quick_quality(self):
        self.assertEqual(
            build_quick_format_selector("video", 720),
            "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        )
        self.assertEqual(
            build_quick_format_selector("video", "worst"),
            "worstvideo+worstaudio/worst",
        )

    def test_audio_mode_uses_requested_quick_quality(self):
        self.assertEqual(
            build_quick_format_selector("audio", "best"),
            "audio:bestaudio:m4a:128",
        )
        self.assertEqual(
            build_quick_format_selector("audio", "worst"),
            "audio:worstaudio:m4a:128",
        )


class TestQuickFormatResolution(unittest.TestCase):
    def test_video_quality_selects_the_best_matching_height(self):
        options = [
            {
                "has_video": True,
                "has_audio": False,
                "format_id": "v1080",
                "height": 1080,
            },
            {
                "has_video": True,
                "has_audio": False,
                "format_id": "v720",
                "height": 720,
            },
            {
                "has_video": True,
                "has_audio": False,
                "format_id": "v480",
                "height": 480,
            },
        ]
        self.assertEqual(resolve_quick_video_format_id(options, 720), "v720")
        self.assertEqual(resolve_quick_video_format_id(options, 240), "v480")
        self.assertEqual(resolve_quick_video_format_id(options, "worst"), "v480")
        self.assertEqual(resolve_quick_video_format_id(options, "best"), "bestvideo")

    def test_video_resolution_ignores_malformed_and_non_video_entries(self):
        options = [
            None,
            {"has_video": False, "has_audio": True, "format_id": "a128", "abr": 128},
            {
                "has_video": True,
                "has_audio": False,
                "format_id": "bad-height",
                "height": "x",
            },
        ]
        self.assertEqual(resolve_quick_video_format_id(options, 720), "bestvideo")
        self.assertEqual(resolve_quick_video_format_id(options, "worst"), "")

    def test_audio_quality_selects_the_highest_or_lowest_bitrate(self):
        options = [
            {"has_video": False, "has_audio": True, "format_id": "a160", "abr": 160},
            {"has_video": False, "has_audio": True, "format_id": "a96", "abr": 96},
        ]
        self.assertEqual(resolve_quick_audio_format_id(options, "best"), "bestaudio")
        self.assertEqual(resolve_quick_audio_format_id(options, "worst"), "a96")
        self.assertEqual(resolve_quick_audio_format_id(options, "high"), "a160")

    def test_audio_resolution_uses_total_bitrate_as_fallback(self):
        options = [
            {
                "has_video": False,
                "has_audio": True,
                "format_id": "a1",
                "abr": 0,
                "tbr": 96,
            },
            {
                "has_video": False,
                "has_audio": True,
                "format_id": "a2",
                "abr": "bad",
                "tbr": 128,
            },
        ]
        self.assertEqual(resolve_quick_audio_format_id(options, "worst"), "a1")


if __name__ == "__main__":
    unittest.main()
