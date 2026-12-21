"""Behavior tests for page navigation and live appearance refreshes."""

import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:
    PYSIDE6_AVAILABLE = False
else:
    from gui.controllers.navigation_controller import NavigationController
    from gui.controllers.window_appearance_controller import MainWindowAppearanceController
    from utils.locales import tr

    PYSIDE6_AVAILABLE = True


class _Button:
    def __init__(self):
        self.checked = False
        self.text = None
        self.icon = None

    def setChecked(self, checked):
        self.checked = checked

    def isChecked(self):
        return self.checked

    def setText(self, text):
        self.text = text

    def setIcon(self, icon):
        self.icon = icon


class _Stack:
    def __init__(self, index=0):
        self.index = index

    def currentIndex(self):
        return self.index

    def setCurrentIndex(self, index):
        self.index = index


class _Label:
    def __init__(self):
        self.text = None

    def setText(self, text):
        self.text = text


class _NavigationWindow:
    def __init__(self):
        self.main_stack = _Stack()
        self.pages_stack = _Stack()
        self.btn_nav_home = _Button()
        self.btn_nav_downloads = _Button()
        self.btn_nav_history = _Button()
        self.btn_nav_settings = _Button()
        self.btn_nav_about = _Button()
        self.open_add_download_dialog = Mock()
        self.page_title_lbl = _Label()
        self.page_history = Mock()
        self._refresh_nav_icons = Mock()


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required to import the UI controllers")
class TestNavigationControllerBehavior(unittest.TestCase):
    def setUp(self):
        self.window = _NavigationWindow()
        self.controller = NavigationController(self.window)

    def test_change_page_selects_downloads_and_updates_navigation_state(self):
        self.controller.change_page(1, animate=False)

        self.assertEqual(self.window.main_stack.currentIndex(), 0)
        self.assertEqual(self.window.pages_stack.currentIndex(), 0)
        self.assertFalse(self.window.btn_nav_home.isChecked())
        self.assertTrue(self.window.btn_nav_downloads.isChecked())
        self.assertFalse(self.window.btn_nav_history.isChecked())
        self.assertFalse(self.window.btn_nav_settings.isChecked())
        self.assertEqual(self.window.page_title_lbl.text, tr("nav_downloads"))
        self.window._refresh_nav_icons.assert_called_once_with()
        self.window.page_history.load_history_ui.assert_not_called()

    def test_change_page_loads_history_only_when_history_is_selected(self):
        self.controller.change_page(2, animate=False)

        self.assertEqual(self.window.pages_stack.currentIndex(), 1)
        self.assertTrue(self.window.btn_nav_history.isChecked())
        self.assertEqual(self.window.page_title_lbl.text, tr("nav_history"))
        self.window.page_history.load_history_ui.assert_called_once_with()

    def test_settings_navigation_keeps_settings_inside_the_main_window_stack(self):
        self.window.pages_stack.setCurrentIndex(1)

        self.controller.change_page(3, animate=False)

        self.assertEqual(self.window.main_stack.currentIndex(), 0)
        self.assertEqual(self.window.pages_stack.currentIndex(), 2)
        self.assertTrue(self.window.btn_nav_settings.isChecked())
        self.assertFalse(self.window.btn_nav_downloads.isChecked())
        self.assertFalse(self.window.btn_nav_history.isChecked())
        self.window._refresh_nav_icons.assert_called_once_with()
        self.window.page_history.load_history_ui.assert_not_called()

    def test_former_search_route_opens_the_add_download_dialog(self):
        self.window.pages_stack.setCurrentIndex(0)

        self.controller.change_page(0, animate=False)

        self.window.open_add_download_dialog.assert_called_once_with()
        self.assertEqual(self.window.pages_stack.currentIndex(), 0)
        self.window._refresh_nav_icons.assert_not_called()


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required to import the UI controllers")
class TestMainWindowAppearanceControllerBehavior(unittest.TestCase):
    def test_active_navigation_icon_uses_accent_and_inactive_icons_use_theme_color(self):
        buttons = [_Button(), _Button(), _Button(), _Button(), _Button()]
        buttons[1].setChecked(True)
        window = Mock()
        window.theme_manager.get_theme_color.return_value = "#e2e8f0"
        window.theme_manager.get_accent_hex.return_value = "#f97316"
        (
            window.btn_nav_home,
            window.btn_nav_downloads,
            window.btn_nav_history,
            window.btn_nav_settings,
            window.btn_nav_about,
        ) = buttons

        with patch(
            "gui.controllers.window_appearance_controller.get_colored_icon",
            side_effect=lambda path, color: (path, color),
        ) as make_icon:
            MainWindowAppearanceController._refresh_nav_icons(window)

        self.assertEqual(
            [button.icon for button in buttons],
            [
                ("assets/icons/plus.svg", "#ffffff"),
                ("assets/icons/download.svg", "#f97316"),
                ("assets/icons/history.svg", "#e2e8f0"),
                ("assets/icons/settings.svg", "#e2e8f0"),
                ("assets/icons/info.svg", "#e2e8f0"),
            ],
        )
        self.assertEqual(make_icon.call_count, 5)

    def test_top_header_divider_tracks_the_selected_accent_in_both_themes(self):
        for is_dark, expected_opacity in ((True, "0.22"), (False, "0.28")):
            with self.subTest(is_dark=is_dark):
                window = Mock()
                header = Mock()
                window.top_header_bar = header
                window.theme_manager.get_accent_hex.return_value = "#f97316"
                window.theme_manager.is_dark.return_value = is_dark

                MainWindowAppearanceController._refresh_top_header_style(window)

                stylesheet = header.setStyleSheet.call_args.args[0]
                self.assertIn("rgba(249, 115, 22,", stylesheet)
                self.assertIn(expected_opacity, stylesheet)

    def test_directional_stylesheet_uses_current_font_preferences(self):
        window = Mock()
        window.settings_manager.get.side_effect = lambda key, default=None: {
            "font_family": "Noto Sans Arabic",
            "font_size": 13,
        }.get(key, default)
        window.theme_manager.get_style.return_value = "QWidget { text-align: right; }"

        MainWindowAppearanceController._refresh_directional_stylesheet(window, True)

        window.theme_manager.get_style.assert_called_once_with("Noto Sans Arabic", 13, is_rtl=True)
        window.setStyleSheet.assert_called_once_with("QWidget { text-align: right; }")

    def test_directional_stylesheet_failure_does_not_escape_to_language_switch(self):
        window = Mock()
        window.settings_manager.get.side_effect = lambda key, default=None: default
        window.theme_manager.get_style.side_effect = RuntimeError("invalid theme preferences")

        with patch("gui.controllers.window_appearance_controller.logger.warning") as warning:
            MainWindowAppearanceController._refresh_directional_stylesheet(window, False)

        warning.assert_called_once()
        window.setStyleSheet.assert_not_called()


if __name__ == "__main__":
    unittest.main()
