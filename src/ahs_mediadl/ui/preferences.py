"""Small helpers for managing rows owned by Adw.PreferencesGroup."""

from __future__ import annotations

from typing import Any, MutableSequence


def clear_tracked_rows(group: Any, rows: MutableSequence[Any]) -> None:
    """Remove only rows explicitly added by the caller to a preferences group.

    Adw.PreferencesGroup has internal GTK children. Its generic widget
    ``get_first_child()`` API can return those implementation details rather
    than a row accepted by ``Adw.PreferencesGroup.remove()``. Keep explicit
    references to rows we add and remove only those references.
    """
    for row in tuple(rows):
        group.remove(row)
    rows.clear()
