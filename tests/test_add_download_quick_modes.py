"""Behavioral tests for quick-download format selection."""

import unittest

from gui.pages.search_page import SearchPage


class TestQuickDownloadFormatSelection(unittest.TestCase):
    def test_video_best_and_worst_follow_available_quality_order(self):
        formats = [
            {"type": "video", "format_code": "bestvideo[height<=1080]+bestaudio"},
            {"type": "video", "format_code": "bestvideo[height<=720]+bestaudio"},
            {"type": "video", "format_code": "bestvideo[height<=480]+bestaudio"},
        ]
        self.assertEqual(SearchPage._select_quick_format_index(formats, "video", "best"), 0)
        self.assertEqual(SearchPage._select_quick_format_index(formats, "video", "worst"), 2)

    def test_video_quality_is_a_ceiling(self):
        formats = [
            {"type": "video", "format_code": "bestvideo[height<=1080]+bestaudio"},
            {"type": "video", "format_code": "bestvideo[height<=720]+bestaudio"},
            {"type": "video", "format_code": "bestvideo[height<=480]+bestaudio"},
        ]
        self.assertEqual(SearchPage._select_quick_format_index(formats, "video", 720), 1)
        self.assertEqual(SearchPage._select_quick_format_index(formats, "video", 360), -1)

    def test_audio_best_and_worst_follow_available_formats(self):
        formats = [
            {"type": "audio", "format_code": "audio:251:webm:160"},
            {"type": "audio", "format_code": "audio:140:m4a:128"},
        ]
        self.assertEqual(SearchPage._select_quick_format_index(formats, "audio", "best"), 0)
        self.assertEqual(SearchPage._select_quick_format_index(formats, "audio", "worst"), 1)

    def test_playlist_quick_format_selectors(self):
        self.assertEqual(
            SearchPage._quick_playlist_format("video", 720),
            "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        )
        self.assertEqual(
            SearchPage._quick_playlist_format("audio", "worst"),
            "audio:worstaudio:m4a:128",
        )
        self.assertEqual(
            SearchPage._quick_playlist_format("video", "worst"),
            "worstvideo+worstaudio/worst",
        )


if __name__ == "__main__":
    unittest.main()
