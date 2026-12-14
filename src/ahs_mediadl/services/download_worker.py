"""Asynchronous yt-dlp worker adapter implementing the Phase 3 queue contract."""

from __future__ import annotations
from ..ui.i18n import _

import logging
import threading
import time
from typing import Callable

from ..core.models import DownloadTask
from ..core.queue_manager import WorkerEvent, WorkerEventCallback, WorkerEventType
from .errors import DownloadControlRequested, classify_download_error
from .file_service import FileService
from .ytdlp_service import YtDlpService


LOGGER = logging.getLogger(__name__)


class YtDlpDownloadWorker:
    """Run one task asynchronously and translate service callbacks to queue events."""

    def __init__(self, task: DownloadTask, callback: WorkerEventCallback,
                 service: YtDlpService, file_service: FileService,
                 *, sleep_fn: Callable[[float], None] = time.sleep) -> None:
        self.task = DownloadTask.from_dict(task.to_dict())
        self.callback = callback
        self.service = service
        self.file_service = file_service
        self._sleep_fn = sleep_fn
        self._pause_requested = threading.Event()
        self._cancel_requested = threading.Event()
        self._started = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._started:
                raise RuntimeError("Worker has already been started")
            self._started = True
            self._thread = threading.Thread(
                target=self._run,
                name=f"ahs-download-{self.task.id[:8]}",
                daemon=True,
            )
            self._thread.start()

    def request_pause(self) -> None:
        if self._cancel_requested.is_set():
            return
        self._pause_requested.set()

    def request_cancel(self) -> None:
        self._cancel_requested.set()

    def _should_abort(self) -> bool:
        return self._cancel_requested.is_set() or self._pause_requested.is_set()

    def _emit(self, event_type: WorkerEventType, **kwargs) -> None:
        try:
            self.callback(WorkerEvent(task_id=self.task.id, type=event_type, **kwargs))
        except Exception:
            LOGGER.exception("Queue event callback failed for task %s", self.task.id)

    def _emit_control_result(self) -> None:
        if self._cancel_requested.is_set():
            self._emit(WorkerEventType.CANCELLED, finished_at=time.time())
        elif self._pause_requested.is_set():
            self._emit(WorkerEventType.PAUSED)

    def _smart_subtitles_enabled(self) -> bool:
        settings = self.task.extra_data.get("smart_subtitles")
        return bool(
            self.task.extra_data.get("playlist_item")
            and isinstance(settings, dict)
            and settings.get("enabled")
        )

    def _subtitle_failure_status(self, error: BaseException) -> str | None:
        if not self._smart_subtitles_enabled():
            return None
        message = str(error).casefold()
        if any(token in message for token in ("subtitle", "subtitles", "caption", "captions", _('ترجمة'))):
            return _('فشل تنزيل أو دمج الترجمة')
        return None

    def _retry_attempts(self) -> int:
        raw = self.task.extra_data.get("retry_attempts", 3)
        allowed = {1, 2, 3, 5, 10}
        try:
            parsed = int(raw)
        except (TypeError, ValueError):
            return 3
        return parsed if parsed in allowed else 3

    def _wait_for_retry(self, seconds: float) -> bool:
        """Wait interruptibly; return False if a pause/cancel was requested."""
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline:
            if self._should_abort():
                return False
            remaining = deadline - time.monotonic()
            self._sleep_fn(min(0.1, max(0.0, remaining)))
        return not self._should_abort()

    def _run(self) -> None:
        attempts = self._retry_attempts()
        last_error: BaseException | None = None

        for attempt in range(1, attempts + 1):
            if self._should_abort():
                self._emit_control_result()
                return
            try:
                result = self.service.download(
                    self.task,
                    should_abort=self._should_abort,
                    on_progress=self._on_progress,
                    on_processing=self._on_processing,
                    on_paths=self._on_paths,
                )
            except Exception as exc:
                if self._should_abort() or isinstance(exc, DownloadControlRequested):
                    self._emit_control_result()
                    return
                last_error = exc
                details = classify_download_error(exc)
                if not details.retryable or attempt >= attempts:
                    self._emit(
                        WorkerEventType.FAILED,
                        error=details.user_message,
                        technical_details=f"{exc.__class__.__name__}: {details.technical_message}",
                        subtitle_status=self._subtitle_failure_status(exc),
                        finished_at=time.time(),
                    )
                    return
                delay = float(self.task.extra_data.get("retry_base_delay", 1.0)) * (2 ** (attempt - 1))
                if not self._wait_for_retry(delay):
                    self._emit_control_result()
                    return
                continue
            else:
                if self._should_abort():
                    self._emit_control_result()
                    return
                self.file_service.forget_task(self.task.id)
                self._emit(
                    WorkerEventType.COMPLETED,
                    filepath=result.filepath,
                    title=result.title,
                    subtitle_status=result.subtitle_status or None,
                    finished_at=time.time(),
                )
                return

        if last_error is not None:  # Defensive; the loop always returns above.
            details = classify_download_error(last_error)
            self._emit(WorkerEventType.FAILED, error=details.user_message,
                       technical_details=details.technical_message, finished_at=time.time())

    def _on_paths(self, *paths, allowed_directory: str) -> None:
        self.file_service.track_paths(self.task.id, *paths, allowed_directory=allowed_directory)

    def _on_progress(self, data: dict) -> None:
        downloaded = int(data.get("downloaded_bytes") or 0)
        total = int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0)
        fraction = (downloaded / total) if total > 0 else None
        speed = float(data.get("speed") or 0)
        eta_value = data.get("eta")
        pieces = []
        if speed > 0:
            pieces.append(f"{speed / (1024 * 1024):.2f} MB/s")
        if eta_value is not None:
            pieces.append(f"ETA {int(max(0, eta_value))}s")
        info = data.get("info_dict") or {}
        self._emit(
            WorkerEventType.PROGRESS,
            progress=fraction,
            speed_text=" | ".join(pieces),
            title=info.get("title"),
            downloaded_bytes=downloaded,
            total_bytes=total or None,
            eta_seconds=int(eta_value) if eta_value is not None else None,
        )

    def _on_processing(self, _data: dict) -> None:
        self._emit(WorkerEventType.PROCESSING)
