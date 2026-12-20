"""Regression tests for the virtualized playlist model."""

import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QFont, QImage, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QStyleOptionViewItem

    from gui.components.playlist_widgets import PlaylistItemDelegate, PlaylistListModel

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for playlist model tests")
class TestPlaylistListModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_model_keeps_all_entries_selected_by_default(self):
        entries = [
            {"title": f"Video {index}", "url": f"https://example.com/{index}"}
            for index in range(5000)
        ]
        model = PlaylistListModel()

        model.set_entries(entries)

        self.assertEqual(model.rowCount(), 5000)
        self.assertEqual(model.selection_count(), 5000)
        self.assertEqual(len(model.selected_entries()), 5000)
        self.assertIs(model.entry_at(4999), entries[4999])

    def test_set_entries_copies_the_caller_owned_list(self):
        entries = [{"title": "First"}]
        model = PlaylistListModel()

        model.set_entries(entries)
        entries.append({"title": "Added externally"})

        self.assertEqual(model.rowCount(), 1)
        self.assertEqual(model.selected_entries(), [{"title": "First"}])

    def test_toggle_changes_only_the_requested_entry(self):
        entries = [{"title": "First"}, {"title": "Second"}, {"title": "Third"}]
        model = PlaylistListModel()
        model.set_entries(entries)

        model.toggle(1)

        self.assertEqual(model.selection_count(), 2)
        self.assertEqual(model.selected_entries(), [entries[0], entries[2]])
        self.assertEqual(
            model.data(model.index(1, 0), Qt.ItemDataRole.CheckStateRole),
            Qt.CheckState.Unchecked,
        )

    def test_set_data_accepts_integer_check_state_values(self):
        entry = {"title": "First"}
        model = PlaylistListModel()
        model.set_entries([entry])

        changed = model.setData(
            model.index(0, 0),
            Qt.CheckState.Unchecked.value,
            Qt.ItemDataRole.CheckStateRole,
        )

        self.assertTrue(changed)
        self.assertEqual(model.selection_count(), 0)

    def test_select_all_and_deselect_all_include_offscreen_entries(self):
        entries = [{"title": f"Video {index}"} for index in range(1500)]
        model = PlaylistListModel()
        model.set_entries(entries)
        model.set_all_selected(False)

        self.assertEqual(model.selection_count(), 0)
        self.assertEqual(model.selected_entries(), [])

        model.set_all_selected(True)

        self.assertEqual(model.selection_count(), 1500)
        self.assertEqual(len(model.selected_entries()), 1500)

    def test_delegate_paints_rows_with_and_without_thumbnails(self):
        class FakeThemeManager:
            @staticmethod
            def get_actual_theme():
                return "dark"

            @staticmethod
            def get_accent_hex():
                return "#3b82f6"

        panel = SimpleNamespace(
            main_app=SimpleNamespace(theme_manager=FakeThemeManager()),
            _show_playlist_thumbnails=True,
        )
        model = PlaylistListModel()
        model.set_entries([{"title": "Playlist video", "uploader": "Channel", "duration": 125}])
        thumbnail = QPixmap(80, 45)
        thumbnail.fill(Qt.GlobalColor.red)
        model.set_thumbnail(0, thumbnail)

        delegate = PlaylistItemDelegate(panel)
        image = QImage(640, 64, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 640, 64)
        option.font = QFont()
        option.direction = Qt.LayoutDirection.RightToLeft

        try:
            delegate.paint(painter, option, model.index(0, 0))
            thumbnail_pixel = image.pixelColor(480, 20)
            self.assertGreater(thumbnail_pixel.red(), 200)
            self.assertLess(thumbnail_pixel.green(), 100)

            panel._show_playlist_thumbnails = False
            delegate.paint(painter, option, model.index(0, 0))
        finally:
            painter.end()

        self.assertGreater(image.pixelColor(4, 4).alpha(), 0)
