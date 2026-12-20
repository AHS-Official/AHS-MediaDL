"""Regression tests for SearchResultCard thumbnail/theme updates."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    from gui.components.cards import SearchResultCard

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class FakeThemeManager:
    def is_dark(self):
        return True

    def get_theme_color(self):
        return "#f8fafc"

    def get_accent_hex(self):
        return "#ff5e3a"


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for SearchResultCard tests")
class TestSearchResultCardThumbnail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        app_stub = type("MainAppStub", (), {"theme_manager": FakeThemeManager()})()
        self.card = SearchResultCard(
            title="Thumbnail regression",
            url="https://example.test/video",
            uploader="Example",
            duration_sec=90,
            view_count=100,
            thumbnail_url="https://example.test/thumb.jpg",
            download_callback=lambda *args: None,
            main_app=app_stub,
        )

    def tearDown(self):
        self.card.deleteLater()
        self.app.processEvents()

    def test_theme_update_does_not_replace_loaded_thumbnail_with_placeholder(self):
        image = QImage(160, 90, QImage.Format.Format_ARGB32)
        image.fill(QColor("red"))
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(image.save(buffer, "PNG"))
        image_data = bytes(buffer.data())
        buffer.close()

        self.card.update_thumbnail(image_data)

        self.assertTrue(self.card.has_real_thumbnail)
        self.assertIsNotNone(self.card.thumb_lbl._pixmap)
        self.assertFalse(self.card.thumb_lbl._pixmap.isNull())
        pixmap_size = self.card.thumb_lbl._pixmap.size()
        self.assertLessEqual(pixmap_size.width(), 100)
        self.assertLessEqual(pixmap_size.height(), 56)
        self.assertAlmostEqual(pixmap_size.width() / pixmap_size.height(), 16 / 9, delta=0.02)
        self.assertTrue(self.card.thumb_lbl.spinner.isHidden())


if __name__ == "__main__":
    unittest.main()
