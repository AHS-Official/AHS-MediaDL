"""Tests for Qt-free yt-dlp progress line parsing and phase tracking."""

import unittest

from core.downloads.progress import parse_download_progress_line
from core.downloads.state import DownloadState


class TestParseDownloadProgressLine(unittest.TestCase):
    def test_ignores_invalid_or_incomplete_lines(self):
        self.assertIsNone(parse_download_progress_line("plain output"))
        self.assertIsNone(parse_download_progress_line("download-progress:10%|1MiB/s"))

    def test_parses_single_stream_progress_and_normalizes_na_fields(self):
        update = parse_download_progress_line(
            "download-progress:50%|NA|NA|NA|NA|downloading|video.mp4",
            format_code="best",
            expected_files_count=1,
            last_percent=0,
            last_update_time=0.0,
            now=1.0,
        )

        self.assertIsNotNone(update)
        self.assertEqual(update.kind, "downloading")
        self.assertEqual(update.percent, 50)
        self.assertEqual(update.state, DownloadState.DOWNLOADING)
        self.assertEqual(update.speed_str, "N/A")
        self.assertEqual(update.eta_str, "N/A")
        self.assertEqual(update.downloaded_text, "0B / Unknown")
        self.assertEqual(update.last_raw_percent, 50.0)
        self.assertEqual(update.last_update_time, 1.0)

    def test_parses_subtitle_progress_capped_at_one_percent(self):
        update = parse_download_progress_line(
            "download-progress:100%|10KiB/s|00:00|1KiB|1KiB|downloading|video.ar.vtt",
            last_percent=0,
        )

        self.assertIsNotNone(update)
        self.assertEqual(update.kind, "subtitle")
        self.assertEqual(update.percent, 1)
        self.assertEqual(update.state, DownloadState.DOWNLOADING)
        self.assertEqual(update.status_key, "status_downloading_subs")
        self.assertEqual(update.last_percent, 1)

        repeat = parse_download_progress_line(
            "download-progress:100%|10KiB/s|00:00|1KiB|1KiB|downloading|video.en.srt",
            last_percent=1,
        )
        self.assertIsNotNone(repeat)
        self.assertIsNone(repeat.percent)
        self.assertEqual(repeat.status_key, "status_downloading_subs")

    def test_two_part_finished_transitions_to_phase_two_then_processing(self):
        first = parse_download_progress_line(
            "download-progress:100%|1MiB/s|00:00|10MiB|10MiB|finished|video.f137.mp4",
            format_code="137+140",
            expected_files_count=2,
            finished_files_count=0,
            download_phase=1,
            last_percent=70,
        )

        self.assertIsNotNone(first)
        self.assertEqual(first.kind, "finished_part")
        self.assertTrue(first.reset_speed)
        self.assertEqual(first.download_phase, 2)
        self.assertEqual(first.finished_files_count, 1)
        self.assertEqual(first.percent, 85)
        self.assertIsNone(first.state)

        second = parse_download_progress_line(
            "download-progress:100%|1MiB/s|00:00|2MiB|2MiB|finished|audio.f140.m4a",
            format_code="137+140",
            expected_files_count=2,
            finished_files_count=first.finished_files_count,
            download_phase=first.download_phase,
            last_percent=first.last_percent,
        )

        self.assertIsNotNone(second)
        self.assertEqual(second.kind, "finished")
        self.assertTrue(second.reset_speed)
        self.assertEqual(second.percent, 99)
        self.assertEqual(second.state, DownloadState.PROCESSING)
        self.assertEqual(second.status_key, "status_processing")

    def test_two_part_detects_phase_two_on_percent_drop(self):
        update = parse_download_progress_line(
            "download-progress:10%|500KiB/s|00:05|1MiB|10MiB|downloading|audio.m4a",
            format_code="137+140",
            expected_files_count=2,
            download_phase=1,
            last_percent=80,
            last_raw_percent=95.0,
            last_update_time=0.0,
            now=1.0,
        )

        self.assertIsNotNone(update)
        self.assertEqual(update.kind, "downloading")
        self.assertEqual(update.download_phase, 2)
        self.assertEqual(update.percent, 87)

    def test_throttles_when_percent_unchanged_and_interval_is_short(self):
        update = parse_download_progress_line(
            "download-progress:50.1%|1MiB/s|00:10|5MiB|10MiB|downloading|video.mp4",
            format_code="best",
            last_percent=50,
            last_raw_percent=50.0,
            last_update_time=10.0,
            now=10.2,
        )

        self.assertIsNotNone(update)
        self.assertEqual(update.kind, "throttled")
        self.assertIsNone(update.percent)
        self.assertEqual(update.last_update_time, 10.0)

    def test_ignores_subtitle_substrings_in_media_filenames(self):
        for filename in (
            "Intro.Assembly basics.f137.mp4",
            "Python.assert tips.webm",
            "Lecture 3.mp4.part",
            "notes.srt.mp4",
        ):
            with self.subTest(filename=filename):
                update = parse_download_progress_line(
                    f"download-progress:50%|1MiB/s|00:10|5MiB|10MiB|downloading|{filename}",
                    format_code="best",
                    last_percent=0,
                    last_update_time=0.0,
                    now=1.0,
                )
                self.assertIsNotNone(update)
                self.assertEqual(update.kind, "downloading")
                self.assertEqual(update.percent, 50)
                self.assertEqual(update.state, DownloadState.DOWNLOADING)

        for filename in ("video.ar.vtt.part", "video.en.ass", "track.lrc"):
            with self.subTest(filename=filename):
                update = parse_download_progress_line(
                    f"download-progress:100%|10KiB/s|00:00|1KiB|1KiB|downloading|{filename}",
                    last_percent=0,
                )
                self.assertIsNotNone(update)
                self.assertEqual(update.kind, "subtitle")
                self.assertEqual(update.percent, 1)
                self.assertEqual(update.status_key, "status_downloading_subs")


if __name__ == "__main__":
    unittest.main()
