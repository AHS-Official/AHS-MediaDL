"""Structural tests for the main-window controller extraction."""

import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAIN_WINDOW_PATH = PROJECT_ROOT / "gui" / "main_window.py"
CONTROLLERS = {
    "WindowTrayController": PROJECT_ROOT / "gui/controllers/window_tray_controller.py",
    "MainWindowAppearanceController": PROJECT_ROOT
    / "gui/controllers/window_appearance_controller.py",
    "GlobalDownloadProgressController": PROJECT_ROOT
    / "gui/controllers/global_download_progress_controller.py",
    "MainWindowShutdownController": PROJECT_ROOT
    / "gui/controllers/main_window_shutdown_controller.py",
}


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _find_class(tree: ast.Module, name: str) -> ast.ClassDef:
    return next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name)


def _find_method(class_node: ast.ClassDef, name: str) -> ast.FunctionDef:
    return next(
        node for node in class_node.body if isinstance(node, ast.FunctionDef) and node.name == name
    )


class TestMainWindowStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main_tree = _parse(MAIN_WINDOW_PATH)
        cls.main_class = _find_class(cls.main_tree, "VideoDownloader")
        cls.controller_trees = {name: _parse(path) for name, path in CONTROLLERS.items()}

    def test_main_window_delegates_tray_actions(self):
        expected = {
            "restore_window": "WindowTrayController",
            "toggle_window_visibility": "WindowTrayController",
            "on_tray_activated": "WindowTrayController",
            "quit_application": "WindowTrayController",
        }
        self._assert_delegates(expected)

    def test_main_window_delegates_appearance_behavior(self):
        expected = {
            "_refresh_nav_icons": "MainWindowAppearanceController",
            "_apply_layout_direction": "MainWindowAppearanceController",
            "_refresh_directional_stylesheet": "MainWindowAppearanceController",
            "apply_appearance": "MainWindowAppearanceController",
        }
        self._assert_delegates(expected)

    def test_main_window_delegates_global_progress_behavior(self):
        expected = {
            "_get_live_active_workers": "GlobalDownloadProgressController",
            "_sync_global_progress_timer": "GlobalDownloadProgressController",
            "_on_global_worker_added": "GlobalDownloadProgressController",
            "_schedule_global_download_state_refresh": "GlobalDownloadProgressController",
            "_on_global_worker_state_changed": "GlobalDownloadProgressController",
            "_on_global_download_activity_changed": "GlobalDownloadProgressController",
            "_flush_global_download_state": "GlobalDownloadProgressController",
            "_on_network_status_changed": "GlobalDownloadProgressController",
            "update_global_progress_ui": "GlobalDownloadProgressController",
        }
        self._assert_delegates(expected)

    def test_queue_autosave_is_debounced_and_periodic(self):
        init_ui = _find_method(self.main_class, "initUI")
        calls = [
            node for node in ast.walk(init_ui)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"setSingleShot", "setInterval"}
        ]
        self.assertTrue(
            any(
                node.func.attr == "setSingleShot"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value is True
                for node in calls
            )
        )
        self.assertTrue(
            any(
                node.func.attr == "setInterval"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == 15000
                for node in calls
            )
        )

    def test_main_window_delegates_shutdown_behavior(self):
        expected = {
            "_has_pending_downloads": "MainWindowShutdownController",
            "_confirm_exit_with_downloads": "MainWindowShutdownController",
            "closeEvent": "MainWindowShutdownController",
            "_begin_graceful_shutdown": "MainWindowShutdownController",
            "_poll_graceful_shutdown": "MainWindowShutdownController",
        }
        self._assert_delegates(expected)

    def test_sidebar_is_fixed_and_uses_two_navigation_group_separators(self):
        init_ui = _find_method(self.main_class, "initUI")
        fixed_width_calls = [
            node
            for node in ast.walk(init_ui)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "setFixedWidth"
            and isinstance(node.func.value, ast.Attribute)
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "self"
            and node.func.value.attr == "sidebar"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == 215
        ]
        self.assertEqual(len(fixed_width_calls), 1)

        separator_calls = [
            node
            for node in ast.walk(init_ui)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "setObjectName"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "SidebarSeparator"
        ]
        self.assertEqual(len(separator_calls), 1)  # One factory creates both instances.
        attributes = {
            node.attr for node in ast.walk(init_ui) if isinstance(node, ast.Attribute)
        }
        self.assertNotIn("btn_menu", attributes)
        self.assertNotIn("sidebar_expanded", attributes)

    def test_init_ui_installs_tray_and_progress_controllers(self):
        init_ui = _find_method(self.main_class, "initUI")
        calls = {
            (node.func.value.id, node.func.attr)
            for node in ast.walk(init_ui)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
        }
        self.assertIn(("WindowTrayController", "setup"), calls)
        self.assertIn(("GlobalDownloadProgressController", "install"), calls)

    def test_controller_classes_own_the_moved_methods(self):
        expected = {
            "WindowTrayController": {
                "setup",
                "retranslate",
                "restore_window",
                "toggle_window_visibility",
                "on_tray_activated",
                "quit_application",
            },
            "MainWindowAppearanceController": {
                "_refresh_nav_icons",
                "_apply_layout_direction",
                "_refresh_directional_stylesheet",
                "apply_appearance",
            },
            "GlobalDownloadProgressController": {
                "install",
                "_get_live_active_workers",
                "_sync_global_progress_timer",
                "_on_global_worker_added",
                "_schedule_global_download_state_refresh",
                "_on_global_worker_state_changed",
                "_on_global_download_activity_changed",
                "_flush_global_download_state",
                "_on_network_status_changed",
                "update_global_progress_ui",
            },
            "MainWindowShutdownController": {
                "_has_pending_downloads",
                "_confirm_exit_with_downloads",
                "closeEvent",
                "_begin_graceful_shutdown",
                "_poll_graceful_shutdown",
            },
        }
        for class_name, expected_methods in expected.items():
            with self.subTest(controller=class_name):
                controller_class = _find_class(self.controller_trees[class_name], class_name)
                actual = {
                    node.name for node in controller_class.body if isinstance(node, ast.FunctionDef)
                }
                self.assertTrue(expected_methods.issubset(actual))

    def _assert_delegates(self, expected):
        for method_name, controller_name in expected.items():
            with self.subTest(method=method_name):
                method = _find_method(self.main_class, method_name)
                calls = [
                    node
                    for node in ast.walk(method)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                ]
                self.assertTrue(
                    any(call.func.value.id == controller_name for call in calls),
                    f"{method_name} should delegate to {controller_name}",
                )


if __name__ == "__main__":
    unittest.main()
