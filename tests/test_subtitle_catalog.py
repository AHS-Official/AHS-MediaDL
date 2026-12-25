"""Tests for building normalized subtitle catalogs from yt-dlp metadata."""

import unittest

from utils.subtitles import (
    build_subtitle_catalog,
    resolve_best_subtitle,
    resolve_preferred_subtitle_tracks,
)


class TestBuildSubtitleCatalog(unittest.TestCase):
    def test_combines_manual_and_automatic_tracks_preserving_source_order(self):
        info = {
            "subtitles": {
                "en": [{}],
                "ar": [{}],
            },
            "automatic_captions": {
                "fr": [{}],
                "de-orig": [{}],
            },
        }

        catalog = build_subtitle_catalog(info)

        self.assertEqual(
            list(catalog.items()),
            [
                ("en", {"type": "Manual", "code": "en"}),
                ("ar", {"type": "Manual", "code": "ar"}),
                ("fr", {"type": "Auto", "code": "fr"}),
                ("de-orig", {"type": "Auto", "code": "de-orig"}),
            ],
        )

    def test_manual_track_is_not_overwritten_by_automatic_caption(self):
        info = {
            "subtitles": {"ar": [{}], "fr": [{}]},
            "automatic_captions": {"ar": [{}], "en-orig": [{}]},
        }

        catalog = build_subtitle_catalog(info)

        self.assertEqual(catalog["ar"], {"type": "Manual", "code": "ar"})
        self.assertEqual(catalog["fr"], {"type": "Manual", "code": "fr"})
        self.assertEqual(catalog["en-orig"], {"type": "Auto", "code": "en-orig"})
        self.assertEqual(list(catalog.keys()), ["ar", "fr", "en-orig"])

    def test_excludes_live_chat_and_chat_languages_case_insensitively(self):
        info = {
            "subtitles": {
                "live_chat": [{}],
                "Chat-Replay": [{}],
                "en": [{}],
            },
            "automatic_captions": {
                "LIVE_CHAT": [{}],
                "ar-chat": [{}],
                "ar-orig": [{}],
            },
        }

        catalog = build_subtitle_catalog(info)

        self.assertEqual(
            catalog,
            {
                "en": {"type": "Manual", "code": "en"},
                "ar-orig": {"type": "Auto", "code": "ar-orig"},
            },
        )

    def test_handles_missing_and_invalid_inputs_safely(self):
        self.assertEqual(build_subtitle_catalog(None), {})
        self.assertEqual(build_subtitle_catalog([]), {})
        self.assertEqual(build_subtitle_catalog({}), {})
        self.assertEqual(
            build_subtitle_catalog(
                {"subtitles": None, "automatic_captions": ["ar"]}
            ),
            {},
        )
        self.assertEqual(
            build_subtitle_catalog(
                {"subtitles": {123: [{}], "en": [{}]}, "automatic_captions": None}
            ),
            {"en": {"type": "Manual", "code": "en"}},
        )

    def test_catalog_preserves_existing_selection_policies(self):
        info = {
            "subtitles": {"fr": [{}]},
            "automatic_captions": {"ar": [{}], "ar-orig": [{}]},
        }

        catalog = build_subtitle_catalog(info)

        self.assertEqual(
            resolve_best_subtitle(catalog, primary_lang="ar", secondary_lang="en"),
            (None, None),
        )
        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                catalog, primary_lang="ar", secondary_lang="en"
            ),
            [],
        )

        auto_only_catalog = build_subtitle_catalog(
            {"automatic_captions": {"ar": [{}], "en": [{}], "fr-orig": [{}]}}
        )
        self.assertEqual(
            resolve_best_subtitle(
                auto_only_catalog,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            ("fr-orig", "fallback_auto_orig"),
        )


if __name__ == "__main__":
    unittest.main()
