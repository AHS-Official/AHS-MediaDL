import unittest

import utils.locales as locales
from utils.file_filters import build_media_save_filters


class TestMediaFileFilters(unittest.TestCase):
    def setUp(self):
        self.previous_language = locales.lang

    def tearDown(self):
        locales.set_current_language(self.previous_language)

    def test_audio_filter_uses_localized_label(self):
        locales.set_current_language("en")
        self.assertEqual(build_media_save_filters("mp4", "mp3", True), "Audio Files (*.mp3)")
        locales.set_current_language("ar")
        self.assertEqual(build_media_save_filters("mp4", "mp3", True), "ملفات صوتية (*.mp3)")

    def test_video_filter_keeps_preferred_format_first(self):
        locales.set_current_language("en")
        filters = build_media_save_filters("mkv", "mp3", False)
        self.assertEqual(filters.split(";;")[0], "MKV Video (*.mkv)")
        self.assertEqual(len(filters.split(";;")), 4)
        locales.set_current_language("ar")
        filters = build_media_save_filters("mp4", "mp3", False)
        self.assertEqual(filters.split(";;")[0], "فيديو MP4 (*.mp4)")


if __name__ == "__main__":
    unittest.main()
