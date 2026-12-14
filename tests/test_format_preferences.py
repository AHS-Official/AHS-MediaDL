from __future__ import annotations

import unittest

from ahs_mediadl.utils import build_format_list


class FormatPreferenceTests(unittest.TestCase):
    def setUp(self):
        self.info = {
            "formats": [
                {"format_id": "webm-progressive", "height": 720, "vcodec": "vp9", "acodec": "opus", "ext": "webm", "tbr": 1800},
                {"format_id": "mp4-video", "height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "tbr": 1400},
                {"format_id": "mp4-progressive", "height": 480, "vcodec": "avc1", "acodec": "mp4a", "ext": "mp4", "tbr": 1000},
                {"format_id": "audio", "vcodec": "none", "acodec": "opus", "ext": "webm", "abr": 160},
            ]
        }

    def test_mp4_is_preferred_at_same_resolution_without_reencoding(self):
        formats = build_format_list(self.info, prefer_mp4=True)
        video = next(item for item in formats if item["height"] == 720)
        self.assertEqual(video["format_id"], "mp4-video")
        self.assertFalse(video["progressive"])
        self.assertEqual(video["ext"], "mp4")

    def test_default_order_prefers_progressive_when_mp4_preference_is_off(self):
        formats = build_format_list(self.info, prefer_mp4=False)
        video = next(item for item in formats if item["height"] == 720)
        self.assertEqual(video["format_id"], "webm-progressive")
        self.assertTrue(video["progressive"])

    def test_audio_choices_are_retained_after_video_choices(self):
        formats = build_format_list(self.info, prefer_mp4=True)
        self.assertEqual(formats[-1]["format_id"], "audio")
        self.assertEqual(formats[-1]["abr"], 160)


if __name__ == "__main__":
    unittest.main()
