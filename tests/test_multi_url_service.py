from __future__ import annotations

import threading
import time
import unittest
from urllib.parse import urlsplit

from ahs_mediadl.services.multi_url_service import (
    MultiURLScanService,
    normalize_url_key,
    parse_multi_urls,
    platform_for_url,
)


class FakeScanService:
    def __init__(self, *, fail_urls=(), synchronize_platforms=False):
        self.fail_urls = set(fail_urls)
        self.synchronize_platforms = synchronize_platforms
        self.lock = threading.Lock()
        self.active_by_host = {}
        self.max_active_by_host = {}
        self.max_total_active = 0
        self.total_active = 0
        self.calls = []
        self.first_youtube = threading.Event()
        self.first_vimeo = threading.Event()

    def scan(self, url, *, allow_playlist=False):
        host = urlsplit(url).hostname or ""
        with self.lock:
            self.calls.append(url)
            self.active_by_host[host] = self.active_by_host.get(host, 0) + 1
            self.max_active_by_host[host] = max(
                self.max_active_by_host.get(host, 0), self.active_by_host[host]
            )
            self.total_active += 1
            self.max_total_active = max(self.max_total_active, self.total_active)
        try:
            if self.synchronize_platforms:
                if host.endswith("youtube.com"):
                    self.first_youtube.set()
                    self.first_vimeo.wait(1.0)
                elif host.endswith("vimeo.com"):
                    self.first_vimeo.set()
                    self.first_youtube.wait(1.0)
            time.sleep(0.01)
            if url in self.fail_urls:
                raise RuntimeError("scan failed")
            extractor = "Youtube" if "youtube" in host else "Vimeo"
            return type("Scan", (), {"info": {
                "title": url,
                "extractor_key": extractor,
                "formats": [],
            }})()
        finally:
            with self.lock:
                self.active_by_host[host] -= 1
                self.total_active -= 1


class MultiURLParsingTests(unittest.TestCase):
    def test_blank_lines_are_ignored_and_duplicates_keep_first_occurrence(self):
        urls = parse_multi_urls(
            "\nhttps://www.youtube.com/watch?v=one\n"
            "https://www.youtube.com/watch/?v=one\n"
            "  https://vimeo.com/123  \n\n"
        )
        self.assertEqual(urls, (
            "https://www.youtube.com/watch?v=one",
            "https://vimeo.com/123",
        ))

    def test_normalization_removes_fragment_and_default_port(self):
        self.assertEqual(
            normalize_url_key("HTTPS://Example.com:443/video#chapter"),
            "https://example.com/video",
        )


    def test_case_sensitive_video_ids_are_not_collapsed(self):
        urls = parse_multi_urls([
            "https://www.youtube.com/watch?v=AbCd",
            "https://www.youtube.com/watch?v=abcd",
        ])
        self.assertEqual(len(urls), 2)

    def test_unknown_subdomains_share_the_registrable_domain_group(self):
        self.assertEqual(platform_for_url("https://cdn.example.net/v/1")[0], "example.net")
        self.assertEqual(platform_for_url("https://www.example.net/v/2")[0], "example.net")

    def test_short_and_regular_youtube_hosts_share_platform_group(self):
        self.assertEqual(platform_for_url("https://youtu.be/abc")[0], "youtube")
        self.assertEqual(platform_for_url("https://m.youtube.com/watch?v=abc")[0], "youtube")


class MultiURLScanTests(unittest.TestCase):
    def test_same_platform_urls_are_scanned_sequentially(self):
        urls = [
            "https://www.youtube.com/watch?v=one",
            "https://youtu.be/two",
            "https://m.youtube.com/watch?v=three",
        ]
        scanner = FakeScanService()
        results = MultiURLScanService(scanner).scan_many(urls)
        self.assertEqual(len(results), 3)
        self.assertEqual(scanner.max_active_by_host.get("www.youtube.com"), 1)
        self.assertEqual(scanner.max_active_by_host.get("youtu.be"), 1)
        self.assertEqual(scanner.max_active_by_host.get("m.youtube.com"), 1)
        self.assertEqual(scanner.calls, urls)
        self.assertEqual(scanner.max_total_active, 1)

    def test_different_platforms_are_scanned_concurrently(self):
        scanner = FakeScanService(synchronize_platforms=True)
        results = MultiURLScanService(scanner, max_parallel_platforms=3).scan_many([
            "https://www.youtube.com/watch?v=one",
            "https://vimeo.com/123",
        ])
        self.assertEqual(len(results), 2)
        self.assertGreaterEqual(scanner.max_total_active, 2)

    def test_one_url_failure_does_not_stop_later_same_platform_urls(self):
        urls = [
            "https://www.youtube.com/watch?v=bad",
            "https://youtu.be/good",
            "https://vimeo.com/ok",
        ]
        scanner = FakeScanService(fail_urls={urls[0]})
        delivered = []
        results = MultiURLScanService(scanner).scan_many(urls, on_result=delivered.append)
        by_url = {item.url: item for item in results}
        self.assertFalse(by_url[urls[0]].success)
        self.assertEqual(by_url[urls[1]].info["title"], urls[1])
        self.assertEqual(by_url[urls[2]].info["title"], urls[2])
        self.assertEqual(len(delivered), 3)

    def test_result_return_order_matches_original_input_even_if_workers_finish_out_of_order(self):
        scanner = FakeScanService()
        urls = ["https://www.youtube.com/watch?v=1", "https://vimeo.com/2"]
        results = MultiURLScanService(scanner).scan_many(urls)
        self.assertEqual([item.index for item in results], [0, 1])

    def test_cancel_event_prevents_remaining_platform_group_items(self):
        event = threading.Event()
        event.set()
        scanner = FakeScanService()
        results = MultiURLScanService(scanner).scan_many(
            ["https://www.youtube.com/watch?v=1"], cancel_event=event
        )
        self.assertEqual(results, ())
        self.assertEqual(scanner.calls, [])

    def test_deduplicated_urls_are_scanned_once(self):
        scanner = FakeScanService()
        results = MultiURLScanService(scanner).scan_many([
            "https://www.youtube.com/watch?v=one",
            "https://www.youtube.com/watch?v=one#t=12",
        ])
        self.assertEqual(len(results), 1)
        self.assertEqual(len(scanner.calls), 1)


if __name__ == "__main__":
    unittest.main()
