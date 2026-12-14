"""Pure presentation helpers for the main download queue."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


ACTIVE_STATUSES = frozenset({"queued", "downloading", "processing", "paused"})
FAILED_STATUSES = frozenset({"failed", "interrupted", "cancelled"})


def status_counts(items: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Return counts for the four main-screen status filters."""
    counts = {"all": 0, "downloading": 0, "completed": 0, "failed": 0}
    for item in items:
        status = str(item.get("status", ""))
        counts["all"] += 1
        if status in ACTIVE_STATUSES:
            counts["downloading"] += 1
        elif status == "completed":
            counts["completed"] += 1
        elif status in FAILED_STATUSES:
            counts["failed"] += 1
    return counts


def sort_items(
    items: Iterable[Mapping[str, Any]],
    managed_order: Iterable[str] = (),
    *,
    filter_key: str = "all",
) -> list[Mapping[str, Any]]:
    """Sort cards oldest-first while honoring FIFO reordering of queued tasks.

    Completed-only view is newest-completion first. In other views, all cards
    start in creation order, including restored history records. The queued
    cards then occupy the same queued slots but are filled in QueueManager's
    current FIFO order; non-queued cards never change their relative order.
    """
    materialized = list(items)
    if filter_key == "completed":
        return sorted(
            materialized,
            key=lambda item: (
                -float(item.get("finished_at") or item.get("created_at") or 0),
                str(item.get("id", "")),
            ),
        )

    ordered = sorted(
        materialized,
        key=lambda item: (
            float(item.get("created_at") or 0),
            str(item.get("id", "")),
        ),
    )
    queued_by_id = {
        str(item.get("id", "")): item
        for item in ordered
        if item.get("status") == "queued"
    }

    queue_order = [
        task_id for task_id in managed_order
        if task_id in queued_by_id
    ]
    queued_seen = set(queue_order)
    for item in ordered:
        task_id = str(item.get("id", ""))
        if item.get("status") == "queued" and task_id not in queued_seen:
            queue_order.append(task_id)
            queued_seen.add(task_id)

    queued_iter = iter(queue_order)
    result: list[Mapping[str, Any]] = []
    for item in ordered:
        if item.get("status") == "queued":
            result.append(queued_by_id[next(queued_iter)])
        else:
            result.append(item)
    return result


def title_matches_query(item: Mapping[str, Any], query: str) -> bool:
    """Match the search query against the media title only, never the URL."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return True
    title = str(item.get("title") or "").casefold()
    return needle in title


def history_view_items(
    items: Iterable[Mapping[str, Any]], query: str = ""
) -> list[Mapping[str, Any]]:
    """Return completed archive records matching the history search, newest first."""
    completed = [
        item for item in items
        if item.get("status") == "completed" and title_matches_query(item, query)
    ]
    return sort_items(completed, filter_key="completed")
