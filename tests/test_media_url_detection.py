"""Tests for clipboard media URL detection."""

from __future__ import annotations

import unittest

from utils.media_urls import (
    extract_media_url,
    normalize_media_url,
    normalize_media_url_key,
    parse_media_urls,
)


class TestNormalizeMediaUrl(unittest.TestCase):
    def test_normalizes_bare_hosts_protocol_relative_and_dl_prefixes(self) -> None:
        cases = {
            "www.example.test/video": "https://www.example.test/video",
            "//www.example.test/video": "https://www.example.test/video",
            "dl:www.example.test/video": "https://www.example.test/video",
            "<https://www.example.test/video>": "https://www.example.test/video",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(normalize_media_url(value), expected)

    def test_rejects_unsupported_schemes_malformed_hosts_and_credentials(self) -> None:
        for value in (
            "ftp://example.test/video",
            "javascript:alert(1)",
            "mailto:user@example.test",
            "https:/example.test/video",
            "https:///video",
            "https://user:secret@example.test/video",
            "https://example.test:99999/video",
            "https://example.test/video with spaces",
        ):
            with self.subTest(value=value):
                self.assertIsNone(normalize_media_url(value))

    def test_url_comparison_ignores_host_case_default_port_trailing_slash_and_fragment(self) -> None:
        first = normalize_media_url_key(
            "HTTPS://Example.test:443/video/?id=1#section"
        )
        second = normalize_media_url_key("https://example.test/video?id=1")
        self.assertEqual(first, second)
        self.assertNotEqual(
            normalize_media_url_key("https://example.test/video?id=1"),
            normalize_media_url_key("https://example.test/video?id=2"),
        )

    def test_parse_media_urls_normalizes_and_deduplicates_in_first_seen_order(self) -> None:
        self.assertEqual(
            parse_media_urls(
                "www.example.test/video/\n"
                "https://WWW.example.test:443/video#top\n"
                "ftp://example.test/video\n"
                "https://vimeo.com/123"
            ),
            ("https://www.example.test/video/", "https://vimeo.com/123"),
        )


class TestExtractMediaUrl(unittest.TestCase):
    def test_known_media_hosts_and_subdomains_are_accepted(self) -> None:
        for url in (
            "https://www.youtube.com/watch?v=abc",
            "https://music.youtube.com/watch?v=abc",
            "https://v.redd.it/clip123",
            "https://clips.twitch.tv/example",
            "https://www.bandcamp.com/track/example",
            "https://threads.net/@user/post/123",
        ):
            with self.subTest(url=url):
                self.assertEqual(extract_media_url(url), url)

    def test_direct_media_files_are_accepted(self) -> None:
        for url in (
            "https://cdn.example.test/media/video.mp4",
            "https://cdn.example.test/audio/song.flac?download=1",
            "https://stream.example.test/live/index.m3u8",
            "https://cdn.example.test/live/manifest.mpd",
        ):
            with self.subTest(url=url):
                self.assertEqual(extract_media_url(url), url)

    def test_generic_media_pages_with_paths_or_queries_are_accepted(self) -> None:
        url = "https://media.example.test/watch/asset-123"
        self.assertEqual(extract_media_url(url), url)
        query_url = "https://example.test/?video=123"
        self.assertEqual(extract_media_url(query_url), query_url)

    def test_invalid_multiline_local_and_plain_homepage_values_are_rejected(self) -> None:
        for value in (
            "",
            "https://youtube.com/watch?v=abc\nhttps://vimeo.com/123",
            "https://localhost/video.mp4",
            "http://127.0.0.1:8080/file.mp4",
            "https://example.test/",
            "not a url",
            "ftp://example.test/video.mp4",
        ):
            with self.subTest(value=value):
                self.assertIsNone(extract_media_url(value))


if __name__ == "__main__":
    unittest.main()
