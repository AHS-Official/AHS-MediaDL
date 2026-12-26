"""Pure recovery rules for interrupted downloads."""

from typing import Any


def get_persisted_pause_reason(worker: Any) -> str | None:
    """Persist only explicit user pauses; network pauses may resume on relaunch."""
    if (
        worker is not None
        and getattr(worker, "is_paused", False)
        and getattr(worker, "pause_reason", None) == "manual"
    ):
        return "manual"
    return None


def should_restore_manual_pause(record: Any) -> bool:
    """Return whether a recovery record represents a user-paused download."""
    return isinstance(record, dict) and record.get("pause_reason") == "manual"


def is_valid_recovery_record(record: Any) -> bool:
    """Return whether a recovery record has the required fields to recreate a download."""
    if not isinstance(record, dict):
        return False
    for field in ("url", "format_code", "save_path"):
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            return False
    return True
