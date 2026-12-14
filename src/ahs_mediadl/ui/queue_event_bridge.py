"""Dispatch queue events onto the UI's owning thread."""

from __future__ import annotations

from typing import Any, Callable


class QueueEventBridge:
    """Adapt worker-thread queue callbacks to a UI event dispatcher.

    ``schedule`` must accept a callback and its positional arguments, matching
    the shape of ``GLib.idle_add``. The handler is only called by the scheduled
    callback, so GTK widgets are never touched directly by download workers.
    """

    def __init__(
        self,
        schedule: Callable[..., Any],
        handler: Callable[[Any], Any],
    ) -> None:
        if not callable(schedule):
            raise TypeError("schedule must be callable")
        if not callable(handler):
            raise TypeError("handler must be callable")
        self._schedule = schedule
        self._handler = handler

    def __call__(self, event: Any) -> Any:
        return self._schedule(self._deliver, event)

    def _deliver(self, event: Any) -> bool:
        self._handler(event)
        return False
