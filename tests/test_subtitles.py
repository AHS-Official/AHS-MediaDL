"""Tests for anti-ban subtitle extraction, sorting, resolution, and yt-dlp flags."""

from __future__ import annotations

import tempfile
import unittest

from ahs_mediadl.config import AppSettings
from ahs_mediadl.downloader import build_ytdlp_command
from ahs_mediadl.models import DownloadItem, DownloadOptions, PresetType, SubtitleOption
from ahs_mediadl.subtitles import (
    extract_available_subtitles,
    language_choices,
    resolve_subtitles,
    sort_subtitle_options,
)


class TestSubtitles(unittest.TestCase):
    def test_extract_filters_translated_auto_captions(self) -> None:
        info = {
            "subtitles": {
                "ar": [{"name": "Arabic"}],
                "live_chat": [{"name": "Live Chat"}],
            },
            "automatic_captions": {
                "ar": [{"name": "Arabic"}],
                "en": [{"name": "English"}],
                "fr": [{"name": "French"}],
                "en-orig": [{"name": "English (Original)"}],
            },
        }
        subs = extract_available_subtitles(info)
        codes = [(s.lang_code, s.is_auto) for s in subs]
        self.assertEqual(codes, [("ar", False), ("en-orig", True)])

    def test_secondary_excludes_primary_and_settings_prevent_collision(self) -> None:
        choices = language_choices("en", exclude_code="ar", include_none=True, none_label="None")
        codes = [c for c, _ in choices]
        self.assertIn("none", codes)
        self.assertNotIn("ar", codes)
        self.assertIn("en", codes)

        s = AppSettings(primary_subtitle_lang="en", secondary_subtitle_lang="en")
        self.assertEqual(s.secondary_subtitle_lang, "none")

    def test_sort_and_resolve_priority_rules(self) -> None:
        available = [
            SubtitleOption(lang_code="fr", name="French", is_auto=False),
            SubtitleOption(lang_code="en", name="English", is_auto=False),
            SubtitleOption(lang_code="ar", name="Arabic", is_auto=False),
            SubtitleOption(lang_code="ja-orig", name="Japanese (Original)", is_auto=True),
        ]
        sorted_list = sort_subtitle_options(available, primary="ar", secondary="en")
        self.assertEqual([s.lang_code for s in sorted_list], ["ar", "en", "fr", "ja-orig"])

        # Single mode picks primary
        r1 = resolve_subtitles(available, primary="ar", secondary="en", download_both=False)
        self.assertEqual(r1.manual_langs, ["ar"])
        self.assertEqual(r1.auto_langs, [])

        # Both mode picks primary + secondary
        r2 = resolve_subtitles(available, primary="ar", secondary="en", download_both=True)
        self.assertEqual(r2.manual_langs, ["ar", "en"])

        # Manual secondary beats auto-orig primary in single mode; both mode takes both
        mixed = [
            SubtitleOption(lang_code="ar-orig", name="Arabic (Original)", is_auto=True),
            SubtitleOption(lang_code="en", name="English", is_auto=False),
        ]
        r_single = resolve_subtitles(mixed, primary="ar", secondary="en", download_both=False)
        self.assertEqual(r_single.manual_langs, ["en"])
        self.assertEqual(r_single.auto_langs, [])

        r_both = resolve_subtitles(mixed, primary="ar", secondary="en", download_both=True)
        self.assertEqual(r_both.manual_langs, ["en"])
        self.assertEqual(r_both.auto_langs, ["ar-orig"])

    def test_allow_any_fallback_picks_only_one_safe_track(self) -> None:
        manual_only = [
            SubtitleOption(lang_code="fr", name="French", is_auto=False),
            SubtitleOption(lang_code="es", name="Spanish", is_auto=False),
            SubtitleOption(lang_code="ja-orig", name="Japanese (Original)", is_auto=True),
        ]
        r_off = resolve_subtitles(manual_only, primary="ar", secondary="en", allow_any=False)
        self.assertTrue(r_off.is_empty)

        r_on = resolve_subtitles(manual_only, primary="ar", secondary="en", allow_any=True)
        self.assertEqual(len(r_on.manual_langs), 1)
        self.assertEqual(r_on.auto_langs, [])

        auto_only = [SubtitleOption(lang_code="ja-orig", name="Japanese (Original)", is_auto=True)]
        r_auto = resolve_subtitles(auto_only, primary="ar", secondary="en", allow_any=True)
        self.assertEqual(r_auto.manual_langs, [])
        self.assertEqual(r_auto.auto_langs, ["ja-orig"])

    def test_build_command_with_resolved_subs_and_format_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = AppSettings(download_dir=tmp)
            item = DownloadItem(
                url="https://youtu.be/test",
                options=DownloadOptions(
                    preset=PresetType.BEST_VIDEO,
                    subtitles=True,
                    resolved_manual_subs=["ar"],
                    resolved_auto_subs=["en-orig"],
                    embed_subtitles=False,
                    subtitle_format="vtt",
                ),
            )
            cmd = build_ytdlp_command(item, settings)
            self.assertIn("--write-subs", cmd)
            self.assertIn("--write-auto-subs", cmd)
            self.assertIn(r"^ar$,^en\-orig$", cmd)
            self.assertEqual(cmd[cmd.index("--convert-subs") + 1], "vtt")
            self.assertNotIn("--embed-subs", cmd)

            # Empty resolved subs skips subtitle flags completely
            empty_item = DownloadItem(
                url="https://youtu.be/nosubs",
                options=DownloadOptions(
                    preset=PresetType.BEST_VIDEO,
                    subtitles=True,
                    resolved_manual_subs=[],
                    resolved_auto_subs=[],
                ),
            )
            empty_cmd = build_ytdlp_command(empty_item, settings)
            self.assertNotIn("--write-subs", empty_cmd)
            self.assertNotIn("--write-auto-subs", empty_cmd)


if __name__ == "__main__":
    unittest.main()
