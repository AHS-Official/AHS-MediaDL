"""Regression tests for RTL sidebar controls and live empty-state accent updates."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QWidget

    from gui.components.buttons import SidebarNavButton
    from gui.components.common import EmptyStateWidget
    from gui.main_window import VideoDownloader
    from utils.theme import ACCENTS

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


if PYSIDE6_AVAILABLE:

    class FakeThemeManager:
        def __init__(self, accent_name="orange"):
            self.accent_name = accent_name

        def is_dark(self):
            return True

        def get_theme_color(self):
            return "#f8fafc"

        def get_accent_palette(self):
            return ACCENTS[self.accent_name]

        def get_accent_hex(self):
            return self.get_accent_palette()["accent_hex"]

    class SidebarDirectionHarness(QWidget):
        _apply_layout_direction = VideoDownloader._apply_layout_direction

        def __init__(self):
            super().__init__()
            self.main_app_widget = QWidget(self)
            self.sidebar = QWidget(self.main_app_widget)
            self.btn_nav_home = SidebarNavButton(self.sidebar)
            self.btn_nav_downloads = SidebarNavButton(self.sidebar)
            self.btn_nav_history = SidebarNavButton(self.sidebar)
            self.btn_nav_settings = SidebarNavButton(self.sidebar)
            self.btn_nav_about = SidebarNavButton(self.sidebar)


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for UI direction/accent tests")
class TestSidebarRtlAndAccent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_sidebar_widgets_follow_language_direction(self):
        window = SidebarDirectionHarness()
        self.addCleanup(window.deleteLater)

        window._apply_layout_direction(True)
        rtl = Qt.LayoutDirection.RightToLeft
        for widget in (
            window.main_app_widget,
            window.sidebar,
            window.btn_nav_home,
            window.btn_nav_downloads,
            window.btn_nav_history,
            window.btn_nav_settings,
            window.btn_nav_about,
        ):
            self.assertEqual(widget.layoutDirection(), rtl)

        window._apply_layout_direction(False)
        ltr = Qt.LayoutDirection.LeftToRight
        for widget in (
            window.main_app_widget,
            window.sidebar,
            window.btn_nav_home,
            window.btn_nav_downloads,
            window.btn_nav_history,
            window.btn_nav_settings,
            window.btn_nav_about,
        ):
            self.assertEqual(widget.layoutDirection(), ltr)

    def test_sidebar_button_content_is_anchored_to_language_edge(self):
        button = SidebarNavButton()
        self.addCleanup(button.deleteLater)
        button.resize(260, 42)
        button.setText("التنزيلات")
        button.setIcon(QIcon("assets/icons/download.svg"))
        button.setIconSize(QSize(20, 20))

        rtl = Qt.LayoutDirection.RightToLeft
        button.setLayoutDirection(rtl)
        contents = button._contents_rect()
        icon_rect, text_rect = button._content_geometry(contents)
        self.assertEqual(contents.left(), SidebarNavButton.CONTENT_PADDING)
        self.assertEqual(contents.right(), button.width() - SidebarNavButton.CONTENT_PADDING - 1)
        self.assertEqual(icon_rect.right(), contents.right())
        self.assertEqual(text_rect.right(), icon_rect.left() - SidebarNavButton.CONTENT_GAP - 1)

        # The painted glyph run must end immediately before the icon gap.
        # Using a numeric draw origin avoids platform-dependent RTL alignment
        # flag mirroring in QPainter.drawText(rect, flags, text).
        x, _baseline, shown_text = button._text_draw_position(
            text_rect, button.text(), button.fontMetrics(), True
        )
        self.assertEqual(
            x + button.fontMetrics().horizontalAdvance(shown_text) - 1,
            text_rect.right(),
        )

        button.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        contents = button._contents_rect()
        icon_rect, text_rect = button._content_geometry(contents)
        self.assertEqual(icon_rect.left(), contents.left())
        self.assertEqual(text_rect.left(), icon_rect.right() + SidebarNavButton.CONTENT_GAP + 1)
        x, _baseline, shown_text = button._text_draw_position(
            text_rect, button.text(), button.fontMetrics(), False
        )
        self.assertEqual(x, text_rect.left())

    def test_collapsed_sidebar_button_centers_its_icon(self):
        button = SidebarNavButton()
        self.addCleanup(button.deleteLater)
        button.resize(60, 42)
        button.setIcon(QIcon("assets/icons/download.svg"))
        button.setIconSize(QSize(20, 20))
        button.setText("")

        contents = button._contents_rect()
        icon_rect, text_rect = button._content_geometry(contents)
        self.assertEqual(icon_rect.center(), contents.center())
        self.assertFalse(text_rect.isValid())

    def test_empty_state_action_button_refreshes_accent_without_recreation(self):
        theme_manager = FakeThemeManager("orange")
        widget = EmptyStateWidget(
            "assets/icons/download.svg",
            "No active downloads",
            "Downloads will appear here.",
            theme_manager=theme_manager,
        )
        self.addCleanup(widget.deleteLater)

        widget.set_action("Start a New Download", lambda: None)
        button = widget._action_btn
        self.assertIn(ACCENTS["orange"]["accent"], button.styleSheet())

        theme_manager.accent_name = "blue"
        widget.update_accent_color()

        self.assertIs(widget._action_btn, button)
        self.assertIn(ACCENTS["blue"]["accent"], button.styleSheet())
        self.assertIn(ACCENTS["blue"]["accent_hover"], button.styleSheet())
        self.assertIn(ACCENTS["blue"]["accent_pressed"], button.styleSheet())
        self.assertNotIn(ACCENTS["orange"]["accent"], button.styleSheet())


if __name__ == "__main__":
    unittest.main()
