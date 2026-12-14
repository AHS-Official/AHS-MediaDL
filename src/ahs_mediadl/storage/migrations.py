"""Versioned, backward-compatible persistence payload migrations."""

from __future__ import annotations

from typing import Any


CURRENT_SCHEMA_VERSION = 1


class StorageSchemaError(ValueError):
    """Base class for unsupported or malformed persisted data."""


class UnsupportedSchemaVersionError(StorageSchemaError):
    """Raised rather than overwriting data written by a newer application."""


class StorageWriteBlockedError(StorageSchemaError):
    """Raised when saving would overwrite a file that could not be read safely."""


def migrate_config_payload(payload: Any) -> dict[str, Any]:
    """Convert a legacy config dictionary or v1 envelope to the public dict."""
    if not isinstance(payload, dict):
        raise StorageSchemaError("Configuration JSON must contain an object")

    if "schema_version" not in payload or "data" not in payload:
        # Version 0: the original application stored config values at the root.
        return dict(payload)

    version = _schema_version(payload["schema_version"])
    if version > CURRENT_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Config schema {version} is newer than supported schema {CURRENT_SCHEMA_VERSION}"
        )
    if version != CURRENT_SCHEMA_VERSION:
        raise StorageSchemaError(f"No config migration path from schema {version}")

    data = payload["data"]
    if not isinstance(data, dict):
        raise StorageSchemaError("Config envelope 'data' must be an object")
    return dict(data)


def migrate_history_payload(payload: Any) -> list[dict[str, Any]]:
    """Convert a legacy list or v1 envelope to the public list representation."""
    if isinstance(payload, list):
        items = payload  # Version 0: original history.json root list.
    elif isinstance(payload, dict) and "schema_version" in payload and "items" in payload:
        version = _schema_version(payload["schema_version"])
        if version > CURRENT_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"History schema {version} is newer than supported schema {CURRENT_SCHEMA_VERSION}"
            )
        if version != CURRENT_SCHEMA_VERSION:
            raise StorageSchemaError(f"No history migration path from schema {version}")
        items = payload["items"]
    else:
        raise StorageSchemaError("History JSON must contain a list or a supported envelope")

    if not isinstance(items, list):
        raise StorageSchemaError("History envelope 'items' must be a list")
    if any(not isinstance(item, dict) for item in items):
        raise StorageSchemaError("Every history item must be an object")
    return [dict(item) for item in items]


def config_envelope(config: dict[str, Any]) -> dict[str, Any]:
    return {"schema_version": CURRENT_SCHEMA_VERSION, "data": dict(config)}


def history_envelope(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": CURRENT_SCHEMA_VERSION,
        "items": [dict(item) for item in items],
    }


def _schema_version(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise StorageSchemaError(f"Invalid schema version: {value!r}")
    return value
