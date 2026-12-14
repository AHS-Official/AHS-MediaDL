"""Versioned download-history persistence."""

from __future__ import annotations

import json
import os
from typing import Any

from ..constants import HISTORY_FILE
from .atomic_json import atomic_write_json, read_json
from .migrations import (
    StorageSchemaError, StorageWriteBlockedError, history_envelope, migrate_history_payload,
)


class HistoryStore:
    def __init__(self, path: str = HISTORY_FILE) -> None:
        self.path = os.path.expanduser(path)
        self.load_error: Exception | None = None
        self.write_blocked = False

    def load(self) -> list[dict[str, Any]]:
        self.load_error = None
        self.write_blocked = False
        try:
            payload = read_json(self.path, default=[])
            return migrate_history_payload(payload)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            # Preserve the original file and keep startup usable with an empty view.
            self.load_error = StorageSchemaError(
                f"Could not read history file {self.path}: {exc}"
            )
            self.write_blocked = True
            return []
        except StorageSchemaError as exc:
            self.load_error = exc
            self.write_blocked = True
            raise

    def save(self, items: list[dict[str, Any]]) -> None:
        if not isinstance(items, list):
            raise TypeError("History must be a list")
        if self.write_blocked:
            raise StorageWriteBlockedError(
                f"Refusing to overwrite unreadable history file: {self.path}"
            )
        clean: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                raise TypeError("Every history item must be a dictionary")
            clean.append({key: value for key, value in item.items() if key != "cancel_requested"})
        atomic_write_json(
            self.path,
            history_envelope(clean),
            ensure_ascii=False,
            indent=1,
        )
