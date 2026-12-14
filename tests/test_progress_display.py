"""Tests for localized download progress display, postprocessor labels, and multi-stream progress."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ahs_mediadl.config import AppSettings
from ahs_mediadl.downloader import DownloadManager
from ahs_mediadl.history import HistoryStore
from ahs_mediadl.i18n import Translator, simplify_error_message, translate_postprocessor
from ahs_mediadl.models import DownloadItem, DownloadOptions, DownloadStatus
from ahs_mediadl.ui.download_row import format_download_meta


class TestProgressDisplay(unittest.TestCase):
    def test_translate_postprocessor_ar_and_en(self) -> None:
        t_ar = Translator("ar")
        self.assertEqual(translate_postprocessor("Merger", t_ar), "جاري دمج الصوت والفيديو...")
        self.assertEqual(translate_postprocessor("ExtractAudio", t_ar), "جاري استخراج الصوت...")
        self.assertEqual(translate_postprocessor("EmbedThumbnail", t_ar), "جاري إضافة صورة الغلاف...")
        self.assertEqual(translate_postprocessor("FFmpegMetadata", t_ar), "جاري إضافة البيانات الوصفية...")
        self.assertEqual(translate_postprocessor("FFmpegEmbedSubtitle", t_ar), "جاري معالجة الترجمة...")
        self.assertEqual(translate_postprocessor("FFmpegVideoConvertor", t_ar), "جاري تحويل صيغة الفيديو...")
        self.assertEqual(translate_postprocessor("FixupM3u8", t_ar), "جاري التجهيز النهائي للملف...")

        t_en = Translator("en")
        self.assertEqual(translate_postprocessor("Merger", t_en), "Merging audio and video...")
        self.assertEqual(translate_postprocessor("ExtractAudio", t_en), "Extracting audio...")

    def test_simplify_error_message(self) -> None:
        t_ar = Translator("ar")
        self.assertIn("الإنترنت", simplify_error_message("ERROR: unable to download webpage: timed out", t_ar))
        self.assertIn("غير متاح", simplify_error_message("ERROR: Video unavailable. Private video", t_ar))
        self.assertIn("تسجيل الدخول", simplify_error_message("ERROR: Sign in to confirm you're not a bot", t_ar))
        self.assertIn("منطقتك", simplify_error_message("ERROR: not available in your country", t_ar))
        self.assertIn("الصيغة", simplify_error_message("ERROR: Requested format is not available", t_ar))
        self.assertIn("دمج", simplify_error_message("ERROR: Postprocessing: ffmpeg exited with code 1", t_ar))
        self.assertEqual(simplify_error_message("Something unexpected", t_ar), t_ar("err_generic"))

    def test_format_download_meta_all_statuses(self) -> None:
        t_ar = Translator("ar")

        queued = DownloadItem(url="https://example.com/v", status=DownloadStatus.QUEUED)
        self.assertEqual(format_download_meta(queued, t_ar), ("في انتظار الدور للتحميل...", "", ""))

        fetching = DownloadItem(url="https://example.com/v", status=DownloadStatus.FETCHING)
        self.assertEqual(format_download_meta(fetching, t_ar), ("جاري قراءة بيانات الفيديو...", "", ""))

        starting = DownloadItem(url="https://example.com/v", status=DownloadStatus.DOWNLOADING)
        self.assertEqual(format_download_meta(starting, t_ar), ("جاري بدء التحميل...", "", ""))

        downloading = DownloadItem(
            url="https://example.com/v",
            status=DownloadStatus.DOWNLOADING,
            progress=0.5,
            downloaded_bytes=5 * 1024 * 1024,
            total_bytes=10 * 1024 * 1024,
            speed="2.0 MB/s",
            eta="00:05",
        )
        start, end, tip = format_download_meta(downloading, t_ar)
        self.assertIn("50.0%", start)
        self.assertIn("5.0 MB/10.0 MB", start)
        self.assertIn("السرعة:", end)
        self.assertIn("2.0 MB/s", end)
        self.assertIn("المتبقي:", end)
        self.assertIn("00:05", end)
        self.assertEqual(tip, "")

        unknown_total = DownloadItem(
            url="https://example.com/v",
            status=DownloadStatus.DOWNLOADING,
            downloaded_bytes=2 * 1024 * 1024,
            total_bytes=0,
            speed="1.0 MB/s",
        )
        start_unk, end_unk, _ = format_download_meta(unknown_total, t_ar)
        self.assertIn("تم تحميل", start_unk)
        self.assertIn("2.0 MB", start_unk)
        self.assertNotIn("0.0%", start_unk)
        self.assertIn("1.0 MB/s", end_unk)

        processing = DownloadItem(
            url="https://example.com/v",
            status=DownloadStatus.PROCESSING,
            progress=1.0,
            total_bytes=10 * 1024 * 1024,
            status_detail="Merger",
        )
        start_proc, end_proc, _ = format_download_meta(processing, t_ar)
        self.assertIn("100.0%", start_proc)
        self.assertIn("10.0 MB", start_proc)
        self.assertEqual(end_proc, "جاري دمج الصوت والفيديو...")

        paused = DownloadItem(
            url="https://example.com/v",
            status=DownloadStatus.PAUSED,
            progress=0.25,
            downloaded_bytes=2560,
            total_bytes=10240,
        )
        start_p, end_p, _ = format_download_meta(paused, t_ar)
        self.assertIn("25.0%", start_p)
        self.assertIn("2.5 KB/10.0 KB", start_p)
        self.assertEqual(end_p, "")

        completed = DownloadItem(
            url="https://example.com/v",
            status=DownloadStatus.COMPLETED,
            total_bytes=4096,
            output_path="/tmp/My Song.mp3",
        )
        start_c, end_c, _ = format_download_meta(completed, t_ar)
        self.assertIn("4.0 KB", start_c)
        self.assertIn("My Song.mp3", end_c)

        failed = DownloadItem(
            url="https://example.com/v",
            status=DownloadStatus.FAILED,
            error_message="ERROR: [youtube] abc: Video unavailable",
        )
        start_f, end_f, tip_f = format_download_meta(failed, t_ar)
        self.assertIn("غير متاح", start_f)
        self.assertEqual(end_f, "")
        self.assertEqual(tip_f, "ERROR: [youtube] abc: Video unavailable")

        cancelled = DownloadItem(url="https://example.com/v", status=DownloadStatus.CANCELLED)
        self.assertEqual(format_download_meta(cancelled, t_ar), ("", "", ""))

    def test_multistream_progress_resets_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = HistoryStore(Path(tmp) / "history.db")
            settings = AppSettings(download_dir=tmp)
            updates: list[tuple[int, int, float]] = []

            def on_updated(it: DownloadItem) -> None:
                if it.status == DownloadStatus.DOWNLOADING:
                    updates.append((it.downloaded_bytes, it.total_bytes, round(it.progress, 2)))

            manager = DownloadManager(lambda: settings, history, on_item_updated=on_updated)
            item = DownloadItem(url="https://example.com/v", options=DownloadOptions())
            with manager._lock:
                manager._items.append(item)
                manager._items_by_id[item.id] = item

            fake_stdout = io.StringIO(
                "\n".join(
                    [
                        "__PROGRESS__downloading|5000|10000|NA|1000|5",
                        "__PROGRESS__finished|10000|10000|NA|NA|NA",
                        "__PROGRESS__downloading|500|NA|NA|500|NA",
                        "__PROGRESS__downloading|1000|2000|NA|500|2",
                        "__PROGRESS__finished|2000|2000|NA|NA|NA",
                    ]
                )
                + "\n"
            )

            class FakeProc:
                pid = 99999
                stdout = fake_stdout

                def wait(self) -> int:
                    return 0

            with mock.patch("ahs_mediadl.downloader.subprocess.Popen", return_value=FakeProc()):
                manager._run_download(item.id)

            # Start of second stream must reset total_bytes instead of keeping 10000 from stream 1
            self.assertIn((500, 0, 0.0), updates)
            self.assertIn((1000, 2000, 0.5), updates)

    def test_queue_top_to_bottom_order_and_fetching_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = HistoryStore(Path(tmp) / "history.db")
            settings = AppSettings(download_dir=tmp, max_concurrent_downloads=1)
            started_ids: list[str] = []

            class SyncManager(DownloadManager):
                def _run_download(self, item_id: str) -> None:
                    started_ids.append(item_id)

            manager = SyncManager(lambda: settings, history)
            # Prevent spawning background threads during test by patching threading.Thread
            with mock.patch("ahs_mediadl.downloader.threading.Thread") as thread_cls:
                first = manager.enqueue("https://example.com/1", title="First", fetch_title=False)
                second = manager.enqueue("https://example.com/2", title="Second", fetch_title=False)
                third = manager.enqueue("https://example.com/3", title="Third", fetch_title=False)

                items = manager.list_items()
                self.assertEqual([i.id for i in items], [first.id, second.id, third.id])
                self.assertEqual(first.status, DownloadStatus.FETCHING)
                self.assertEqual(second.status, DownloadStatus.QUEUED)
                self.assertEqual(third.status, DownloadStatus.QUEUED)
                thread_cls.assert_called_once()
                self.assertEqual(thread_cls.call_args.kwargs["args"], (first.id,))

    def test_enqueue_batch_schedules_once_and_preserves_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = HistoryStore(Path(tmp) / "history.db")
            settings = AppSettings(download_dir=tmp, max_concurrent_downloads=2)
            queue_notifications = 0

            def on_q() -> None:
                nonlocal queue_notifications
                queue_notifications += 1

            manager = DownloadManager(lambda: settings, history, on_queue_changed=on_q)
            with mock.patch("ahs_mediadl.downloader.threading.Thread"):
                created = manager.enqueue_batch(
                    [
                        {"url": "https://example.com/1", "title": "One"},
                        {"url": "https://example.com/2", "title": "Two"},
                        {"url": "https://example.com/3", "title": "Three"},
                    ]
                )

            self.assertEqual([i.title for i in manager.list_items()], ["One", "Two", "Three"])
            self.assertEqual([i.status for i in created], [DownloadStatus.FETCHING, DownloadStatus.FETCHING, DownloadStatus.QUEUED])
            self.assertEqual(queue_notifications, 2)  # 1 on batch add + 1 on _schedule

    def test_predownload_thumbnail_postprocess_does_not_stick_in_processing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = HistoryStore(Path(tmp) / "history.db")
            settings = AppSettings(download_dir=tmp)
            statuses: list[tuple[DownloadStatus, float]] = []

            def on_updated(it: DownloadItem) -> None:
                statuses.append((it.status, round(it.progress, 2)))

            manager = DownloadManager(lambda: settings, history, on_item_updated=on_updated)
            item = DownloadItem(
                url="https://example.com/v",
                options=DownloadOptions(),
                status=DownloadStatus.FETCHING,
            )
            with manager._lock:
                manager._items.append(item)
                manager._items_by_id[item.id] = item

            fake_stdout = io.StringIO(
                "\n".join(
                    [
                        "__POSTPROCESS__started|FFmpegThumbnailsConvertor",
                        "__POSTPROCESS__finished|FFmpegThumbnailsConvertor",
                        "__PROGRESS__downloading|1000|10000|NA|1000|9",
                        "__PROGRESS__finished|10000|10000|NA|NA|NA",
                        "__POSTPROCESS__started|EmbedThumbnail",
                    ]
                )
                + "\n"
            )

            class FakeProc:
                pid = 77777
                stdout = fake_stdout

                def wait(self) -> int:
                    return 0

            with mock.patch("ahs_mediadl.downloader.subprocess.Popen", return_value=FakeProc()):
                manager._run_download(item.id)

            # Pre-download FFmpegThumbnailsConvertor must stay FETCHING, then switch to DOWNLOADING (0.1), then PROCESSING (1.0)
            self.assertIn((DownloadStatus.FETCHING, 0.0), statuses)
            self.assertIn((DownloadStatus.DOWNLOADING, 0.1), statuses)
            self.assertIn((DownloadStatus.PROCESSING, 1.0), statuses)
            self.assertEqual(item.status, DownloadStatus.COMPLETED)


if __name__ == "__main__":
    unittest.main()
