"""Presentation-level helpers for interpreting download-card state."""

from core.downloads.state import DownloadState


def is_download_card_finished(
    download_state: DownloadState | str | None,
    *,
    open_button_visible: bool = False,
    reload_button_visible: bool = False,
    play_button_visible: bool = False,
) -> bool:
    """Return whether a card is terminal, with button visibility as a legacy fallback."""
    try:
        state = DownloadState(download_state) if download_state is not None else None
    except (TypeError, ValueError):
        state = None

    if state is not None:
        return state.is_terminal

    # Preserve compatibility with cards created before a worker state is attached.
    return any((open_button_visible, reload_button_visible, play_button_visible))



def get_download_filter_category(
    download_state: DownloadState | str | None,
    *,
    reload_button_visible: bool = False,
    open_button_visible: bool = False,
    play_button_visible: bool = False,
) -> str:
    """Map a download card to the stable downloads-page filter category.

    Lifecycle enums are authoritative. Button visibility is only a compatibility
    fallback for cards restored from older UI state without a lifecycle value.
    """
    try:
        state = DownloadState(download_state) if download_state is not None else None
    except (TypeError, ValueError):
        state = None

    if state == DownloadState.COMPLETED:
        return "completed"
    if state in {DownloadState.FAILED, DownloadState.CANCELLED} or reload_button_visible:
        return "failed"
    if state is not None:
        return "in_progress"
    if open_button_visible or play_button_visible:
        return "completed"
    return "in_progress"
