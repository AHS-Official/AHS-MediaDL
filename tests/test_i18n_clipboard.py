"""Tests for bilingual i18n and smart clipboard watcher."""

from __future__ import annotations

import unittest

from ahs_mediadl.clipboard import ClipboardWatcher, extract_media_url
from ahs_mediadl.i18n import TRANSLATIONS, Translator


class TestI18nAndClipboard(unittest.TestCase):
    def test_translation_keys_parity(self) -> None:
        ar_keys = set(TRANSLATIONS["ar"].keys())
        en_keys = set(TRANSLATIONS["en"].keys())
        self.assertEqual(ar_keys, en_keys)

        t = Translator("ar")
        self.assertTrue(t.is_rtl)
        self.assertEqual(t("app_name"), "AHS-MediaDL")

        t.set_language("en")
        self.assertFalse(t.is_rtl)
        self.assertIn("2 items", t("playlist_subtitle", count=2))

    def test_clipboard_extraction_and_dedup(self) -> None:
        self.assertIsNone(extract_media_url(None))
        self.assertIsNone(extract_media_url("hello world"))
        self.assertIsNone(extract_media_url("https://localhost/video.mp4"))
        self.assertIsNone(extract_media_url("https://example.com"))
        self.assertEqual(
            extract_media_url("  https://www.youtube.com/watch?v=abc123  "),
            "https://www.youtube.com/watch?v=abc123",
        )

        detected: list[str] = []
        watcher = ClipboardWatcher(on_detected=detected.append)
        url = "https://youtu.be/abc123"

        self.assertEqual(watcher.feed_text(url), url)
        self.assertIsNone(watcher.feed_text(url))  # dedup last seen
        self.assertEqual(len(detected), 1)

        url2 = "https://vimeo.com/123456"
        watcher.mark_ignored(url2)
        self.assertIsNone(watcher.feed_text(url2))


if __name__ == "__main__":
    unittest.main()
