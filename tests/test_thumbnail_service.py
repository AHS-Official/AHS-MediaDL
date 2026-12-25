"""Tests for Qt-free thumbnail URL normalization and download helpers."""

import unittest
from unittest.mock import MagicMock

from services.thumbnail_service import (
    fetch_thumbnail_bytes,
    normalize_thumbnail_url,
)


class TestNormalizeThumbnailUrl(unittest.TestCase):
    def test_handles_empty_protocol_relative_and_http_urls(self):
        self.assertIsNone(normalize_thumbnail_url(None))
        self.assertIsNone(normalize_thumbnail_url("   "))
        self.assertEqual(
            normalize_thumbnail_url("//cdn.example.test/thumb.jpg"),
            "https://cdn.example.test/thumb.jpg",
        )
        self.assertEqual(
            normalize_thumbnail_url("https://cdn.example.test/thumb.jpg"),
            "https://cdn.example.test/thumb.jpg",
        )

    def test_uses_fallback_video_id_only_when_provided(self):
        self.assertIsNone(normalize_thumbnail_url("not-a-url"))
        self.assertEqual(
            normalize_thumbnail_url("not-a-url", fallback_video_id="abc123"),
            "https://img.youtube.com/vi/abc123/hqdefault.jpg",
        )


class TestFetchThumbnailBytes(unittest.TestCase):
    def test_reads_full_response_with_default_timeout(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"thumb"
        opener = MagicMock(return_value=response)

        data = fetch_thumbnail_bytes(
            "https://cdn.example.test/thumb.jpg",
            timeout=10,
            opener=opener,
        )

        self.assertEqual(data, b"thumb")
        self.assertEqual(opener.call_args.kwargs["timeout"], 10)

    def test_reads_chunks_and_stops_when_cancelled(self):
        cancelled = {"flag": False}
        response = MagicMock()
        response.__enter__.return_value = response

        def read_chunk(_size):
            cancelled["flag"] = True
            return b"part-1"

        response.read.side_effect = read_chunk
        opener = MagicMock(return_value=response)

        with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
            fetch_thumbnail_bytes(
                "https://cdn.example.test/thumb.jpg",
                timeout=5,
                chunk_size=1024,
                cancel_check=lambda: cancelled["flag"],
                opener=opener,
            )


if __name__ == "__main__":
    unittest.main()
