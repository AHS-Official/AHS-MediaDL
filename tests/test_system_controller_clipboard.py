"""Tests for clipboard URL handling in the system controller."""

from unittest.mock import Mock, patch

from gui.controllers.system_controller import SystemController


def _make_controller(clipboard_text):
    main_window = Mock()
    main_window.settings_manager.get.return_value = True
    main_window.last_monitored_url = ""

    clipboard = Mock()
    clipboard.text.return_value = clipboard_text

    controller = SystemController(main_window)
    return controller, main_window, clipboard


def test_dl_prefix_normalizes_bare_non_youtube_host():
    controller, main_window, clipboard = _make_controller(
        "dl:vimeo.com/video/123"
    )

    with patch("gui.controllers.system_controller.QApplication") as application:
        application.clipboard.return_value = clipboard
        controller.on_clipboard_changed()

    main_window.restore_window.assert_called_once_with()
    main_window.open_add_download_dialog.assert_called_once_with(
        initial_url="https://vimeo.com/video/123"
    )


def test_dl_prefix_is_case_insensitive():
    controller, main_window, clipboard = _make_controller(
        "DL: vimeo.com/video/123"
    )

    with patch("gui.controllers.system_controller.QApplication") as application:
        application.clipboard.return_value = clipboard
        controller.on_clipboard_changed()

    main_window.open_add_download_dialog.assert_called_once_with(
        initial_url="https://vimeo.com/video/123"
    )


def test_invalid_dl_prefix_does_not_open_download_dialog():
    controller, main_window, clipboard = _make_controller(
        "dl:javascript:alert(1)"
    )

    with patch("gui.controllers.system_controller.QApplication") as application:
        application.clipboard.return_value = clipboard
        controller.on_clipboard_changed()

    main_window.restore_window.assert_not_called()
    main_window.open_add_download_dialog.assert_not_called()
    assert main_window.last_monitored_url == ""
