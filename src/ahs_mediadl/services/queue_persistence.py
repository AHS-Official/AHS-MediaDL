"""Throttled persistence coordinator for QueueManager snapshots."""

from __future__ import annotations

import logging
import threading

from ..core.queue_manager import QueueManager
from ..storage.queue_store import QueueStore


LOGGER = logging.getLogger(__name__)


class QueuePersistence:
    """Persist queue snapshots periodically without blocking GTK on progress."""

    def __init__(
        self,
        queue: QueueManager,
        store: QueueStore,
        *,
        delay_seconds: float = 0.75,
    ) -> None:
        if delay_seconds < 0:
            raise ValueError("delay_seconds must not be negative")
        self.queue = queue
        self.store = store
        self.delay_seconds = float(delay_seconds)
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        self._closed = False
        self._suspended = False
        self.last_error: Exception | None = None

    @property
    def suspended(self) -> bool:
        with self._lock:
            return self._suspended

    def suspend(self) -> None:
        """Stop writing when an existing queue snapshot cannot be trusted."""
        with self._lock:
            self._suspended = True
            self._cancel_timer_locked()

    def schedule_save(self) -> None:
        with self._lock:
            if self._closed or self._suspended:
                return
            if self._timer is not None:
                return
            timer = threading.Timer(self.delay_seconds, self._save_from_timer)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def flush(self) -> None:
        """Synchronously save the latest snapshot; propagate errors to caller."""
        with self._lock:
            if self._suspended:
                return
            self._cancel_timer_locked()
            self._save_locked()

    def close(self) -> None:
        """Cancel pending writes and synchronously persist before application exit."""
        with self._lock:
            self._cancel_timer_locked()
            if not self._suspended:
                self._save_locked()
            self._closed = True

    def _save_from_timer(self) -> None:
        with self._lock:
            self._timer = None
            if self._closed or self._suspended:
                return
            try:
                self._save_locked()
            except Exception as exc:  # Timer thread must not terminate the app.
                self.last_error = exc
                LOGGER.exception("Could not persist the download queue")

    def _save_locked(self) -> None:
        try:
            self.store.save(self.queue.all_tasks())
        except Exception as exc:
            self.last_error = exc
            raise
        else:
            self.last_error = None

    def _cancel_timer_locked(self) -> None:
        timer = self._timer
        self._timer = None
        if timer is not None:
            timer.cancel()
