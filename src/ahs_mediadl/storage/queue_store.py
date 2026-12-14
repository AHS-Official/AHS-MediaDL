"""Durable persistence for the live download queue."""

from __future__ import annotations

import json
import os
from typing import Any, Iterable

from ..constants import QUEUE_FILE
from ..core.models import DownloadStatus, DownloadTask
from .atomic_json import atomic_write_json, read_json
from .migrations import StorageSchemaError, UnsupportedSchemaVersionError


QUEUE_SCHEMA_VERSION = 1
_PERSISTED_STATUSES = {
    DownloadStatus.QUEUED.value,
    DownloadStatus.DOWNLOADING.value,
    DownloadStatus.PROCESSING.value,
    DownloadStatus.PAUSED.value,
    DownloadStatus.INTERRUPTED.value,
}


class QueueStore:
    """Read and atomically write recoverable queue tasks in display order."""

    def __init__(self, path: str = QUEUE_FILE) -> None:
        self.path = os.path.expanduser(path)

    def load(self) -> list[dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        try:
            payload = read_json(self.path, default=None)
        except json.JSONDecodeError as exc:
            raise StorageSchemaError(f"Queue file contains invalid JSON: {self.path}") from exc

        if not isinstance(payload, dict):
            raise StorageSchemaError("Queue JSON must contain an object")
        version = payload.get("schema_version")
        if isinstance(version, bool) or not isinstance(version, int) or version < 0:
            raise StorageSchemaError(f"Invalid queue schema version: {version!r}")
        if version > QUEUE_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"Queue schema {version} is newer than supported schema {QUEUE_SCHEMA_VERSION}"
            )
        if version != QUEUE_SCHEMA_VERSION:
            raise StorageSchemaError(f"No queue migration path from schema {version}")

        tasks = payload.get("tasks")
        if not isinstance(tasks, list):
            raise StorageSchemaError("Queue envelope 'tasks' must be a list")

        validated: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, item in enumerate(tasks):
            if not isinstance(item, dict):
                raise StorageSchemaError(f"Queue task at index {index} must be an object")
            try:
                task = DownloadTask.from_dict(item)
            except (TypeError, ValueError, KeyError) as exc:
                raise StorageSchemaError(f"Queue task at index {index} is invalid: {exc}") from exc
            if not task.id or task.id in seen:
                raise StorageSchemaError(f"Queue contains a duplicate or empty task ID at index {index}")
            seen.add(task.id)
            if task.status.value in _PERSISTED_STATUSES:
                clean = task.to_dict()
                clean["cancel_requested"] = False
                validated.append(clean)
        return validated

    def save(self, tasks: Iterable[DownloadTask | dict[str, Any]]) -> None:
        if isinstance(tasks, (str, bytes, dict)):
            raise TypeError("Queue tasks must be an iterable of task objects")

        clean: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in tasks:
            if isinstance(item, DownloadTask):
                task = DownloadTask.from_dict(item.to_dict())
            elif isinstance(item, dict):
                task = DownloadTask.from_dict(item)
            else:
                raise TypeError("Every persisted queue item must be a DownloadTask or dictionary")
            if not task.id or task.id in seen:
                raise ValueError(f"Duplicate or empty queue task ID: {task.id!r}")
            seen.add(task.id)
            if task.status.value not in _PERSISTED_STATUSES:
                continue
            payload = task.to_dict()
            payload["cancel_requested"] = False
            clean.append(payload)

        atomic_write_json(
            self.path,
            {"schema_version": QUEUE_SCHEMA_VERSION, "tasks": clean},
            ensure_ascii=False,
            indent=1,
        )
