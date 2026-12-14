from __future__ import annotations

import unittest

from ahs_mediadl.services.playlist_service import (
    is_dynamic_mix,
    is_explicit_playlist_url,
    is_video_in_playlist_url,
    normalize_playlist_entry,
    normalize_playlist_settings,
    playlist_limit,
)
from ahs_mediadl.services.subtitle_service import SubtitleService


class PlaylistPolicyTests(unittest.TestCase):
    def test_video_url_with_playlist_requires_choice(self):
        url = "https://www.youtube.com/watch?v=video123&list=PL123"
        self.assertTrue(is_video_in_playlist_url(url))
        self.assertFalse(is_explicit_playlist_url(url))

    def test_youtu_be_video_with_list_parameter_requires_scope_choice(self):
        self.assertTrue(is_video_in_playlist_url("https://youtu.be/abc123?list=PL123"))
        self.assertFalse(is_explicit_playlist_url("https://youtu.be/abc123?list=PL123"))

    def test_explicit_playlist_url_is_detected(self):
        self.assertTrue(is_explicit_playlist_url("https://www.youtube.com/playlist?list=PL123"))
        self.assertFalse(is_explicit_playlist_url("https://www.youtube.com/watch?v=video123"))

    def test_mix_detection_is_limited_to_youtube_dynamic_mix_ids(self):
        self.assertTrue(is_dynamic_mix({"id": "RDMM", "extractor_key": "YoutubeTab"}))
        self.assertFalse(is_dynamic_mix({"id": "PL123", "extractor_key": "YoutubeTab"}))
        self.assertFalse(is_dynamic_mix({"id": "RDMM", "extractor_key": "SoundCloud"}))

    def test_mix_custom_limit_and_normalization(self):
        settings = normalize_playlist_settings({
            "playlist_mix_limit": "custom",
            "playlist_mix_custom_limit": 333,
        })
        self.assertEqual(playlist_limit(settings), 333)
        self.assertEqual(playlist_limit(normalize_playlist_settings({"playlist_mix_limit": 100})), 100)

    def test_invalid_playlist_settings_use_safe_values(self):
        settings = normalize_playlist_settings({
            "playlist_primary_language": "xx",
            "playlist_secondary_language": "ar",
            "playlist_mix_custom_limit": 9999,
            "playlist_subtitle_format": "exe",
            "playlist_smart_subtitles": "yes",
        })
        self.assertEqual(settings["playlist_primary_language"], "ar")
        self.assertNotEqual(settings["playlist_primary_language"], settings["playlist_secondary_language"])
        self.assertEqual(settings["playlist_mix_custom_limit"], 25)
        self.assertEqual(settings["playlist_subtitle_format"], "srt")
        self.assertFalse(settings["playlist_smart_subtitles"])

    def test_malformed_thumbnail_metadata_does_not_break_flat_entry_normalization(self):
        entry = normalize_playlist_entry(
            {
                "id": "abc123", "url": "abc123", "title": "Example",
                "thumbnails": [
                    {"url": "https://img/low", "width": "not-a-number"},
                    {"url": "https://img/high", "width": 640},
                ],
                "playlist_index": "bad-index",
            },
            3,
            parent_extractor="YoutubeTab",
        )
        self.assertEqual(entry["thumbnail_url"], "https://img/high")
        self.assertEqual(entry["playlist_index"], 3)

    def test_private_and_deleted_playlist_entries_are_excluded(self):
        self.assertIsNone(normalize_playlist_entry({"id": "x", "title": "Private video", "url": "https://v/x"}, 1))
        self.assertIsNone(normalize_playlist_entry({"id": "x", "title": "Video", "url": "https://v/x", "availability": "private"}, 1))
        self.assertIsNone(normalize_playlist_entry({"title": "Video"}, 1))

    def test_flat_youtube_entry_is_normalized_to_video_url(self):
        entry = normalize_playlist_entry(
            {"id": "abc123", "url": "abc123", "title": "Example", "duration": "90"},
            4,
            parent_extractor="YoutubeTab",
        )
        self.assertEqual(entry["url"], "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(entry["playlist_index"], 4)
        self.assertEqual(entry["duration"], 90)


class SmartSubtitleTests(unittest.TestCase):
    def setUp(self):
        self.service = SubtitleService()

    def test_manual_primary_secondary_are_selected_before_automatic(self):
        info = {
            "subtitles": {
                "ar": [{"ext": "srt", "url": "https://subs/ar"}],
                "en": [{"ext": "srt", "url": "https://subs/en"}],
            },
            "automatic_captions": {
                "ar": [{"ext": "vtt", "url": "https://auto/ar"}],
            },
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en"
        )
        self.assertEqual([track.language for track in selected.tracks], ["ar", "en"])
        self.assertTrue(all(track.kind == "manual" for track in selected.tracks))

    def test_manual_primary_prevents_mixing_automatic_secondary(self):
        info = {
            "subtitles": {"ar": [{"ext": "srt", "url": "https://subs/ar"}]},
            "automatic_captions": {"en": [{"ext": "vtt", "url": "https://auto/en"}]},
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en"
        )
        self.assertEqual([(track.language, track.kind) for track in selected.tracks], [
            ("ar", "manual")
        ])

    def test_original_automatic_tracks_are_fallback_when_no_manual_tracks_exist(self):
        info = {
            "automatic_captions": {
                "ar": [{"ext": "vtt", "url": "https://auto/ar"}],
                "en": [{"ext": "vtt", "url": "https://auto/en"}],
            }
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en"
        )
        self.assertEqual([(track.language, track.kind) for track in selected.tracks], [
            ("ar", "automatic"), ("en", "automatic")
        ])

    def test_auto_translated_tracks_are_never_selected(self):
        info = {
            "automatic_captions": {
                "ar": [{"ext": "vtt", "url": "https://auto/ar?tlang=ar"}],
                "fr": [{"ext": "vtt", "url": "https://auto/fr?tlang=fr", "name": "French translated"}],
            }
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en", allow_any_language=True
        )
        self.assertEqual(selected.tracks, ())
        self.assertIn("استبعاد الترجمات الآلية", selected.status)

    def test_allow_any_prefers_manual_other_language_before_automatic(self):
        info = {
            "subtitles": {"de": [{"ext": "srt", "url": "https://subs/de"}]},
            "automatic_captions": {"tr": [{"ext": "vtt", "url": "https://auto/tr"}]},
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en", allow_any_language=True
        )
        self.assertEqual([(track.language, track.kind) for track in selected.tracks], [
            ("de", "manual")
        ])

    def test_allow_any_selects_distinct_manual_languages_not_multiple_formats_of_one_language(self):
        info = {
            "subtitles": {
                "de": [
                    {"ext": "srt", "url": "https://subs/de-srt"},
                    {"ext": "vtt", "url": "https://subs/de-vtt"},
                ],
                "fr": [{"ext": "srt", "url": "https://subs/fr"}],
            }
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en", allow_any_language=True
        )
        self.assertEqual([track.language for track in selected.tracks], ["de", "fr"])

    def test_allow_any_falls_back_to_original_automatic_when_no_manual_exist(self):
        info = {
            "automatic_captions": {"tr": [{"ext": "vtt", "url": "https://auto/tr"}]},
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en", allow_any_language=True
        )
        self.assertEqual([(track.language, track.kind) for track in selected.tracks], [
            ("tr", "automatic")
        ])

    def test_unrequested_original_automatic_track_is_not_mislabeled_as_translation(self):
        info = {
            "automatic_captions": {"de": [{"ext": "vtt", "url": "https://auto/de"}]},
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en", allow_any_language=False
        )
        self.assertEqual(selected.tracks, ())
        self.assertEqual(selected.status, "لا توجد ترجمة متاحة باللغات المحددة")

    def test_allow_any_off_does_not_choose_unrequested_manual_or_automatic(self):
        info = {
            "subtitles": {"de": [{"ext": "srt", "url": "https://subs/de"}]},
            "automatic_captions": {"tr": [{"ext": "vtt", "url": "https://auto/tr"}]},
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en", allow_any_language=False
        )
        self.assertEqual(selected.tracks, ())

    def test_smart_options_write_only_the_selected_caption_origin(self):
        info = {
            "subtitles": {"ar": [{"ext": "srt", "url": "https://subs/ar"}]},
            "automatic_captions": {"en": [{"ext": "vtt", "url": "https://auto/en"}]},
        }
        selected = self.service.select_smart_tracks(
            info, primary_language="ar", secondary_language="en"
        )
        options = self.service.build_smart_options(selected, subtitle_format="srt", embed=True)
        self.assertEqual(options["subtitleslangs"], ["ar"])
        self.assertTrue(options["writesubtitles"])
        self.assertFalse(options["writeautomaticsub"])
        self.assertTrue(options["embedsubtitles"])

    def test_primary_and_secondary_cannot_be_the_same(self):
        with self.assertRaises(ValueError):
            self.service.select_smart_tracks(
                {}, primary_language="ar", secondary_language="ar"
            )


if __name__ == "__main__":
    unittest.main()
