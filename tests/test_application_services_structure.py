"""Structural tests for the application's dependency composition root."""

import ast
import unittest
from pathlib import Path
from unittest.mock import Mock

from app.application_services import ApplicationServices

ROOT = Path(__file__).resolve().parents[1]


def parse(relative_path: str) -> ast.Module:
    path = ROOT / relative_path
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def calls_in(tree: ast.AST) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


class TestApplicationServicesStructure(unittest.TestCase):
    def test_application_services_container_owns_shared_managers(self):
        tree = parse("app/application_services.py")
        classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
        self.assertIn("ApplicationServices", classes)

        fields = {
            node.target.id
            for node in classes["ApplicationServices"].body
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
        }
        self.assertEqual(
            fields,
            {
                "settings_manager",
                "theme_manager",
                "network_manager",
                "network_tracker",
                "history_manager",
                "notification_manager",
                "download_manager",
            },
        )

    def test_bootstrap_dependencies_are_created_by_the_composition_module(self):
        tree = parse("app/application_services.py")
        factory = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "create_bootstrap_services"
        )
        called_names = {
            node.func.id for node in calls_in(factory) if isinstance(node.func, ast.Name)
        }
        self.assertTrue({"SettingsManager", "ThemeManager"}.issubset(called_names))

    def test_shared_managers_are_created_in_one_factory(self):
        tree = parse("app/application_services.py")
        factory = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "create_application_services"
        )
        called_names = {
            node.func.id for node in calls_in(factory) if isinstance(node.func, ast.Name)
        }
        self.assertTrue(
            {
                "NetworkManager",
                "NetworkTracker",
                "HistoryManager",
                "NotificationManager",
                "DownloadManager",
            }.issubset(called_names)
        )

    def test_attach_to_assigns_qt_service_ownership_once(self):
        services = [Mock(), Mock(), Mock(), Mock()]
        context = ApplicationServices(
            settings_manager=services[0],
            theme_manager=object(),
            network_manager=services[1],
            network_tracker=services[2],
            history_manager=object(),
            notification_manager=object(),
            download_manager=services[3],
        )
        parent = object()

        for service in services:
            service.parent.return_value = None

        context.attach_to(parent)

        for service in services:
            service.setParent.assert_called_once_with(parent)

    def test_bootstrap_reuses_the_same_settings_instance(self):
        tree = parse("app/bootstrap.py")
        run_mode = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "run_main_app_mode"
        )
        calls = calls_in(run_mode)
        qt_init = next(
            node
            for node in calls
            if isinstance(node.func, ast.Name) and node.func.id == "init_qt_app"
        )
        self.assertTrue(
            qt_init.args
            and isinstance(qt_init.args[0], ast.Name)
            and qt_init.args[0].id == "settings_manager"
        )
        factory_call = next(
            node
            for node in calls
            if isinstance(node.func, ast.Name) and node.func.id == "create_application_services"
        )
        self.assertIsInstance(factory_call.args[0], ast.Name)
        self.assertEqual(factory_call.args[0].id, "settings_manager")

    def test_main_window_consumes_services_without_constructing_managers(self):
        tree = parse("gui/main_window.py")
        main_class = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "VideoDownloader"
        )
        initializer = next(
            node
            for node in main_class.body
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        forbidden = {
            "SettingsManager",
            "ThemeManager",
            "NetworkManager",
            "NetworkTracker",
            "HistoryManager",
            "NotificationManager",
            "DownloadManager",
        }
        constructed = {
            node.func.id for node in calls_in(initializer) if isinstance(node.func, ast.Name)
        }
        self.assertFalse(forbidden & constructed)
        assigned = {
            node.targets[0].attr
            for node in initializer.body
            if isinstance(node, ast.Assign)
            and node.targets
            and isinstance(node.targets[0], ast.Attribute)
            and isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "application_services"
        }
        self.assertTrue(
            {
                "settings_manager",
                "theme_manager",
                "network_manager",
                "network_tracker",
                "history_manager",
                "notification_manager",
                "download_manager",
            }.issubset(assigned)
        )

    def test_network_tracker_consumers_use_injected_instance(self):
        for relative_path in (
            "gui/controllers/global_download_progress_controller.py",
            "gui/controllers/main_window_shutdown_controller.py",
            "gui/components/dialogs/popups.py",
        ):
            tree = parse(relative_path)
            imports = {
                node.module
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module
            }
            self.assertNotIn("managers.network_manager", imports)


if __name__ == "__main__":
    unittest.main()
