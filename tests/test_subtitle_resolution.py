"""Tests for Qt-free subtitle resolution helpers used by DownloadWorker."""

import unittest

from core.downloads.subtitle_resolution import (
    extract_subtitle_track_languages,
    resolve_playlist_subtitle_tracks,
    select_subtitle_catalog_from_info,
)


class TestExtractSubtitleTrackLanguages(unittest.TestCase):
    def test_deduplicates_and_strips_track_languages_in_order(self):
        tracks = [
            {"language": " ar ", "kind": "manual"},
            {"language": "en", "kind": "manual"},
            {"language": "ar", "kind": "manual"},
            {"language": ""},
            "invalid",
            None,
        ]

        self.assertEqual(extract_subtitle_track_languages(tracks), ["ar", "en"])

    def test_empty_or_none_returns_empty_list(self):
        self.assertEqual(extract_subtitle_track_languages(None), [])
        self.assertEqual(extract_subtitle_track_languages([]), [])


class TestSelectSubtitleCatalogFromInfo(unittest.TestCase):
    def test_unwraps_first_entry_from_playlist_metadata(self):
        info = {
            "_type": "playlist",
            "entries": [
                {
                    "subtitles": {"ar": [{}], "live_chat": [{}]},
                    "automatic_captions": {"en-orig": [{}]},
                }
            ],
        }

        self.assertEqual(
            select_subtitle_catalog_from_info(info),
            {
                "ar": {"type": "Manual", "code": "ar"},
                "en-orig": {"type": "Auto", "code": "en-orig"},
            },
        )

    def test_handles_empty_playlist_and_invalid_info(self):
        self.assertEqual(
            select_subtitle_catalog_from_info({"_type": "playlist", "entries": []}),
            {},
        )
        self.assertEqual(select_subtitle_catalog_from_info(None), {})
        self.assertEqual(select_subtitle_catalog_from_info(["bad"]), {})


class TestResolvePlaylistSubtitleTracks(unittest.TestCase):
    def test_applies_policy_overrides_and_download_both(self):
        catalog = {
            "en": {"type": "Manual", "code": "en"},
            "ar": {"type": "Manual", "code": "ar"},
            "fr-orig": {"type": "Auto", "code": "fr-orig"},
        }

        selected = resolve_playlist_subtitle_tracks(
            catalog,
            policy={
                "primary_language": "en",
                "secondary_language": "ar",
                "download_both": True,
                "allow_any_language": False,
            },
            default_primary="de",
            default_secondary="es",
            default_fallback=True,
        )

        self.assertEqual(
            selected,
            [
                {"language": "en", "kind": "manual"},
                {"language": "ar", "kind": "manual"},
            ],
        )

    def test_falls_back_to_defaults_and_blocks_non_original_auto_captions(self):
        catalog = {
            "ar": {"type": "Auto", "code": "ar"},
            "en-orig": {"type": "Auto", "code": "en-orig"},
        }

        selected = resolve_playlist_subtitle_tracks(
            catalog,
            policy={},
            default_primary="ar",
            default_secondary="en",
            default_fallback=False,
        )

        self.assertEqual(selected, [{"language": "en-orig", "kind": "auto"}])


if __name__ == "__main__":
    unittest.main()
