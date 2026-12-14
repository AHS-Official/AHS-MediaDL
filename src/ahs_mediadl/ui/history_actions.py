"""Pure helpers for safe history selection and removal."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


TERMINAL_HISTORY_STATUSES = frozenset({"completed", "failed", "interrupted", "cancelled"})


def eligible_history_ids(items: Iterable[Mapping[str, Any]]) -> set[str]:
    """Return IDs for completed/failed/terminal records, never live tasks."""
    return {
        str(item.get("id"))
        for item in items
        if item.get("id") and item.get("status") in TERMINAL_HISTORY_STATUSES
    }


def completed_history_ids(items: Iterable[Mapping[str, Any]]) -> set[str]:
    """Return IDs shown in the Completed filter, the application's history."""
    return {
        str(item.get("id"))
        for item in items
        if item.get("id") and item.get("status") == "completed"
    }


def selected_completed_records(
    items: Iterable[Mapping[str, Any]], selected_ids: Iterable[str]
) -> list[Mapping[str, Any]]:
    """Select only completed records; stale or live IDs are ignored."""
    selected = {str(value) for value in selected_ids}
    return [
        item for item in items
        if str(item.get("id", "")) in selected and item.get("status") == "completed"
    ]


def remove_history_records(
    items: Iterable[Mapping[str, Any]], record_ids: Iterable[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Remove selected terminal records and return (remaining, removed).

    Live queue entries are never removed by history cleanup.
    """
    selected = {str(value) for value in record_ids}
    remaining: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    for raw in items:
        item = dict(raw)
        item_id = str(item.get("id", ""))
        if item_id in selected and item.get("status") in TERMINAL_HISTORY_STATUSES:
            removed.append(item)
        else:
            remaining.append(item)
    return remaining, removed
