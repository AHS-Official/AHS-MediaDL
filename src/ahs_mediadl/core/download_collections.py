"""Separate in-memory download sessions from the persistent completed history.

The GTK layer still uses plain dictionaries, so these collections provide a
small, explicit boundary while preserving the existing UI data shape.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable, Mapping


_LEGACY_UNFINISHED_STATUSES = frozenset({"downloading", "processing", "queued", "paused"})


def legacy_unfinished_session_items(
    items: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Convert pre-session active history entries to interrupted session items.

    Previous releases stored the entire UI list in history.json. When upgrading,
    unfinished records from that file cannot safely be resumed without their
    QueueStore snapshot, but keeping them visible as interrupted lets users retry
    them instead of silently losing the old entries.
    """
    migrated: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise TypeError("Every legacy history item must be a mapping")
        if item.get("status") not in _LEGACY_UNFINISHED_STATUSES or not item.get("id"):
            continue
        snapshot = deepcopy(dict(item))
        snapshot["status"] = "interrupted"
        snapshot["cancel_requested"] = False
        migrated.append(snapshot)
    return migrated


class DownloadSession:
    """Downloads visible during the current application session.

    Session entries are intentionally in-memory only. Recoverable unfinished
    work is persisted independently by QueueStore/QueuePersistence.
    """

    def __init__(self, items: Iterable[Mapping[str, Any]] = ()) -> None:
        self.items: list[dict[str, Any]] = []
        self.replace(items)

    def find(self, item_id: str) -> dict[str, Any] | None:
        for item in self.items:
            if str(item.get("id", "")) == str(item_id):
                return item
        return None

    def upsert(
        self,
        item: Mapping[str, Any],
        *,
        prepend: bool = True,
    ) -> dict[str, Any]:
        """Insert a task or update its existing session snapshot in place."""
        if not isinstance(item, Mapping):
            raise TypeError("A session item must be a mapping")
        item_id = str(item.get("id", ""))
        if not item_id:
            raise ValueError("A session item must have a non-empty ID")

        existing = self.find(item_id)
        snapshot = deepcopy(dict(item))
        if existing is not None:
            existing.update(snapshot)
            return existing

        if prepend:
            self.items.insert(0, snapshot)
        else:
            self.items.append(snapshot)
        return snapshot

    def remove(self, item_ids: Iterable[str]) -> list[dict[str, Any]]:
        selected = {str(item_id) for item_id in item_ids}
        if not selected:
            return []
        removed = [item for item in self.items if str(item.get("id", "")) in selected]
        self.items[:] = [
            item for item in self.items if str(item.get("id", "")) not in selected
        ]
        return removed

    def replace(self, items: Iterable[Mapping[str, Any]]) -> None:
        replacement: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, Mapping):
                raise TypeError("Every session item must be a mapping")
            item_id = str(item.get("id", ""))
            if not item_id:
                raise ValueError("Every session item must have a non-empty ID")
            if item_id in seen:
                continue
            seen.add(item_id)
            replacement.append(deepcopy(dict(item)))
        self.items[:] = replacement


class DownloadHistory:
    """Persistent archive model containing successful downloads only."""

    def __init__(self, items: Iterable[Mapping[str, Any]] = ()) -> None:
        self.items: list[dict[str, Any]] = []
        self.replace(items)

    def find(self, item_id: str) -> dict[str, Any] | None:
        for item in self.items:
            if str(item.get("id", "")) == str(item_id):
                return item
        return None

    def replace(self, items: Iterable[Mapping[str, Any]]) -> None:
        """Load only completed records and discard duplicate IDs safely."""
        replacement: list[dict[str, Any]] = []
        positions: dict[str, int] = {}
        for item in items:
            if not isinstance(item, Mapping):
                raise TypeError("Every history item must be a mapping")
            if item.get("status") != "completed":
                continue
            item_id = str(item.get("id", ""))
            if not item_id:
                # A record without an ID cannot be updated or removed safely.
                continue
            snapshot = deepcopy(dict(item))
            if item_id in positions:
                replacement[positions[item_id]].update(snapshot)
            else:
                positions[item_id] = len(replacement)
                replacement.append(snapshot)
        self.items[:] = replacement

    def record_completed(self, item: Mapping[str, Any]) -> bool:
        """Upsert one successful download; return False for non-completed tasks."""
        if not isinstance(item, Mapping):
            raise TypeError("A history item must be a mapping")
        if item.get("status") != "completed":
            return False
        item_id = str(item.get("id", ""))
        if not item_id:
            raise ValueError("A completed history item must have a non-empty ID")

        snapshot = deepcopy(dict(item))
        existing = self.find(item_id)
        if existing is not None:
            existing.update(snapshot)
        else:
            self.items.insert(0, snapshot)
        return True

    def remove(self, item_ids: Iterable[str]) -> list[dict[str, Any]]:
        selected = {str(item_id) for item_id in item_ids}
        if not selected:
            return []
        removed = [item for item in self.items if str(item.get("id", "")) in selected]
        self.items[:] = [
            item for item in self.items if str(item.get("id", "")) not in selected
        ]
        return removed

    def clear(self) -> list[dict[str, Any]]:
        removed = list(self.items)
        self.items.clear()
        return removed
