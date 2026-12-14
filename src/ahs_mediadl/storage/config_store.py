"""Versioned configuration persistence."""

from __future__ import annotations

import json
import os
from typing import Any

from ..constants import CONFIG_FILE
from .atomic_json import atomic_write_json, read_json
from .migrations import (
    StorageSchemaError, StorageWriteBlockedError, config_envelope, migrate_config_payload,
)


class ConfigStore:
    def __init__(self, path: str = CONFIG_FILE) -> None:
        self.path = os.path.expanduser(path)
        self.load_error: Exception | None = None
        self.write_blocked = False

    def load(self) -> dict[str, Any]:
        self.load_error = None
        self.write_blocked = False
        try:
            payload = read_json(self.path, default={})
            return migrate_config_payload(payload)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            # Keep startup usable, but never replace a file we could not read.
            self.load_error = StorageSchemaError(
                f"Could not read configuration file {self.path}: {exc}"
            )
            self.write_blocked = True
            return {}
        except StorageSchemaError as exc:
            self.load_error = exc
            self.write_blocked = True
            raise

    def save(self, config: dict[str, Any]) -> None:
        if not isinstance(config, dict):
            raise TypeError("Configuration must be a dictionary")
        if self.write_blocked:
            raise StorageWriteBlockedError(
                f"Refusing to overwrite unreadable configuration file: {self.path}"
            )
        atomic_write_json(
            self.path,
            config_envelope(config),
            ensure_ascii=True,
            indent=2,
        )
