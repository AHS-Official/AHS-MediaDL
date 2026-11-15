"""Typed download states and pure helpers for download-card behavior."""

from enum import Enum


class DownloadState(str, Enum):
    """Lifecycle state independent from the text shown in the UI."""

    QUEUED = "queued"
    INSPECTING = "inspecting"
    STARTING = "starting"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    RETRYING = "retrying"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in {
            DownloadState.COMPLETED,
            DownloadState.FAILED,
            DownloadState.CANCELLED,
        }


def is_download_card_finished(
    download_state: DownloadState | str | None,
    *,
    open_button_visible: bool = False,
    reload_button_visible: bool = False,
    play_button_visible: bool = False,
) -> bool:
    """Return whether a card is terminal, with button visibility as fallback."""
    try:
        state = DownloadState(download_state) if download_state is not None else None
    except (TypeError, ValueError):
        state = None

    if state is not None:
        return state.is_terminal

    # Keep compatibility with cards created before a worker state is attached.
    return any((open_button_visible, reload_button_visible, play_button_visible))
