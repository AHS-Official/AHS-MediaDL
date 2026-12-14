"""Typed domain models for download tasks.

The legacy UI still consumes dictionaries in Phase 2.  DownloadTask provides
an explicit, tested model boundary without forcing a UI/queue rewrite yet.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import time
import uuid
from typing import Any, Mapping


class DownloadStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


@dataclass(slots=True)
class DownloadTask:
    """A typed representation of one download task.

    ``extra_data`` preserves fields introduced by older/future application
    layers so a model round-trip does not discard metadata it does not know.
    """

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    url: str = ""
    title: str = ""
    format_label: str = ""
    format_str: str = "bestvideo+bestaudio/best"
    convert_mp3: bool = False
    subtitles: list[str] = field(default_factory=list)
    download_dir: str = ""
    status: DownloadStatus = DownloadStatus.QUEUED
    progress: float = 0.0
    speed_text: str = ""
    error: str = ""
    filepath: str = ""
    created_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    cancel_requested: bool = False
    extra_data: dict[str, Any] = field(default_factory=dict, repr=False)

    _KNOWN_FIELDS = frozenset({
        "id", "url", "title", "format_label", "format_str", "convert_mp3",
        "subtitles", "download_dir", "status", "progress", "speed_text",
        "error", "filepath", "created_at", "finished_at", "cancel_requested",
    })

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "DownloadTask":
        """Build a task from the existing application's dictionary format."""
        if not isinstance(payload, Mapping):
            raise TypeError("A download task must be created from a mapping")

        values = dict(payload)
        raw_status = values.get("status", DownloadStatus.QUEUED.value)
        try:
            status = raw_status if isinstance(raw_status, DownloadStatus) else DownloadStatus(str(raw_status))
        except ValueError as exc:
            raise ValueError(f"Unknown download status: {raw_status!r}") from exc

        known = {key: values[key] for key in cls._KNOWN_FIELDS if key in values}
        known["status"] = status
        known["subtitles"] = list(values.get("subtitles") or [])
        known["extra_data"] = {key: value for key, value in values.items() if key not in cls._KNOWN_FIELDS}
        return cls(**known)

    def to_dict(self) -> dict[str, Any]:
        """Return the legacy-compatible dictionary representation."""
        result = dict(self.extra_data)
        result.update({
            "id": self.id,
            "url": self.url,
            "title": self.title,
            "format_label": self.format_label,
            "format_str": self.format_str,
            "convert_mp3": self.convert_mp3,
            "subtitles": list(self.subtitles),
            "download_dir": self.download_dir,
            "status": self.status.value,
            "progress": self.progress,
            "speed_text": self.speed_text,
            "error": self.error,
            "filepath": self.filepath,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "cancel_requested": self.cancel_requested,
        })
        return result
