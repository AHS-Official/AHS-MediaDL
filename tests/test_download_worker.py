from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from ahs_mediadl.core.models import DownloadStatus, DownloadTask
from ahs_mediadl.core.queue_manager import QueueEventType, QueueManager
from ahs_mediadl.services.download_worker import YtDlpDownloadWorker
from ahs_mediadl.services.errors import MissingToolError
from ahs_mediadl.services.file_service import FileService
from ahs_mediadl.services.runtime import create_download_runtime
from ahs_mediadl.services.tools_manager import ToolInfo
from ahs_mediadl.services.ytdlp_service import DownloadResult, YtDlpService


class FakeCompletedYDL:
    def __init__(self, options, filepath):
        self.params = options
        self.filepath = filepath

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def extract_info(self, url, download=False):
        info = {"title": "Queue Test", "filepath": self.filepath}
        if download:
            for hook in self.params.get("progress_hooks", []):
                hook({"status": "downloading", "downloaded_bytes": 10,
                      "total_bytes": 20, "speed": 1024, "eta": 1,
                      "filename": self.filepath, "tmpfilename": self.filepath + ".part",
                      "info_dict": info})
                hook({"status": "finished", "filename": self.filepath, "info_dict": info})
            for hook in self.params.get("postprocessor_hooks", []):
                hook({"status": "started", "info_dict": info})
        return info

    def prepare_filename(self, info):
        return info["filepath"]


class FakeFFmpeg:
    def require_available(self):
        return self

    def build_yt_dlp_options(self):
        return {"ffmpeg_location": "/fake/ffmpeg"}

    @staticmethod
    def metadata_postprocessor():
        return {"key": "FFmpegMetadata"}

    @staticmethod
    def thumbnail_postprocessor():
        return {"key": "EmbedThumbnail", "already_have_thumbnail": True}

    @staticmethod
    def audio_postprocessor(codec="mp3", quality=None):
        return {"key": "FFmpegExtractAudio", "preferredcodec": codec}


class FakeTools:
    def find_tool(self, name, **_kwargs):
        if name == "ffmpeg":
            return ToolInfo("ffmpeg", "/fake/ffmpeg", "custom", "ffmpeg test", True,
                            "/fake/ffprobe")
        return ToolInfo(name, "/fake/yt-dlp", "custom", "yt-dlp test", True)


class DownloadWorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.file_service = FileService()
        self.created = []

        def factory(options):
            instance = FakeCompletedYDL(options, str(self.root / "download.mp4"))
            self.created.append(instance)
            return instance

        self.service = YtDlpService(ydl_factory=factory, ffmpeg_service=FakeFFmpeg(),
                                    file_service=self.file_service)

    def tearDown(self):
        self.temp.cleanup()

    def test_real_queue_manager_runs_yt_dlp_worker_to_completion(self):
        observed = []
        finished = threading.Event()

        def on_queue_event(event):
            observed.append(event)
            if event.task and event.task.status is DownloadStatus.COMPLETED:
                finished.set()

        def worker_factory(task, callback):
            return YtDlpDownloadWorker(task, callback, self.service, self.file_service)

        queue = QueueManager(worker_factory, max_concurrent=1, on_event=on_queue_event,
                             partial_cleanup=self.file_service.cleanup_partial_files)
        task = DownloadTask(id="queue-task", url="https://example.invalid/item",
                            title="Queue Test", download_dir=str(self.root))
        queue.add_task(task)
        self.assertTrue(finished.wait(3), "The real worker adapter did not finish in time")
        result = queue.get_task(task.id)
        self.assertEqual(result.status, DownloadStatus.COMPLETED)
        self.assertEqual(result.title, "Queue Test")
        self.assertEqual(result.filepath, str(self.root / "download.mp4"))
        self.assertTrue(any(event.type is QueueEventType.TASK_UPDATED for event in observed))

    def test_runtime_factory_wires_queue_to_yt_dlp_worker(self):
        observed = []
        finished = threading.Event()
        output_path = str(self.root / "runtime.mp4")

        def on_event(event):
            observed.append(event)
            if event.task and event.task.status is DownloadStatus.COMPLETED:
                finished.set()

        runtime = create_download_runtime(
            max_concurrent=1,
            ydl_factory=lambda options: FakeCompletedYDL(options, output_path),
            on_event=on_event,
            tools_manager=FakeTools(),
        )
        task = DownloadTask(id="runtime-task", url="https://example.invalid/item",
                            title="Runtime Test", download_dir=str(self.root))
        runtime.submit(task)
        self.assertTrue(finished.wait(3), "The composed download runtime did not finish")
        result = runtime.queue.get_task(task.id)
        self.assertEqual(result.status, DownloadStatus.COMPLETED)
        self.assertEqual(result.filepath, output_path)
        self.assertIn("output_template", result.extra_data)
        self.assertTrue(observed)

    def test_runtime_preflight_blocks_queue_when_ffmpeg_is_missing(self):
        class MissingFFmpegTools:
            def find_tool(self, name, **_kwargs):
                return ToolInfo(name, None, "missing", available=False)

        runtime = create_download_runtime(
            ydl_factory=lambda _options: None,
            tools_manager=MissingFFmpegTools(),
        )
        task = DownloadTask(id="blocked-task", url="https://example.invalid/item",
                            download_dir=str(self.root))
        with self.assertRaises(MissingToolError):
            runtime.submit(task)
        self.assertIsNone(runtime.queue.get_task(task.id))

    def test_runtime_recovery_preflight_blocks_restored_queue_when_ffmpeg_is_missing(self):
        class MissingFFmpegTools:
            def find_tool(self, name, **_kwargs):
                return ToolInfo(name, None, "missing", available=False)

        runtime = create_download_runtime(
            ydl_factory=lambda _options: None,
            tools_manager=MissingFFmpegTools(),
        )
        task = DownloadTask(
            id="restore-blocked",
            url="https://example.invalid/item",
            title="Restore blocked",
            download_dir=str(self.root),
            status=DownloadStatus.DOWNLOADING,
        )
        with self.assertRaises(MissingToolError):
            runtime.restore([task])
        self.assertIsNone(runtime.queue.get_task(task.id))

    def test_worker_emits_failure_with_user_and_technical_details(self):
        class BrokenService:
            def download(self, *_args, **_kwargs):
                raise RuntimeError("unexpected decoder condition")

        task = DownloadTask(id="failed-task", url="https://example.invalid", download_dir=str(self.root))
        events = []
        worker = YtDlpDownloadWorker(task, events.append, BrokenService(), self.file_service)
        worker.start()
        deadline = time.time() + 2
        while time.time() < deadline and not events:
            time.sleep(0.01)
        self.assertTrue(events)
        self.assertEqual(events[-1].type.value, "failed")
        self.assertIsNotNone(events[-1].error)
        self.assertIn("RuntimeError", events[-1].technical_details)

    def test_smart_playlist_video_failure_does_not_mislabel_video_error_as_subtitle_failure(self):
        class BrokenService:
            def download(self, *_args, **_kwargs):
                raise RuntimeError("network connection failed")

        task = DownloadTask(
            id="playlist-network-failed", url="https://example.invalid", download_dir=str(self.root),
            extra_data={"playlist_item": True, "smart_subtitles": {"enabled": True}},
        )
        events = []
        worker = YtDlpDownloadWorker(task, events.append, BrokenService(), self.file_service)
        worker.start()
        deadline = time.time() + 2
        while time.time() < deadline and not events:
            time.sleep(0.01)
        self.assertTrue(events)
        self.assertIsNone(events[-1].subtitle_status)

    def test_smart_playlist_subtitle_failure_is_reported_separately(self):
        class BrokenService:
            def download(self, *_args, **_kwargs):
                raise RuntimeError("subtitle postprocessing failed")

        task = DownloadTask(
            id="playlist-subtitle-failed", url="https://example.invalid", download_dir=str(self.root),
            extra_data={"playlist_item": True, "smart_subtitles": {"enabled": True}},
        )
        events = []
        worker = YtDlpDownloadWorker(task, events.append, BrokenService(), self.file_service)
        worker.start()
        deadline = time.time() + 2
        while time.time() < deadline and not events:
            time.sleep(0.01)
        self.assertTrue(events)
        self.assertEqual(events[-1].subtitle_status, "فشل تنزيل أو دمج الترجمة")

    def test_worker_pause_request_is_acknowledged_only_after_service_returns(self):
        entered = threading.Event()
        finish = threading.Event()

        class PausableService:
            def download(self, task, *, should_abort, on_progress, on_processing, on_paths):
                entered.set()
                while not should_abort():
                    finish.wait(0.01)
                from ahs_mediadl.services.errors import DownloadControlRequested
                raise DownloadControlRequested("pause")

        task = DownloadTask(id="paused-task", url="https://example.invalid", download_dir=str(self.root))
        events = []
        worker = YtDlpDownloadWorker(task, events.append, PausableService(), self.file_service)
        worker.start()
        self.assertTrue(entered.wait(1))
        worker.request_pause()
        deadline = time.time() + 2
        while time.time() < deadline and not events:
            time.sleep(0.01)
        self.assertEqual(events[-1].type.value, "paused")

    def test_worker_automatic_retry_for_temporary_error(self):
        attempts = {"count": 0}

        output_path = str(self.root / "retry.mp4")
        class RetryService:
            def download(self, task, **kwargs):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise TimeoutError("simulated timeout")
                return DownloadResult({"title": "Retry"}, output_path, "Retry")

        task = DownloadTask(id="retry-task", url="https://example.invalid", download_dir=str(self.root),
                            extra_data={"retry_attempts": 2, "retry_base_delay": 0})
        events = []
        worker = YtDlpDownloadWorker(task, events.append, RetryService(), self.file_service)
        worker.start()
        deadline = time.time() + 2
        while time.time() < deadline and not events:
            time.sleep(0.01)
        self.assertEqual(attempts["count"], 2)
        self.assertEqual(events[-1].type.value, "completed")


if __name__ == "__main__":
    unittest.main()
