import unittest

from utils.formatting import (
    clean_and_shorten_title,
    format_duration,
    clean_ansi,
    format_bytes,
    get_video_resolution_label,
    parse_eta_seconds,
    parse_speed_to_bps,
)
from utils.paths import get_app_root_dir, resource_path
from utils.subtitles import resolve_best_subtitle


class TestHelpers(unittest.TestCase):
    def test_clean_and_shorten_title_removes_illegal_chars(self):
        raw = 'My/Video: Title *With* "Illegal" <Chars>| ?'
        cleaned = clean_and_shorten_title(raw)
        self.assertNotIn("/", cleaned)
        self.assertNotIn(":", cleaned)
        self.assertNotIn("*", cleaned)
        self.assertNotIn('"', cleaned)
        self.assertNotIn("<", cleaned)
        self.assertNotIn(">", cleaned)
        self.assertNotIn("|", cleaned)
        self.assertNotIn("?", cleaned)

    def test_clean_and_shorten_title_truncates_long_titles(self):
        long_title = "A" * 200
        shortened = clean_and_shorten_title(long_title, limit=50)
        self.assertEqual(len(shortened), 50)
        self.assertTrue(shortened.endswith("..."))

    def test_clean_and_shorten_title_truncates_multibyte_utf8_by_bytes(self):
        arabic_title = "شرح_" * 50
        shortened = clean_and_shorten_title(arabic_title, limit=150)
        self.assertLessEqual(len(shortened.encode("utf-8")), 150)
        self.assertTrue(shortened.endswith("..."))

        cjk_title = "動画タイトル" * 30
        cjk_shortened = clean_and_shorten_title(cjk_title, limit=150)
        self.assertLessEqual(len(cjk_shortened.encode("utf-8")), 150)
        self.assertTrue(cjk_shortened.endswith("..."))

        emoji_title = "🎬" * 50
        emoji_shortened = clean_and_shorten_title(emoji_title, limit=20)
        self.assertLessEqual(len(emoji_shortened.encode("utf-8")), 20)
        self.assertTrue(emoji_shortened.endswith("..."))

    def test_clean_and_shorten_title_rejects_empty_and_dot_segments(self):
        for raw in ("", "   ", ".", "..", "...", "/*?:", "  ../  "):
            with self.subTest(raw=raw):
                self.assertEqual(clean_and_shorten_title(raw), "download")

    def test_clean_and_shorten_title_small_limit(self):
        self.assertLessEqual(len(clean_and_shorten_title("مرحبا", limit=3).encode("utf-8")), 3)
        self.assertEqual(clean_and_shorten_title("مرحبا", limit=0), "")

    def test_get_app_root_dir(self):
        root = get_app_root_dir()
        self.assertTrue(isinstance(root, str))
        self.assertTrue(len(root) > 0)

    def test_resource_path(self):
        res = resource_path("assets/icon.ico")
        self.assertTrue(isinstance(res, str))
        self.assertTrue(res.endswith("icon.ico"))

    def test_clean_ansi(self):
        ansi_text = "\x1b[31;1mError Occurred\x1b[0m"
        self.assertEqual(clean_ansi(ansi_text), "Error Occurred")

    def test_format_duration_uses_compact_clock_format(self):
        self.assertEqual(format_duration(0), "00:00")
        self.assertEqual(format_duration(59), "00:59")
        self.assertEqual(format_duration(60), "01:00")
        self.assertEqual(format_duration(3600), "01:00:00")
        self.assertEqual(format_duration(3661), "01:01:01")

    def test_format_duration_supports_unknown_zero_policy(self):
        self.assertEqual(format_duration(0, zero_as_empty=True), "")
        self.assertEqual(format_duration(None, zero_as_empty=True), "")
        self.assertEqual(format_duration("invalid"), "")
        self.assertEqual(format_duration(-5), "00:00")

    def test_format_bytes(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(500), "500 B")
        self.assertEqual(format_bytes(1024), "1.0 KB")
        self.assertEqual(format_bytes(1024 * 1024 * 5.5), "5.5 MB")
        self.assertEqual(format_bytes(1024 * 1024 * 1024 * 2.3), "2.3 GB")

    def test_parse_speed_to_bps(self):
        self.assertEqual(parse_speed_to_bps(""), 0.0)
        self.assertEqual(parse_speed_to_bps("N/A"), 0.0)
        self.assertAlmostEqual(parse_speed_to_bps("500B/s"), 500.0)
        self.assertAlmostEqual(parse_speed_to_bps("1.5KiB/s"), 1.5 * 1024)
        self.assertAlmostEqual(parse_speed_to_bps("2.5MiB/s"), 2.5 * 1024 * 1024)
        self.assertAlmostEqual(parse_speed_to_bps("1GiB/s"), 1024 * 1024 * 1024)

    def test_parse_eta_seconds(self):
        self.assertEqual(parse_eta_seconds("05:34"), 334)
        self.assertEqual(parse_eta_seconds("65:02"), 3902)
        self.assertEqual(parse_eta_seconds("1:02:03"), 3723)
        self.assertEqual(parse_eta_seconds("00:00"), 0)

    def test_parse_eta_seconds_handles_unknown_and_invalid_values(self):
        for value in (None, "", "N/A", "NA", "unknown", "--:--", "invalid", "00:75"):
            with self.subTest(value=value):
                self.assertEqual(parse_eta_seconds(value), 0)

    def test_get_video_resolution_label(self):
        self.assertEqual(get_video_resolution_label(144), "Very Low")
        self.assertEqual(get_video_resolution_label(720), "High (HD)")
        self.assertEqual(get_video_resolution_label(1080), "Full HD")
        self.assertEqual(get_video_resolution_label(1440), "2K")
        self.assertEqual(get_video_resolution_label(2160), "4K")
        self.assertEqual(get_video_resolution_label(4320), "8K")

    def test_resolve_best_subtitle(self):
        subs = {
            "en": {"type": "Manual", "code": "en"},
            "ar": {"type": "Manual", "code": "ar"},
            "fr": {"type": "Auto", "code": "fr"},
        }
        lang, stype = resolve_best_subtitle(subs, primary_lang="ar", secondary_lang="en")
        self.assertEqual(lang, "ar")
        self.assertEqual(stype, "primary_manual")

        # Fallback to secondary if primary missing.
        del subs["ar"]
        lang, stype = resolve_best_subtitle(subs, primary_lang="ar", secondary_lang="en")
        self.assertEqual(lang, "en")
        self.assertEqual(stype, "secondary_manual")

        # Any manual track blocks automatic captions when fallback is disabled.
        subs_auto = {
            "ar-orig": {"type": "Auto", "code": "ar-orig"},
            "es": {"type": "Manual", "code": "es"},
        }
        lang, stype = resolve_best_subtitle(
            subs_auto, primary_lang="ar", secondary_lang="en"
        )
        self.assertEqual((lang, stype), (None, None))

        # Enabling any-language fallback selects the manual track, never the auto one.
        lang, stype = resolve_best_subtitle(
            subs_auto,
            primary_lang="ar",
            secondary_lang="en",
            fallback_enabled=True,
        )
        self.assertEqual((lang, stype), ("es", "fallback_manual"))


if __name__ == "__main__":
    unittest.main()
