"""Validated download-task status transitions."""

from __future__ import annotations

from .models import DownloadStatus


class InvalidTransitionError(ValueError):
    """Raised when a task is moved through an unsupported state transition."""


_ALLOWED_TRANSITIONS: dict[DownloadStatus, frozenset[DownloadStatus]] = {
    DownloadStatus.QUEUED: frozenset({
        DownloadStatus.DOWNLOADING,
        DownloadStatus.PAUSED,
        DownloadStatus.CANCELLED,
        DownloadStatus.FAILED,
        DownloadStatus.INTERRUPTED,
    }),
    DownloadStatus.DOWNLOADING: frozenset({
        DownloadStatus.PROCESSING,
        DownloadStatus.PAUSED,
        DownloadStatus.COMPLETED,
        DownloadStatus.FAILED,
        DownloadStatus.CANCELLED,
        DownloadStatus.INTERRUPTED,
    }),
    DownloadStatus.PROCESSING: frozenset({
        DownloadStatus.PAUSED,
        DownloadStatus.COMPLETED,
        DownloadStatus.FAILED,
        DownloadStatus.CANCELLED,
        DownloadStatus.INTERRUPTED,
    }),
    DownloadStatus.PAUSED: frozenset({
        DownloadStatus.QUEUED,
        DownloadStatus.DOWNLOADING,
        DownloadStatus.CANCELLED,
        DownloadStatus.FAILED,
        DownloadStatus.INTERRUPTED,
    }),
    DownloadStatus.FAILED: frozenset({DownloadStatus.QUEUED}),
    DownloadStatus.INTERRUPTED: frozenset({
        DownloadStatus.QUEUED,
        DownloadStatus.CANCELLED,
        DownloadStatus.FAILED,
    }),
    DownloadStatus.COMPLETED: frozenset(),
    DownloadStatus.CANCELLED: frozenset(),
}


def can_transition(current: DownloadStatus | str, target: DownloadStatus | str) -> bool:
    """Return whether the requested status transition is allowed."""
    current_status = _coerce_status(current)
    target_status = _coerce_status(target)
    return current_status == target_status or target_status in _ALLOWED_TRANSITIONS[current_status]


def transition(current: DownloadStatus | str, target: DownloadStatus | str) -> DownloadStatus:
    """Validate and return the target status; does not mutate a task."""
    current_status = _coerce_status(current)
    target_status = _coerce_status(target)
    if not can_transition(current_status, target_status):
        raise InvalidTransitionError(
            f"Download status transition is not allowed: "
            f"{current_status.value} -> {target_status.value}"
        )
    return target_status


def allowed_transitions(current: DownloadStatus | str) -> frozenset[DownloadStatus]:
    """Return the set of valid next states for a status."""
    return _ALLOWED_TRANSITIONS[_coerce_status(current)]


def _coerce_status(value: DownloadStatus | str) -> DownloadStatus:
    if isinstance(value, DownloadStatus):
        return value
    try:
        return DownloadStatus(value)
    except ValueError as exc:
        raise ValueError(f"Unknown download status: {value!r}") from exc
