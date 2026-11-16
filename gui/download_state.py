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
