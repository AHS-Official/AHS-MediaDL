"""Behavior tests for subtitle selection, language labels, and LRC conversion."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from utils.subtitles import (
    convert_to_lrc,
    get_full_language_name,
    resolve_best_subtitle,
    resolve_preferred_subtitle_tracks,
)


class TestResolveBestSubtitle(unittest.TestCase):
    def test_empty_subtitle_collection_returns_no_match(self):
        self.assertEqual(resolve_best_subtitle({}), (None, None))

    def test_primary_manual_subtitle_has_highest_priority(self):
        subtitles = {
            "en": {"type": "Manual"},
            "ar-orig": {"type": "Auto"},
            "ar-EG": {"type": "Manual"},
        }

        self.assertEqual(
            resolve_best_subtitle(subtitles, primary_lang="ar", secondary_lang="en"),
            ("ar-EG", "primary_manual"),
        )

    def test_secondary_manual_is_selected_when_primary_manual_is_missing(self):
        subtitles = {"EN-us": {"type": "Manual"}, "fr": {"type": "Auto"}}

        self.assertEqual(
            resolve_best_subtitle(subtitles, primary_lang="ar", secondary_lang="en"),
            ("EN-us", "secondary_manual"),
        )

    def test_other_manual_language_blocks_preferred_automatic_track(self):
        subtitles = {
            "ar-original": {"type": "Auto"},
            "fr": {"type": "Manual"},
        }

        self.assertEqual(
            resolve_best_subtitle(subtitles, primary_lang="ar", secondary_lang="en"),
            (None, None),
        )

    def test_fallback_manual_beats_preferred_automatic_track(self):
        subtitles = {
            "ar-orig": {"type": "Auto"},
            "fr": {"type": "Manual"},
        }

        self.assertEqual(
            resolve_best_subtitle(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            ("fr", "fallback_manual"),
        )

    def test_primary_auto_original_is_selected_when_no_manual_tracks_exist(self):
        subtitles = {
            "en-orig": {"type": "Auto"},
            "ar-original": {"type": "Auto"},
        }

        self.assertEqual(
            resolve_best_subtitle(subtitles, primary_lang="ar", secondary_lang="en"),
            ("ar-original", "primary_auto_orig"),
        )

    def test_secondary_auto_original_is_selected_when_primary_is_missing(self):
        subtitles = {"en-orig": {"type": "Auto"}}

        self.assertEqual(
            resolve_best_subtitle(subtitles, primary_lang="ar", secondary_lang="en"),
            ("en-orig", "secondary_auto_orig"),
        )

    def test_non_original_automatic_tracks_are_never_selected(self):
        subtitles = {"ar": {"type": "Auto"}, "en": {"type": "Auto"}}

        self.assertEqual(
            resolve_best_subtitle(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            (None, None),
        )

    def test_fallback_prefers_first_manual_track(self):
        subtitles = {
            "fr": {"type": "Manual"},
            "de": {"type": "Manual"},
            "es-orig": {"type": "Auto"},
        }

        self.assertEqual(
            resolve_best_subtitle(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            ("fr", "fallback_manual"),
        )

    def test_fallback_uses_auto_original_only_when_no_manual_track_exists(self):
        subtitles = {"fr-original": {"type": "Auto"}, "de": {"type": "Auto"}}

        self.assertEqual(
            resolve_best_subtitle(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            ("fr-original", "fallback_auto_orig"),
        )

    def test_fallback_without_eligible_tracks_returns_no_match(self):
        subtitles = {"fr": {"type": "Auto"}}

        self.assertEqual(
            resolve_best_subtitle(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            (None, None),
        )


class TestResolvePreferredSubtitleTracks(unittest.TestCase):
    def test_primary_manual_is_selected_before_secondary(self):
        subtitles = {
            "en": {"type": "Manual"},
            "ar-EG": {"type": "Manual"},
            "ar-orig": {"type": "Auto"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles, primary_lang="ar", secondary_lang="en"
            ),
            [{"language": "ar-EG", "kind": "manual"}],
        )

    def test_download_both_selects_both_preferred_manual_languages(self):
        subtitles = {
            "en-US": {"type": "Manual"},
            "ar": {"type": "Manual"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                download_both=True,
            ),
            [
                {"language": "ar", "kind": "manual"},
                {"language": "en-US", "kind": "manual"},
            ],
        )

    def test_other_manual_language_blocks_preferred_automatic_track(self):
        subtitles = {
            "ar-original": {"type": "Auto"},
            "fr": {"type": "Manual"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles, primary_lang="ar", secondary_lang="en"
            ),
            [],
        )

    def test_allow_any_falls_back_to_manual_before_automatic(self):
        subtitles = {
            "ar-orig": {"type": "Auto"},
            "fr": {"type": "Manual"},
            "de": {"type": "Manual"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            [{"language": "fr", "kind": "manual"}],
        )

    def test_allow_any_and_download_both_select_two_manual_fallback_tracks(self):
        subtitles = {
            "fr": {"type": "Manual"},
            "de": {"type": "Manual"},
            "ar-orig": {"type": "Auto"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                download_both=True,
                fallback_enabled=True,
            ),
            [
                {"language": "fr", "kind": "manual"},
                {"language": "de", "kind": "manual"},
            ],
        )

    def test_preferred_automatic_original_is_selected_only_when_no_manual_exists(self):
        subtitles = {
            "en-orig": {"type": "Auto"},
            "ar-original": {"type": "Auto"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles, primary_lang="ar", secondary_lang="en"
            ),
            [{"language": "ar-original", "kind": "auto"}],
        )

    def test_automatic_non_original_tracks_are_ignored_even_with_fallback(self):
        subtitles = {
            "ar": {"type": "Auto"},
            "fr": {"type": "Auto"},
        }

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            [],
        )

    def test_auto_original_fallback_requires_allow_any(self):
        subtitles = {"fr-original": {"type": "Auto"}}

        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles, primary_lang="ar", secondary_lang="en"
            ),
            [],
        )
        self.assertEqual(
            resolve_preferred_subtitle_tracks(
                subtitles,
                primary_lang="ar",
                secondary_lang="en",
                fallback_enabled=True,
            ),
            [{"language": "fr-original", "kind": "auto"}],
        )


class TestGetFullLanguageName(unittest.TestCase):
    @patch("utils.locales.tr", side_effect=lambda key: f"localized:{key}")
    def test_uses_localized_names_for_supported_ui_languages(self, translate):
        self.assertEqual(get_full_language_name("ar"), "localized:lang_ar_name")
        self.assertEqual(get_full_language_name("EN-us"), "localized:lang_en_name")
        self.assertEqual(get_full_language_name("fr"), "localized:lang_fr_name")
        self.assertGreaterEqual(translate.call_count, 3)

    @patch("utils.locales.tr", side_effect=lambda key: f"localized:{key}")
    def test_uses_iso_language_table_for_other_known_languages(self, _translate):
        self.assertEqual(get_full_language_name("af"), "Afrikaans")
        self.assertEqual(get_full_language_name("ja-JP"), "Japanese")
        self.assertEqual(get_full_language_name("zh-Hant"), "localized:lang_zh_name")

    @patch("utils.locales.tr", side_effect=lambda key: f"localized:{key}")
    def test_unknown_language_code_is_returned_uppercase(self, _translate):
        self.assertEqual(get_full_language_name("xyz"), "XYZ")

    @patch("utils.locales.tr", side_effect=lambda key: f"localized:{key}")
    def test_empty_language_code_returns_empty_name(self, _translate):
        self.assertEqual(get_full_language_name(""), "")


class TestConvertToLrc(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _convert(self, source_text):
        source = self.directory / "captions.vtt"
        target = self.directory / "captions.lrc"
        source.write_text(source_text, encoding="utf-8")
        result = convert_to_lrc(str(source), str(target))
        return result, target.read_text(encoding="utf-8") if target.exists() else None

    def test_missing_source_file_returns_false(self):
        self.assertFalse(
            convert_to_lrc(str(self.directory / "missing.vtt"), str(self.directory / "out.lrc"))
        )

    def test_converts_vtt_header_sequence_numbers_and_html_tags(self):
        result, output = self._convert(
            "WEBVTT\n\n"
            "1\n"
            "00:00:01.23 --> 00:00:03.00\n"
            "<b>Hello</b> <i>world</i>\n\n"
            "2\n"
            "00:00:04.567 --> 00:00:05.000\n"
            "Second line\n"
        )

        self.assertTrue(result)
        self.assertEqual(output, "[00:01.23]Hello world\n[00:04.56]Second line")

    def test_converts_srt_timestamp_and_combines_multiline_cue_text(self):
        result, output = self._convert(
            "1\n01:02:03,456 --> 01:02:05,000\nFirst line\n<c.color>second line</c>\n\n"
        )

        self.assertTrue(result)
        self.assertEqual(output, "[62:03.45]First line second line")

    def test_note_blocks_and_non_timestamp_lines_are_ignored(self):
        result, output = self._convert(
            "WEBVTT\n"
            "NOTE generated by test\n\n"
            "not a timestamp --> still ignored\n"
            "00:00:02.00 --> 00:00:03.00\n"
            "Lyrics\n"
        )

        self.assertTrue(result)
        self.assertEqual(output, "[00:02.00]Lyrics")

    def test_empty_captions_create_empty_lrc_file(self):
        result, output = self._convert("WEBVTT\n\nNOTE no captions\n")

        self.assertTrue(result)
        self.assertEqual(output, "")

    def test_markup_only_cue_does_not_create_an_lrc_line(self):
        result, output = self._convert("00:00:01.00 --> 00:00:02.00\n<b></b>\n")

        self.assertTrue(result)
        self.assertEqual(output, "")

    def test_final_cue_is_written_without_trailing_blank_line(self):
        result, output = self._convert("00:00:09.90 --> 00:00:10.00\nFinal words")

        self.assertTrue(result)
        self.assertEqual(output, "[00:09.90]Final words")

    def test_read_error_returns_false_and_logs_warning(self):
        source = self.directory / "captions.vtt"
        target = self.directory / "captions.lrc"
        source.write_text("00:00:01.00 --> 00:00:02.00\nText", encoding="utf-8")

        with (
            patch("builtins.open", side_effect=OSError("disk unavailable")),
            patch("utils.logger.logger.warning") as warning,
        ):
            self.assertFalse(convert_to_lrc(str(source), str(target)))

        warning.assert_called_once()

    def test_write_error_returns_false_and_logs_warning(self):
        source = self.directory / "captions.vtt"
        target = self.directory / "captions.lrc"
        source.write_text("00:00:01.00 --> 00:00:02.00\nText", encoding="utf-8")

        from unittest.mock import mock_open

        read_handle = mock_open(read_data="00:00:01.00 --> 00:00:02.00\nText").return_value

        def fail_output_open(path, *args, **kwargs):
            if str(path) == str(source):
                return read_handle
            raise OSError("output is read-only")

        with (
            patch("builtins.open", side_effect=fail_output_open),
            patch("utils.logger.logger.warning") as warning,
        ):
            self.assertFalse(convert_to_lrc(str(source), str(target)))

        warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
