"""Pure helpers for interpreting download-card state."""


def is_download_card_finished(
    status_text: str,
    *,
    open_button_visible: bool = False,
    reload_button_visible: bool = False,
    play_button_visible: bool = False,
) -> bool:
    """Return whether a download card represents a completed or failed item.

    The button-state checks are important because error/cancellation messages
    may have their status symbols removed before being displayed.
    """
    has_terminal_status = "✅" in status_text or "❌" in status_text
    has_terminal_action = any(
        (open_button_visible, reload_button_visible, play_button_visible)
    )
    return has_terminal_status or has_terminal_action
