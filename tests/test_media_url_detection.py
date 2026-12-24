"""Tests for clipboard media URL detection."""

from __future__ import annotations

import unittest

from utils.media_urls import (
    extract_media_url,
    get_youtube_video_playlist_ids,
    is_youtube_auto_playlist_url,
    normalize_media_url,
    normalize_media_url_key,
    parse_media_urls,
    resolve_media_entry_url,
    youtube_playlist_url,
    youtube_video_url,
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


class TestYouTubeUrlHandling(unittest.TestCase):
    def test_detects_watch_video_and_playlist_when_query_order_varies(self) -> None:
        url = "https://www.youtube.com/watch?list=PL123&feature=share&v=video456"
        self.assertEqual(
            get_youtube_video_playlist_ids(url),
            ("video456", "PL123"),
        )

    def test_detects_short_and_shorts_video_links_with_playlist_parameters(self) -> None:
        cases = (
            ("https://youtu.be/video123?si=abc&list=PL123", ("video123", "PL123")),
            (
                "https://www.youtube.com/shorts/video456?list=RD123",
                ("video456", "RD123"),
            ),
            (
                "https://music.youtube.com/watch?list=LM123&v=video789",
                ("video789", "LM123"),
            ),
        )
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(get_youtube_video_playlist_ids(url), expected)

    def test_detects_auto_playlists_from_decoded_list_parameter_only(self) -> None:
        cases = (
            ("https://www.youtube.com/watch?v=video&list=RD123", True),
            ("https://www.youtube.com/watch?v=video&%6cist=%52%44123", True),
            ("https://www.youtube.com/watch?v=video&list=rd123", True),
            ("https://www.youtube.com/watch?v=video&list=PL123", False),
            ("https://www.youtube.com/watch?v=video&feature=LIST=RD123", False),
            ("https://www.youtube.com/watch?v=video#list=RD123", False),
            ("https://example.test/watch?v=video&list=RD123", False),
        )
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(is_youtube_auto_playlist_url(url), expected)

    def test_video_choice_removes_only_playlist_parameters(self) -> None:
        url = (
            "https://www.youtube.com/watch?list=PL123&feature=share"
            "&v=video456&t=90&list=RD123#t=90"
        )
        self.assertEqual(
            youtube_video_url(url),
            "https://www.youtube.com/watch?feature=share&v=video456&t=90#t=90",
        )

    def test_playlist_choice_builds_canonical_url_for_regular_and_auto_playlists(self) -> None:
        cases = (
            (
                "https://www.youtube.com/watch?v=video456&list=PL123&index=4",
                "https://www.youtube.com/playlist?list=PL123",
            ),
            (
                "https://youtu.be/video456?list=RD123",
                "https://www.youtube.com/playlist?list=RD123",
            ),
        )
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(youtube_playlist_url(url), expected)

    def test_non_youtube_domains_and_playlist_only_links_do_not_look_like_video_pairs(self) -> None:
        self.assertEqual(
            get_youtube_video_playlist_ids(
                "https://youtube.com.evil.test/watch?v=video&list=PL123"
            ),
            (None, None),
        )
        self.assertEqual(
            get_youtube_video_playlist_ids(
                "https://www.youtube.com/playlist?list=PL123"
            ),
            (None, "PL123"),
        )
        self.assertEqual(
            get_youtube_video_playlist_ids(
                "javascript://youtube.com/watch?v=video&list=PL123"
            ),
            (None, None),
        )
        self.assertEqual(
            get_youtube_video_playlist_ids(
                "https://www.youtube.com/watch?list=&list=PL123&v=video"
            ),
            ("video", "PL123"),
        )

    def test_video_url_without_playlist_keeps_its_original_query(self) -> None:
        url = "https://youtu.be/video123?si=share&t=90"
        self.assertEqual(youtube_video_url(url), url)
        self.assertEqual(youtube_playlist_url(url), url)


class TestResolveMediaEntryUrl(unittest.TestCase):
    def test_prefers_webpage_url_over_extractor_internal_url(self) -> None:
        entry = {
            "id": "video123",
            "url": "video123",
            "ie_key": "Youtube",
            "webpage_url": "https://www.youtube.com/watch?v=video123",
        }
        self.assertEqual(
            resolve_media_entry_url(entry),
            "https://www.youtube.com/watch?v=video123",
        )

    def test_uses_original_or_absolute_url_for_non_youtube_extractors(self) -> None:
        cases = (
            {
                "id": "vimeo123",
                "url": "vimeo123",
                "original_url": "https://vimeo.com/123",
                "ie_key": "Vimeo",
            },
            {
                "id": "media123",
                "url": "https://media.example.test/watch/media123",
                "ie_key": "Generic",
            },
        )
        for entry in cases:
            with self.subTest(entry=entry):
                expected = entry.get("original_url") or entry["url"]
                self.assertEqual(resolve_media_entry_url(entry), expected)

    def test_builds_youtube_watch_url_only_for_youtube_extractor_ids(self) -> None:
        self.assertEqual(
            resolve_media_entry_url({"id": "video123", "ie_key": "YoutubeTab"}),
            "https://www.youtube.com/watch?v=video123",
        )
        self.assertIsNone(
            resolve_media_entry_url({"id": "opaque123", "ie_key": "UnknownExtractor"})
        )

    def test_rejects_malformed_or_credentialed_extracted_urls(self) -> None:
        self.assertIsNone(
            resolve_media_entry_url(
                {"id": "video123", "ie_key": "Vimeo", "webpage_url": "https://user:pass@example.test/video"}
            )
        )


if __name__ == "__main__":
    unittest.main()
