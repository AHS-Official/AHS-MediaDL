"""Structural checks for the media preview panel modules."""

import ast
from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _module_tree(relative_path):
    source = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")
    return ast.parse(source)


def _top_level_classes(relative_path):
    tree = _module_tree(relative_path)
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

    def test_each_media_panel_has_a_dedicated_module(self):
        self.assertEqual(
            _top_level_classes("gui/components/single_video_panel.py"),
            {"SingleVideoPanel"},
        )
        self.assertEqual(
            _top_level_classes("gui/components/playlist_panel.py"),
            {"PlaylistPanel"},
        )

    def test_media_panels_inherit_format_preferences_behavior(self):
        for relative_path, class_name in (
            ("gui/components/single_video_panel.py", "SingleVideoPanel"),
            ("gui/components/playlist_panel.py", "PlaylistPanel"),
        ):
            tree = _module_tree(relative_path)
            panel_class = next(
                node
                for node in tree.body
                if isinstance(node, ast.ClassDef) and node.name == class_name
            )
            base_names = {
                base.id for base in panel_class.bases if isinstance(base, ast.Name)
            }
            self.assertIn(
                "FormatPreferencesMixin",
                base_names,
                f"{class_name} must inherit the format preference callbacks it uses.",
            )

    def test_media_panels_remains_a_compatibility_facade(self):
        tree = _module_tree("gui/components/media_panels.py")
        self.assertFalse(
            any(isinstance(node, ast.ClassDef) for node in tree.body),
            "Panel implementations must stay in their dedicated modules.",
        )
        imported_names = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        self.assertEqual(
            imported_names,
            {"SingleVideoPanel", "PlaylistPanel", "PLAYLIST_FORMATS"},
        )

    def test_legacy_exports_are_declared(self):
        tree = _module_tree("gui/components/media_panels.py")
        all_assignment = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "__all__"
                for target in node.targets
            )
        )
        self.assertEqual(
            set(ast.literal_eval(all_assignment.value)),
            {"SingleVideoPanel", "PlaylistPanel", "PLAYLIST_FORMATS"},
        )

    def test_playlist_panel_keeps_required_qt_imports(self):
        tree = _module_tree("gui/components/playlist_panel.py")
        imported_names = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            and node.module in {"PyQt6.QtWidgets", "PyQt6.QtCore", "PyQt6.QtGui"}
            for alias in node.names
        }
        self.assertTrue(
            {"QListView", "QPoint", "QPainter", "QRect"}.issubset(imported_names)
        )

    def test_format_preferences_have_a_dedicated_module(self):
        self.assertEqual(
            _top_level_classes("gui/components/format_preferences.py"),
            {"FormatPreferencesMixin"},
        )
        self.assertNotIn(
            "FormatPreferencesMixin",
            _top_level_classes("gui/components/common.py"),
        )

    def test_implementation_modules_do_not_import_the_compatibility_facade(self):
        for relative_path in (
            "gui/components/single_video_panel.py",
            "gui/components/playlist_panel.py",
        ):
            source = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")
            self.assertNotIn(
                "gui.components.media_panels",
                source,
                f"{relative_path} must not import the facade and create a cycle.",
            )


if __name__ == "__main__":
    unittest.main()
