"""Tests for independent multi-URL inspection and platform grouping."""

from unittest.mock import Mock, patch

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


def test_parse_multi_urls_rejects_invalid_urls_and_deduplicates_normalized_forms():
    urls = parse_multi_urls(
        [
            "www.example.com/video",
            "https://WWW.example.com:443/video/#top",
            "ftp://example.com/video",
            "https://vimeo.com/123",
        ]
    )

    assert urls == ("https://www.example.com/video", "https://vimeo.com/123")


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


def test_scan_many_retries_transient_failure_for_only_the_affected_url():
    urls = [
        "https://youtube.com/watch?v=first",
        "https://youtube.com/watch?v=flaky",
    ]
    attempts = {}

    def fake_scan(args, cancel_check=None, *, settings):
        url = args[-1]
        attempts[url] = attempts.get(url, 0) + 1
        if url.endswith("flaky") and attempts[url] == 1:
            raise RuntimeError("HTTP Error 503: Service Unavailable")
        return {
            "id": url.rsplit("=", 1)[-1],
            "title": url,
            "formats": [{"format_id": "18"}],
        }

    with (
        patch("services.multi_url_service.run_ytdlp_json", side_effect=fake_scan),
        patch("services.yt_dlp_service.time.sleep"),
    ):
        results = MultiURLScanService(SettingsStub()).scan_many(urls)

    assert [item.success for item in results] == [True, True]
    assert attempts[urls[0]] == 1
    assert attempts[urls[1]] == 2
    assert [item.index for item in results] == [0, 1]


def test_scan_many_does_not_retry_permanent_http_errors():
    url = "https://youtube.com/watch?v=forbidden"
    scan = Mock(side_effect=RuntimeError("HTTP Error 403: Forbidden"))

    with (
        patch("services.multi_url_service.run_ytdlp_json", scan),
        patch("services.yt_dlp_service.time.sleep") as sleep,
    ):
        results = MultiURLScanService(SettingsStub()).scan_many([url])

    assert len(results) == 1
    assert results[0].success is False
    assert "403" in results[0].error
    scan.assert_called_once()
    sleep.assert_not_called()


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
