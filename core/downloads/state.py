"""Typed lifecycle states shared by download workers and the UI."""

from enum import Enum


class DownloadState(str, Enum):
    """Lifecycle state independent from the text shown in the UI."""

    QUEUED = "queued"
    INSPECTING = "inspecting"
    STARTING = "starting"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    RETRYING = "retrying"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in {
            DownloadState.COMPLETED,
            DownloadState.FAILED,
            DownloadState.CANCELLED,
        }
