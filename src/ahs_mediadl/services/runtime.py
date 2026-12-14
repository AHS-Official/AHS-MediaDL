"""Composition root for the real queue + yt-dlp worker runtime."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..core.models import DownloadStatus, DownloadTask
from ..core.queue_manager import QueueEvent, QueueManager
from .download_worker import YtDlpDownloadWorker
from .ffmpeg_service import FFmpegService
from .file_service import FileService
from .tools_manager import ToolsManager
from .ytdlp_service import YtDlpService, YDLFactory


@dataclass(slots=True)
class DownloadRuntime:
    queue: QueueManager
    ytdlp_service: YtDlpService
    file_service: FileService
    tools_manager: ToolsManager
    ffmpeg_service: FFmpegService
    ytdlp_preflight: Callable[[], object] | None = None

    def has_pending_tasks(self) -> bool:
        pending = {
            DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING,
            DownloadStatus.PROCESSING, DownloadStatus.PAUSED,
        }
        return any(task.status in pending for task in self.queue.all_tasks())

    def configure_tool_preferences(self, *, yt_dlp: str, ffmpeg: str) -> None:
        if self.has_pending_tasks():
            raise RuntimeError("Tool selection cannot change while downloads are queued or active.")
        self.tools_manager.set_preferences(yt_dlp=yt_dlp, ffmpeg=ffmpeg)
        self.ffmpeg_service.preference = ffmpeg

    def submit(self, task: DownloadTask) -> DownloadTask:
        """Preflight FFmpeg before a user task enters the queue.

        The product requirement is to stop downloads when FFmpeg/FFprobe is
        unavailable, not to enqueue several jobs that will all fail later.
        UI code should submit through this method rather than queue.add_task.
        """
        self.ffmpeg_service.require_available()
        if self.ytdlp_preflight is not None:
            self.ytdlp_preflight()
        self.file_service.build_output_template(task)
        try:
            return self.queue.add_task(task)
        except Exception:
            self.file_service.forget_task(task.id)
            raise

    def restore(self, tasks: list[DownloadTask] | tuple[DownloadTask, ...]) -> tuple[DownloadTask, ...]:
        """Prepare stable output paths, then restore a persisted queue batch."""
        materialized = list(tasks)
        self.ffmpeg_service.require_available()
        if self.ytdlp_preflight is not None:
            self.ytdlp_preflight()
        prepared: list[DownloadTask] = []
        try:
            for task in materialized:
                self.file_service.build_output_template(task)
                prepared.append(task)
            return self.queue.restore_tasks(prepared)
        except Exception:
            for task in prepared:
                self.file_service.forget_task(task.id)
            raise


def create_download_runtime(
    *,
    max_concurrent: int = 3,
    ydl_factory: YDLFactory | None = None,
    on_event: Callable[[QueueEvent], None] | None = None,
    tools_manager: ToolsManager | None = None,
    yt_dlp_preference: str = "auto",
    ffmpeg_preference: str = "auto",
) -> DownloadRuntime:
    """Build a queue whose workers execute the selected yt-dlp API asynchronously."""
    tools = tools_manager or ToolsManager(
        yt_dlp_preference=yt_dlp_preference, ffmpeg_preference=ffmpeg_preference
    )
    if tools_manager is not None and hasattr(tools, "set_preferences"):
        tools.set_preferences(yt_dlp=yt_dlp_preference, ffmpeg=ffmpeg_preference)
    files = FileService()
    ffmpeg = FFmpegService(tools, preference=ffmpeg_preference)
    managed_factory = ydl_factory is None
    service = YtDlpService(
        ydl_factory=ydl_factory or tools.create_ytdlp_factory(),
        ffmpeg_service=ffmpeg,
        file_service=files,
        download_cancelled_factory=(tools.create_download_cancelled_factory() if managed_factory else None),
    )

    def worker_factory(task, callback):
        return YtDlpDownloadWorker(task, callback, service, files)

    queue = QueueManager(
        worker_factory,
        max_concurrent=max_concurrent,
        partial_cleanup=files.cleanup_partial_files,
        on_event=on_event,
    )
    return DownloadRuntime(
        queue, service, files, tools, ffmpeg,
        ytdlp_preflight=tools.load_ytdlp_module if managed_factory else None,
    )
