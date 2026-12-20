"""Tests for independent multi-URL inspection and platform grouping."""

from unittest.mock import patch

from services.multi_url_service import (
    MultiURLScanService,
    normalize_url_key,
    parse_multi_urls,
    platform_for_url,
)


class SettingsStub:
    def get(self, key, default=None):
        return default


def test_parse_multi_urls_deduplicates_without_reordering():
    urls = parse_multi_urls(
        [
            "https://WWW.YouTube.com/watch?v=one/",
            "https://www.youtube.com/watch?v=one/",
            "",
            "https://vimeo.com/123",
        ]
    )

    assert urls == (
        "https://WWW.YouTube.com/watch?v=one/",
        "https://vimeo.com/123",
    )


def test_normalize_url_key_preserves_query_parameters():
    first = normalize_url_key("HTTPS://Example.com:443/video/?id=1#fragment")
    second = normalize_url_key("https://example.com/video?id=1")

    assert first == second
    assert normalize_url_key("https://example.com/video?id=1") != normalize_url_key(
        "https://example.com/video?id=2"
    )


def test_platform_detection_groups_known_aliases():
    assert platform_for_url("https://youtu.be/abc")[0] == "youtube"
    assert platform_for_url("https://www.youtube.com/watch?v=abc")[0] == "youtube"
    assert platform_for_url("https://x.com/user/status/1")[0] == "twitter"
    assert platform_for_url("https://www.instagram.com/reel/1")[0] == "instagram"


def test_scan_many_fetches_full_metadata_and_preserves_input_order():
    urls = [
        "https://youtube.com/watch?v=first",
        "https://vimeo.com/second",
        "https://youtu.be/third",
    ]

    def fake_scan(args, cancel_check=None, *, settings):
        url = args[-1]
        return {
            "id": url.rsplit("/", 1)[-1].split("=")[-1],
            "title": url,
            "formats": [{"format_id": "18", "vcodec": "avc1", "acodec": "mp4a"}],
            "extractor_key": "Youtube" if "youtube" in url or "youtu.be" in url else "Vimeo",
        }

    with patch("services.multi_url_service.run_ytdlp_json", side_effect=fake_scan) as scan:
        results = MultiURLScanService(SettingsStub()).scan_many(urls)

    assert [item.index for item in results] == [0, 1, 2]
    assert all(item.success for item in results)
    assert [item.platform_key for item in results] == ["youtube", "vimeo", "youtube"]
    assert all(call.args[0][0] == "--no-playlist" for call in scan.call_args_list)
    assert len(scan.call_args_list) == 3


def test_scan_many_keeps_per_url_errors_without_failing_the_batch():
    urls = ["https://youtube.com/watch?v=ok", "https://youtube.com/watch?v=bad"]

    def fake_scan(args, cancel_check=None, *, settings):
        if args[-1].endswith("bad"):
            raise RuntimeError("private video")
        return {"id": "ok", "formats": [{"format_id": "18"}]}

    with patch("services.multi_url_service.run_ytdlp_json", side_effect=fake_scan):
        results = MultiURLScanService(SettingsStub()).scan_many(urls)

    assert results[0].success is True
    assert results[1].success is False
    assert results[1].error == "private video"
