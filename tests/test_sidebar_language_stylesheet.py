"""Regression tests for direction-dependent sidebar styling on language changes."""

import unittest
from unittest.mock import MagicMock

try:
    from gui.main_window import VideoDownloader

    PYSIDE6_AVAILABLE = True
except ImportError:
    VideoDownloader = None
    PYSIDE6_AVAILABLE = False


if PYSIDE6_AVAILABLE:

    class _Settings:
        def get(self, key, default=None):
            values = {
                "theme": "dark",
                "font_family": "System Default",
                "font_size": 12,
            }
            return values.get(key, default)

    class _StyleHarness:
        _refresh_directional_stylesheet = VideoDownloader._refresh_directional_stylesheet

        def __init__(self):
            self.settings_manager = _Settings()
            self.theme_manager = MagicMock()
            self.theme_manager.get_style.return_value = ""
            self.applied_stylesheet = None

        def setStyleSheet(self, stylesheet):
            self.applied_stylesheet = stylesheet

    class _Button:
        def __init__(self):
            self.text = None
            self.tooltip = None

        def setText(self, text):
            self.text = text

        def setToolTip(self, text):
            self.tooltip = text

    class _LanguageHarness:
        retranslate_app = VideoDownloader.retranslate_app

        def __init__(self, language):
            self.settings_manager = _Settings()
            self.settings_manager.get = lambda key, default=None: (
                language if key == "language" else default
            )
            self._apply_layout_direction = MagicMock()
            self._refresh_directional_stylesheet = MagicMock()
            self.sidebar_expanded = True
            self.btn_nav_home = _Button()
            self.btn_nav_downloads = _Button()
            self.btn_nav_history = _Button()
            self.btn_nav_settings = _Button()
            self.btn_nav_about = _Button()
            self.action_restore = None
            self.action_exit = None
            self.page_search = None
            self.page_downloads = None
            self.page_history = None
            self.page_settings = None
            self.page_onboarding = None


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for sidebar stylesheet tests")
class TestSidebarLanguageStylesheet(unittest.TestCase):
    def test_refresh_builds_rtl_stylesheet_using_current_preferences(self):
        harness = _StyleHarness()
        harness.theme_manager.get_style.return_value = (
            "QWidget#Sidebar QPushButton { text-align: right; }"
        )
        harness._refresh_directional_stylesheet(True)

        harness.theme_manager.get_style.assert_called_once_with("System Default", 12, is_rtl=True)
        self.assertIn("text-align: right", harness.applied_stylesheet)

    def test_refresh_builds_ltr_stylesheet_when_language_is_not_arabic(self):
        harness = _StyleHarness()
        harness.theme_manager.get_style.return_value = (
            "QWidget#Sidebar QPushButton { text-align: left; }"
        )
        harness._refresh_directional_stylesheet(False)

        harness.theme_manager.get_style.assert_called_once_with("System Default", 12, is_rtl=False)
        self.assertIn("text-align: left", harness.applied_stylesheet)

    def test_retranslate_refreshes_directional_stylesheet_for_arabic_and_english(self):
        for language, expected_rtl in (("ar", True), ("en", False)):
            with self.subTest(language=language):
                harness = _LanguageHarness(language)
                harness.retranslate_app()
                harness._apply_layout_direction.assert_called_once_with(expected_rtl)
                harness._refresh_directional_stylesheet.assert_called_once_with(expected_rtl)


if __name__ == "__main__":
    unittest.main()
