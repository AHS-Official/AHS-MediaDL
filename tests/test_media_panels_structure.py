"""Structural checks for the media panel component boundaries."""

import ast
from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _top_level_classes(relative_path):
    source = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    return {
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }


class TestMediaPanelsStructure(unittest.TestCase):
    def test_playlist_view_components_have_a_dedicated_module(self):
        playlist_classes = {
            "PlaylistItemSkeleton",
            "PlaylistListModel",
            "PlaylistThumbnailCallback",
            "PlaylistItemDelegate",
            "PlaylistListView",
        }
        media_panel_classes = _top_level_classes("gui/components/media_panels.py")
        playlist_widget_classes = _top_level_classes("gui/components/playlist_widgets.py")

        self.assertTrue(playlist_classes.issubset(playlist_widget_classes))
        self.assertTrue(playlist_classes.isdisjoint(media_panel_classes))

    def test_unused_legacy_playlist_row_widget_stays_removed(self):
        playlist_widget_classes = _top_level_classes("gui/components/playlist_widgets.py")
        media_panel_classes = _top_level_classes("gui/components/media_panels.py")

        self.assertNotIn("PlaylistItemRow", playlist_widget_classes)
        self.assertNotIn("PlaylistItemRow", media_panel_classes)

    def test_playlist_panel_keeps_required_qt_imports(self):
        source = (PROJECT_ROOT / "gui/components/media_panels.py").read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
        imported_names = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            and node.module in {"PyQt6.QtWidgets", "PyQt6.QtCore", "PyQt6.QtGui"}
            for alias in node.names
        }

        self.assertTrue(
            {"QListView", "QPoint", "QPainter"}.issubset(imported_names)
        )
