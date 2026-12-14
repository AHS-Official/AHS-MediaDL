"""Thread-safe, UI-independent download queue and concurrency controller.

The queue manager owns task ordering and scheduling, but it does not know
about GTK or yt-dlp. A worker adapter is supplied by the download-service
layer in a later phase. Workers must start asynchronously and report their
lifecycle through the supplied event callback.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
import logging
import threading
import time
from typing import Callable, Iterable, Protocol

from .models import DownloadStatus, DownloadTask
from .state_machine import transition


LOGGER = logging.getLogger(__name__)
MIN_CONCURRENT_DOWNLOADS = 1
MAX_CONCURRENT_DOWNLOADS = 10
DEFAULT_CONCURRENT_DOWNLOADS = 3


class WorkerEventType(str, Enum):
    """Lifecycle events emitted by a download worker."""

    PROGRESS = "progress"
    PROCESSING = "processing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class WorkerEvent:
    """A worker-to-queue update.

    ``progress`` must be a fraction in the inclusive range 0..1. The manager
    clamps it defensively. ``filepath`` and ``error`` are relevant to terminal
    events. The event is immutable so it can safely cross thread boundaries.
    """

    task_id: str
    type: WorkerEventType
    progress: float | None = None
    speed_text: str | None = None
    filepath: str | None = None
    error: str | None = None
    finished_at: float | None = None
    title: str | None = None
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    eta_seconds: int | None = None
    technical_details: str | None = None
    subtitle_status: str | None = None


class DownloadWorker(Protocol):
    """Minimal contract expected from the future yt-dlp worker adapter.

    ``start`` must return quickly and run the actual operation asynchronously.
    ``request_pause`` must eventually emit a PAUSED event once the worker has
    safely stopped and released its resources. A paused task is later resumed
    by creating a fresh worker from the same DownloadTask snapshot; the worker
    adapter is responsible for resuming an existing partial download where
    supported. ``request_cancel`` must eventually emit CANCELLED.
    """

    def start(self) -> None: ...

    def request_pause(self) -> None: ...

    def request_cancel(self) -> None: ...


WorkerEventCallback = Callable[[WorkerEvent], None]
WorkerFactory = Callable[[DownloadTask, WorkerEventCallback], DownloadWorker]
PartialCleanup = Callable[[DownloadTask], None]


class QueueEventType(str, Enum):
    TASK_ADDED = "task_added"
    TASK_UPDATED = "task_updated"
    TASK_REMOVED = "task_removed"
    QUEUE_CHANGED = "queue_changed"
    CONTROL_ERROR = "control_error"
    CLEANUP_ERROR = "cleanup_error"


@dataclass(frozen=True, slots=True)
class QueueEvent:
    """Immutable notification for a UI or application observer."""

    type: QueueEventType
    task: DownloadTask | None = None
    task_id: str | None = None
    queue_ids: tuple[str, ...] = ()
    message: str = ""


QueueEventCallback = Callable[[QueueEvent], None]


class QueueManagerError(RuntimeError):
    """Base exception for invalid queue-manager operations."""


class DuplicateTaskError(QueueManagerError):
    """Raised when a task ID is already registered."""


class QueueManager:
    """Own tasks, preserve their display order, and schedule queued work.

    The manager is independent of GTK and yt-dlp. It invokes the injected
    ``worker_factory`` only when a concurrency slot is available. Workers
    report state changes through ``WorkerEvent`` objects.

    Reducing the concurrency limit never interrupts running tasks. It simply
    prevents new tasks from starting until the active count falls below the
    new limit, matching the application's approved settings behavior.
    """

    def __init__(
        self,
        worker_factory: WorkerFactory,
        *,
        max_concurrent: int = DEFAULT_CONCURRENT_DOWNLOADS,
        partial_cleanup: PartialCleanup | None = None,
        on_event: QueueEventCallback | None = None,
    ) -> None:
        self._validate_limit(max_concurrent)
        if not callable(worker_factory):
            raise TypeError("worker_factory must be callable")

        self._worker_factory = worker_factory
        self._partial_cleanup = partial_cleanup or (lambda _task: None)
        self._on_event = on_event
        self._max_concurrent = max_concurrent

        self._lock = threading.RLock()
        self._tasks: dict[str, DownloadTask] = {}
        # This list is the unified presentation order. Filtering it for QUEUED
        # tasks gives the actual FIFO execution order.
        self._order: list[str] = []
        self._active_ids: set[str] = set()
        self._starting_ids: set[str] = set()
        self._workers: dict[str, DownloadWorker] = {}
        # A new generation is assigned every time a task starts or resumes.
        # Late events from an older worker instance are therefore rejected.
        self._generations: dict[str, int] = {}
        self._pause_requested: set[str] = set()
        self._cancel_requested: set[str] = set()

    @staticmethod
    def _validate_limit(value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("max_concurrent must be an integer")
        if not MIN_CONCURRENT_DOWNLOADS <= value <= MAX_CONCURRENT_DOWNLOADS:
            raise ValueError(
                f"max_concurrent must be between {MIN_CONCURRENT_DOWNLOADS} "
                f"and {MAX_CONCURRENT_DOWNLOADS}"
            )

    @property
    def max_concurrent(self) -> int:
        with self._lock:
            return self._max_concurrent

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active_ids)

    @property
    def active_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(task_id for task_id in self._order if task_id in self._active_ids)

    @property
    def queue_ids(self) -> tuple[str, ...]:
        with self._lock:
            return self._queued_ids_locked()

    def set_max_concurrent(self, value: int) -> None:
        """Set the limit for future admissions; never stop active work."""
        self._validate_limit(value)
        with self._lock:
            self._max_concurrent = value
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))

    def add_task(self, task: DownloadTask) -> DownloadTask:
        """Register and enqueue a task, then fill available worker slots."""
        if not isinstance(task, DownloadTask):
            raise TypeError("task must be a DownloadTask")
        if task.status is not DownloadStatus.QUEUED:
            raise ValueError("Only tasks in QUEUED state can be added")

        owned_task = DownloadTask.from_dict(deepcopy(task.to_dict()))
        with self._lock:
            if owned_task.id in self._tasks:
                raise DuplicateTaskError(f"Task already exists: {owned_task.id}")
            self._tasks[owned_task.id] = owned_task
            self._order.append(owned_task.id)
            snapshot = self._snapshot(owned_task)

        self._publish(QueueEvent(QueueEventType.TASK_ADDED, task=snapshot, task_id=snapshot.id))
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return self.get_task(snapshot.id) or snapshot

    def restore_tasks(self, tasks: Iterable[DownloadTask]) -> tuple[DownloadTask, ...]:
        """Restore a persisted queue in one batch without losing its FIFO order.

        Tasks that were downloading/processing when the previous process exited
        are returned to QUEUED so yt-dlp can continue their partial files. Tasks
        that the user had explicitly paused remain PAUSED. Terminal tasks are
        rejected because history, not the live queue, owns those records.
        """
        restored: list[DownloadTask] = []
        seen: set[str] = set()
        recoverable = {
            DownloadStatus.QUEUED,
            DownloadStatus.DOWNLOADING,
            DownloadStatus.PROCESSING,
            DownloadStatus.PAUSED,
            DownloadStatus.INTERRUPTED,
        }

        for task in tasks:
            if not isinstance(task, DownloadTask):
                raise TypeError("Every restored item must be a DownloadTask")
            snapshot = self._snapshot(task)
            if snapshot.status not in recoverable:
                raise ValueError(
                    f"Cannot restore a task in terminal state: {snapshot.status.value}"
                )
            if not snapshot.id or snapshot.id in seen:
                raise DuplicateTaskError(f"Duplicate or empty restored task ID: {snapshot.id!r}")
            seen.add(snapshot.id)
            if snapshot.status in (
                DownloadStatus.DOWNLOADING,
                DownloadStatus.PROCESSING,
                DownloadStatus.INTERRUPTED,
            ):
                snapshot.status = DownloadStatus.QUEUED
                snapshot.speed_text = ""
                snapshot.cancel_requested = False
                snapshot.finished_at = 0.0
            elif snapshot.status is DownloadStatus.PAUSED:
                snapshot.speed_text = ""
                snapshot.cancel_requested = False
            restored.append(snapshot)

        with self._lock:
            conflicts = seen.intersection(self._tasks)
            if conflicts:
                raise DuplicateTaskError(
                    "Restored task IDs already exist: " + ", ".join(sorted(conflicts))
                )
            for task in restored:
                self._tasks[task.id] = task
                self._order.append(task.id)
                self._generations.setdefault(task.id, 0)
            snapshots = tuple(self._snapshot(task) for task in restored)

        for task in snapshots:
            self._publish(QueueEvent(QueueEventType.TASK_ADDED, task=task, task_id=task.id))
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return tuple(self.get_task(task.id) or task for task in snapshots)

    def get_task(self, task_id: str) -> DownloadTask | None:
        with self._lock:
            task = self._tasks.get(task_id)
            return self._snapshot(task) if task is not None else None

    def all_tasks(self) -> tuple[DownloadTask, ...]:
        with self._lock:
            return tuple(self._snapshot(self._tasks[task_id]) for task_id in self._order)

    def reorder(self, task_id: str, new_index: int) -> bool:
        """Move any card in the unified order; queued relative order follows it."""
        if isinstance(new_index, bool) or not isinstance(new_index, int):
            raise TypeError("new_index must be an integer")
        with self._lock:
            if task_id not in self._tasks:
                return False
            if not 0 <= new_index < len(self._order):
                raise IndexError("new_index is outside the task list")
            old_index = self._order.index(task_id)
            if old_index == new_index:
                return True
            self._order.pop(old_index)
            self._order.insert(new_index, task_id)
            queue_ids = self._queued_ids_locked()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=queue_ids))
        return True

    def reorder_queued(self, task_id: str, new_index: int) -> bool:
        """Move one QUEUED task within the queued-task subsequence only.

        Active and terminal tasks keep their positions in the unified display
        order. The queued subsequence is replaced in-place, so the scheduler's
        FIFO order and the UI's drag-and-drop order stay identical.
        """
        if isinstance(new_index, bool) or not isinstance(new_index, int):
            raise TypeError("new_index must be an integer")

        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status is not DownloadStatus.QUEUED:
                return False

            queued_positions = [
                index for index, current_id in enumerate(self._order)
                if self._tasks[current_id].status is DownloadStatus.QUEUED
            ]
            queued_ids = [self._order[index] for index in queued_positions]
            if not 0 <= new_index < len(queued_ids):
                raise IndexError("new_index is outside the queued-task list")

            old_index = queued_ids.index(task_id)
            if old_index == new_index:
                return True

            queued_ids.pop(old_index)
            queued_ids.insert(new_index, task_id)
            for position, queued_id in zip(queued_positions, queued_ids):
                self._order[position] = queued_id
            queue_ids = self._queued_ids_locked()

        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=queue_ids))
        return True

    def pause(self, task_id: str) -> bool:
        """Pause a queued or running task; running workers acknowledge PAUSED."""
        worker: DownloadWorker | None = None
        updated: DownloadTask | None = None
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return False
            if task.status is DownloadStatus.QUEUED:
                self._set_status_locked(task, DownloadStatus.PAUSED)
                updated = self._snapshot(task)
            elif task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                if task_id in self._pause_requested or task_id in self._cancel_requested:
                    return False
                self._pause_requested.add(task_id)
                if task_id not in self._starting_ids:
                    worker = self._workers.get(task_id)
            else:
                return False

        if worker is not None:
            self._request_worker_control(task_id, worker, "pause")
        if updated is not None:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=updated, task_id=task_id))
            self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return True

    def resume(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status is not DownloadStatus.PAUSED:
                return False
            self._set_status_locked(task, DownloadStatus.QUEUED)
            snapshot = self._snapshot(task)

        self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=snapshot, task_id=task_id))
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return True

    def pause_all(self) -> int:
        """Pause queued tasks immediately and request cooperative active pauses."""
        controls: list[tuple[str, DownloadWorker]] = []
        updated: list[DownloadTask] = []
        requested = 0
        with self._lock:
            for task_id in self._order:
                task = self._tasks[task_id]
                if task.status is DownloadStatus.QUEUED:
                    self._set_status_locked(task, DownloadStatus.PAUSED)
                    updated.append(self._snapshot(task))
                elif task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                    if task_id in self._pause_requested or task_id in self._cancel_requested:
                        continue
                    self._pause_requested.add(task_id)
                    requested += 1
                    worker = self._workers.get(task_id)
                    if worker is not None and task_id not in self._starting_ids:
                        controls.append((task_id, worker))

        for task in updated:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=task, task_id=task.id))
        for task_id, worker in controls:
            self._request_worker_control(task_id, worker, "pause")
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return len(updated) + requested

    def resume_all(self) -> int:
        updated: list[DownloadTask] = []
        with self._lock:
            for task_id in self._order:
                task = self._tasks[task_id]
                if task.status is DownloadStatus.PAUSED:
                    self._set_status_locked(task, DownloadStatus.QUEUED)
                    updated.append(self._snapshot(task))

        for task in updated:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=task, task_id=task.id))
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return len(updated)

    def cancel(self, task_id: str) -> bool:
        """Cancel one task. Active workers must acknowledge CANCELLED."""
        worker: DownloadWorker | None = None
        cleanup_task: DownloadTask | None = None
        updated: DownloadTask | None = None
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status in (
                DownloadStatus.COMPLETED,
                DownloadStatus.FAILED,
                DownloadStatus.CANCELLED,
                DownloadStatus.INTERRUPTED,
            ):
                return False

            if task.status in (DownloadStatus.QUEUED, DownloadStatus.PAUSED):
                self._set_status_locked(task, DownloadStatus.CANCELLED)
                task.cancel_requested = False
                task.finished_at = time.time()
                cleanup_task = self._snapshot(task)
                updated = self._snapshot(task)
            elif task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                if task_id in self._cancel_requested:
                    return False
                self._cancel_requested.add(task_id)
                task.cancel_requested = True
                if task_id not in self._starting_ids:
                    worker = self._workers.get(task_id)

        if worker is not None:
            self._request_worker_control(task_id, worker, "cancel")
        if cleanup_task is not None:
            self._cleanup_partial(cleanup_task)
        if updated is not None:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=updated, task_id=task_id))
            self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return True

    def cancel_all(self) -> int:
        """Cancel all waiting and active tasks; caller owns confirmation UI."""
        controls: list[tuple[str, DownloadWorker]] = []
        cleanup: list[DownloadTask] = []
        updated: list[DownloadTask] = []
        requested = 0
        with self._lock:
            for task_id in self._order:
                task = self._tasks[task_id]
                if task.status in (DownloadStatus.QUEUED, DownloadStatus.PAUSED):
                    self._set_status_locked(task, DownloadStatus.CANCELLED)
                    task.cancel_requested = False
                    task.finished_at = time.time()
                    cleanup.append(self._snapshot(task))
                    updated.append(self._snapshot(task))
                    requested += 1
                elif task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                    if task_id in self._cancel_requested:
                        continue
                    self._cancel_requested.add(task_id)
                    task.cancel_requested = True
                    worker = self._workers.get(task_id)
                    if worker is not None and task_id not in self._starting_ids:
                        controls.append((task_id, worker))
                    requested += 1

        for task in cleanup:
            self._cleanup_partial(task)
        for task in updated:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=task, task_id=task.id))
        for task_id, worker in controls:
            self._request_worker_control(task_id, worker, "cancel")
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return requested

    def remove_queued(self, task_id: str) -> bool:
        """Remove one waiting task from the manager; active/paused tasks stay."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status is not DownloadStatus.QUEUED:
                return False
            del self._tasks[task_id]
            self._order.remove(task_id)
            self._generations.pop(task_id, None)
            self._clear_control_flags_locked(task_id)
            queue_ids = self._queued_ids_locked()

        self._publish(QueueEvent(QueueEventType.TASK_REMOVED, task_id=task_id))
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=queue_ids))
        self._schedule()
        return True

    def remove_terminal(self, task_id: str) -> bool:
        """Forget a failed, interrupted, or cancelled task and clean its partials.

        Completed downloads are intentionally retained for the history view. Active
        workers are never removed through this method.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            removable = {
                DownloadStatus.FAILED,
                DownloadStatus.INTERRUPTED,
                DownloadStatus.CANCELLED,
            }
            if task is None or task.status not in removable:
                return False
            if task_id in self._active_ids or task_id in self._starting_ids or task_id in self._workers:
                return False

            snapshot = self._snapshot(task)
            del self._tasks[task_id]
            self._order.remove(task_id)
            self._generations.pop(task_id, None)
            self._clear_control_flags_locked(task_id)
            queue_ids = self._queued_ids_locked()

        # The worker has already stopped for a terminal task. The injected
        # cleanup callback removes only paths tracked as belonging to this task.
        self._cleanup_partial(snapshot)
        self._publish(QueueEvent(QueueEventType.TASK_REMOVED, task_id=task_id))
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=queue_ids))
        self._schedule()
        return True

    def clear_queue(self) -> tuple[str, ...]:
        """Remove queued tasks only; running, paused, and terminal tasks remain."""
        with self._lock:
            removed = tuple(
                task_id for task_id in self._order
                if self._tasks[task_id].status is DownloadStatus.QUEUED
            )
            for task_id in removed:
                del self._tasks[task_id]
                self._order.remove(task_id)
                self._generations.pop(task_id, None)
                self._clear_control_flags_locked(task_id)
            queue_ids = self._queued_ids_locked()

        for task_id in removed:
            self._publish(QueueEvent(QueueEventType.TASK_REMOVED, task_id=task_id))
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=queue_ids))
        self._schedule()
        return removed

    def retry(self, task_id: str) -> bool:
        """Requeue a failed/interrupted task at its retained original position."""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None or task.status not in (DownloadStatus.FAILED, DownloadStatus.INTERRUPTED):
                return False
            self._set_status_locked(task, DownloadStatus.QUEUED)
            task.error = ""
            task.cancel_requested = False
            task.progress = 0.0
            task.speed_text = ""
            task.finished_at = 0.0
            self._clear_control_flags_locked(task_id)
            snapshot = self._snapshot(task)

        self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=snapshot, task_id=task_id))
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return True

    def retry_many(self, task_ids: list[str] | tuple[str, ...] | None = None) -> int:
        """Retry selected failed/interrupted tasks in their retained list order."""
        with self._lock:
            selected = set(task_ids) if task_ids is not None else None
            candidates = [
                task_id for task_id in self._order
                if (selected is None or task_id in selected)
                and self._tasks[task_id].status in (DownloadStatus.FAILED, DownloadStatus.INTERRUPTED)
            ]
        return sum(1 for task_id in candidates if self.retry(task_id))

    def handle_worker_event(self, event: WorkerEvent) -> bool:
        """Apply an event for the task's current run. Safe from worker threads.

        Real workers receive a generation-bound callback from ``_launch_worker``;
        this public convenience method is primarily useful for controlled tests
        and adapters that already guarantee they only emit current-run events.
        """
        return self._handle_worker_event(event, generation=None)

    def _handle_worker_event(self, event: WorkerEvent, generation: int | None) -> bool:
        """Apply an event, rejecting events from an earlier resumed run."""
        if not isinstance(event, WorkerEvent):
            raise TypeError("event must be a WorkerEvent")

        cleanup_task: DownloadTask | None = None
        updated: DownloadTask | None = None
        should_schedule = False

        with self._lock:
            task = self._tasks.get(event.task_id)
            if task is None or event.task_id not in self._active_ids:
                return False
            if generation is not None and self._generations.get(event.task_id) != generation:
                return False

            if event.type is WorkerEventType.PROGRESS:
                if event.progress is not None:
                    task.progress = min(1.0, max(0.0, float(event.progress)))
                if event.speed_text is not None:
                    task.speed_text = event.speed_text
                if event.title:
                    task.title = event.title
                if event.downloaded_bytes is not None:
                    task.extra_data["downloaded_bytes"] = max(0, int(event.downloaded_bytes))
                if event.total_bytes is not None:
                    task.extra_data["total_bytes"] = max(0, int(event.total_bytes))
                if event.eta_seconds is not None:
                    task.extra_data["eta_seconds"] = max(0, int(event.eta_seconds))
                updated = self._snapshot(task)

            elif event.type is WorkerEventType.PROCESSING:
                if task.status is DownloadStatus.DOWNLOADING:
                    self._set_status_locked(task, DownloadStatus.PROCESSING)
                    updated = self._snapshot(task)
                elif task.status is not DownloadStatus.PROCESSING:
                    return False

            elif event.type is WorkerEventType.PAUSED:
                if task.status not in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                    return False
                # Cancellation has precedence over a stale pause acknowledgement.
                if event.task_id in self._cancel_requested:
                    return False
                self._set_status_locked(task, DownloadStatus.PAUSED)
                task.speed_text = ""
                self._release_worker_locked(event.task_id)
                updated = self._snapshot(task)
                should_schedule = True

            elif event.type in (
                WorkerEventType.COMPLETED,
                WorkerEventType.FAILED,
                WorkerEventType.CANCELLED,
            ):
                target = {
                    WorkerEventType.COMPLETED: DownloadStatus.COMPLETED,
                    WorkerEventType.FAILED: DownloadStatus.FAILED,
                    WorkerEventType.CANCELLED: DownloadStatus.CANCELLED,
                }[event.type]
                if task.status not in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                    return False
                self._set_status_locked(task, target)
                task.finished_at = event.finished_at if event.finished_at is not None else time.time()
                if event.filepath is not None:
                    task.filepath = event.filepath
                if event.error is not None:
                    task.error = event.error
                if event.title:
                    task.title = event.title
                if event.technical_details is not None:
                    task.extra_data["technical_details"] = event.technical_details
                if event.subtitle_status is not None:
                    task.extra_data["subtitle_status"] = event.subtitle_status
                task.speed_text = ""
                if target is DownloadStatus.CANCELLED:
                    task.cancel_requested = False
                    cleanup_task = self._snapshot(task)
                elif target is DownloadStatus.COMPLETED:
                    task.progress = 1.0
                self._release_worker_locked(event.task_id)
                updated = self._snapshot(task)
                should_schedule = True

            else:  # Defensive against future enum additions.
                raise ValueError(f"Unsupported worker event: {event.type!r}")

        if cleanup_task is not None:
            self._cleanup_partial(cleanup_task)
        if updated is not None:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=updated, task_id=event.task_id))
        if should_schedule:
            self._schedule()
            self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))
        return True

    def _schedule(self) -> None:
        launches: list[DownloadTask] = []
        with self._lock:
            while len(self._active_ids) < self._max_concurrent:
                next_id = next(
                    (task_id for task_id in self._queued_ids_locked()),
                    None,
                )
                if next_id is None:
                    break
                task = self._tasks[next_id]
                self._set_status_locked(task, DownloadStatus.DOWNLOADING)
                self._active_ids.add(next_id)  # Reserve the slot before launching.
                self._starting_ids.add(next_id)
                launches.append(self._snapshot(task))

        for task in launches:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=task, task_id=task.id))
            self._launch_worker(task)

    def _launch_worker(self, task_snapshot: DownloadTask) -> None:
        task_id = task_snapshot.id
        with self._lock:
            generation = self._generations.get(task_id, 0) + 1
            self._generations[task_id] = generation

        def callback(event: WorkerEvent) -> bool:
            return self._handle_worker_event(event, generation)

        try:
            worker = self._worker_factory(task_snapshot, callback)
            # Validate the protocol structurally; Protocol isinstance checks
            # are intentionally avoided so ordinary test doubles work.
            for name in ("start", "request_pause", "request_cancel"):
                if not callable(getattr(worker, name, None)):
                    raise TypeError(f"Worker is missing required method: {name}")
        except Exception as exc:
            self._fail_to_start(task_id, exc)
            return

        with self._lock:
            if task_id not in self._active_ids:
                self._starting_ids.discard(task_id)
                return
            self._workers[task_id] = worker

        try:
            worker.start()
        except Exception as exc:
            self._fail_to_start(task_id, exc)
            return

        pause_after_start = False
        cancel_after_start = False
        with self._lock:
            self._starting_ids.discard(task_id)
            if task_id in self._active_ids:
                pause_after_start = task_id in self._pause_requested
                cancel_after_start = task_id in self._cancel_requested
                worker = self._workers.get(task_id)
            else:
                worker = None

        # A cancel request wins over a pause request.
        if worker is not None and cancel_after_start:
            self._request_worker_control(task_id, worker, "cancel")
        elif worker is not None and pause_after_start:
            self._request_worker_control(task_id, worker, "pause")

    def _fail_to_start(self, task_id: str, exc: Exception) -> None:
        updated: DownloadTask | None = None
        with self._lock:
            self._starting_ids.discard(task_id)
            task = self._tasks.get(task_id)
            if task is not None and task_id in self._active_ids:
                if task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PROCESSING):
                    self._set_status_locked(task, DownloadStatus.FAILED)
                    task.error = f"Worker could not start: {exc}"
                    task.cancel_requested = False
                    task.finished_at = time.time()
                    updated = self._snapshot(task)
                self._release_worker_locked(task_id)
        if updated is not None:
            self._publish(QueueEvent(QueueEventType.TASK_UPDATED, task=updated, task_id=task_id))
        self._schedule()
        self._publish(QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=self.queue_ids))

    def _request_worker_control(self, task_id: str, worker: DownloadWorker, action: str) -> None:
        try:
            if action == "pause":
                worker.request_pause()
            elif action == "cancel":
                worker.request_cancel()
            else:
                raise ValueError(f"Unknown worker action: {action}")
        except Exception as exc:
            with self._lock:
                self._pause_requested.discard(task_id)
                self._cancel_requested.discard(task_id)
                task = self._tasks.get(task_id)
                if task is not None and action == "cancel":
                    task.cancel_requested = False
                snapshot = self._snapshot(task) if task is not None else None
            self._publish(QueueEvent(
                QueueEventType.CONTROL_ERROR,
                task=snapshot,
                task_id=task_id,
                message=f"Could not request {action}: {exc}",
            ))

    def _cleanup_partial(self, task: DownloadTask) -> None:
        try:
            self._partial_cleanup(self._snapshot(task))
        except Exception as exc:
            LOGGER.exception("Partial-file cleanup failed for task %s", task.id)
            self._publish(QueueEvent(
                QueueEventType.CLEANUP_ERROR,
                task=task,
                task_id=task.id,
                message=str(exc),
            ))

    def _set_status_locked(self, task: DownloadTask, status: DownloadStatus) -> None:
        task.status = transition(task.status, status)

    def _release_worker_locked(self, task_id: str) -> None:
        self._active_ids.discard(task_id)
        self._starting_ids.discard(task_id)
        self._workers.pop(task_id, None)
        task = self._tasks.get(task_id)
        if task is not None:
            task.cancel_requested = False
        self._clear_control_flags_locked(task_id)

    def _clear_control_flags_locked(self, task_id: str) -> None:
        self._pause_requested.discard(task_id)
        self._cancel_requested.discard(task_id)

    def _queued_ids_locked(self) -> tuple[str, ...]:
        return tuple(
            task_id for task_id in self._order
            if self._tasks[task_id].status is DownloadStatus.QUEUED
        )

    @staticmethod
    def _snapshot(task: DownloadTask) -> DownloadTask:
        return DownloadTask.from_dict(deepcopy(task.to_dict()))

    def _publish(self, event: QueueEvent) -> None:
        callback = self._on_event
        if callback is None:
            return
        try:
            callback(event)
        except Exception:
            # Observer failures must not corrupt queue bookkeeping.
            LOGGER.exception("Queue event observer failed")
