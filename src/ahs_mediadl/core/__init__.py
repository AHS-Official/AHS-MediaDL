"""Domain models, state rules, and queue control for AHS-MediaDL."""

from .models import DownloadStatus, DownloadTask
from .state_machine import InvalidTransitionError, allowed_transitions, can_transition, transition
from .queue_manager import (
    DEFAULT_CONCURRENT_DOWNLOADS,
    MAX_CONCURRENT_DOWNLOADS,
    MIN_CONCURRENT_DOWNLOADS,
    DownloadWorker,
    DuplicateTaskError,
    QueueEvent,
    QueueEventType,
    QueueManager,
    QueueManagerError,
    WorkerEvent,
    WorkerEventType,
)

__all__ = [
    "DownloadStatus",
    "DownloadTask",
    "InvalidTransitionError",
    "allowed_transitions",
    "can_transition",
    "transition",
    "DEFAULT_CONCURRENT_DOWNLOADS",
    "MIN_CONCURRENT_DOWNLOADS",
    "MAX_CONCURRENT_DOWNLOADS",
    "DownloadWorker",
    "DuplicateTaskError",
    "QueueEvent",
    "QueueEventType",
    "QueueManager",
    "QueueManagerError",
    "WorkerEvent",
    "WorkerEventType",
]
