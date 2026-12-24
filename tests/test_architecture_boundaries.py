"""Guard the intended boundaries between application, GUI, services and utilities."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


class TestArchitectureBoundaries(unittest.TestCase):
    def test_download_creation_is_owned_by_gui_controller(self):
        self.assertTrue((ROOT / "gui/controllers/download_controller.py").is_file())
        self.assertFalse((ROOT / "utils/download_factory.py").exists())
        controller_imports = imported_modules(ROOT / "gui/controllers/download_controller.py")
        self.assertNotIn("utils.download_factory", controller_imports)

    def test_platform_integration_is_independent_from_ui_and_managers(self):
        modules = imported_modules(ROOT / "services/platform_integration.py")
        self.assertFalse(any(name == "gui" or name.startswith("gui.") for name in modules))
        self.assertFalse(
            any(name == "managers" or name.startswith("managers.") for name in modules)
        )
        self.assertFalse(any(name.startswith("PySide6") for name in modules))

    def test_managers_do_not_import_gui_modules(self):
        for path in (ROOT / "managers").glob("*.py"):
            modules = imported_modules(path)
            self.assertFalse(
                any(name == "gui" or name.startswith("gui.") for name in modules),
                f"{path.relative_to(ROOT)} imports the GUI layer",
            )

    def test_application_bootstrap_is_not_a_utility(self):
        self.assertTrue((ROOT / "app/bootstrap.py").is_file())
        self.assertFalse((ROOT / "utils/single_instance.py").exists())
        self.assertIn("services.platform_integration", imported_modules(ROOT / "app/bootstrap.py"))
        self.assertIn("app.bootstrap", imported_modules(ROOT / "main.py"))

    def test_utils_do_not_import_gui_modules(self):
        for path in (ROOT / "utils").rglob("*.py"):
            modules = imported_modules(path)
            self.assertFalse(
                any(name == "gui" or name.startswith("gui.") for name in modules),
                f"{path.relative_to(ROOT)} imports the GUI layer",
            )

    def test_old_system_manager_module_is_removed(self):
        self.assertTrue((ROOT / "gui/controllers/system_controller.py").is_file())
        self.assertFalse((ROOT / "managers/system_manager.py").exists())

    def test_binary_management_is_a_qt_free_service(self):
        service_path = ROOT / "services/binary_manager.py"
        worker_path = ROOT / "gui/workers/binary_downloader.py"

        self.assertTrue(service_path.is_file())
        self.assertTrue(worker_path.is_file())
        self.assertFalse((ROOT / "managers/binary_manager.py").exists())

        service_imports = imported_modules(service_path)
        self.assertFalse(
            any(name == "PySide6" or name.startswith("PySide6.") for name in service_imports)
        )
        self.assertNotIn("gui.workers.binary_downloader", service_imports)

        worker_imports = imported_modules(worker_path)
        self.assertIn("PySide6.QtCore", worker_imports)
        self.assertIn("services.binary_manager", worker_imports)

    def test_services_do_not_import_core_modules(self):
        for path in (ROOT / "services").rglob("*.py"):
            modules = imported_modules(path)
            self.assertFalse(
                any(name == "core" or name.startswith("core.") for name in modules),
                f"{path.relative_to(ROOT)} imports the Core layer",
            )

    def test_binary_manager_imports_use_service_layer(self):
        for layer in (ROOT / "core", ROOT / "services", ROOT / "app"):
            for path in layer.rglob("*.py"):
                modules = imported_modules(path)
                self.assertNotIn(
                    "managers.binary_manager",
                    modules,
                    f"{path.relative_to(ROOT)} uses the old binary manager path",
                )

    def test_network_tracker_uses_an_injected_settings_provider(self):
        path = ROOT / "managers/network_manager.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        modules = imported_modules(path)
        self.assertNotIn("managers.settings_manager", modules)
        self.assertIn("utils.settings_protocol", modules)

        tracker = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "NetworkTracker"
        )
        initializer = next(
            node
            for node in tracker.body
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        self.assertEqual(initializer.args.args[1].arg, "settings")

    def test_shared_managers_are_not_singletons(self):
        for relative_path, class_name in (
            ("managers/settings_manager.py", "SettingsManager"),
            ("managers/network_manager.py", "NetworkTracker"),
        ):
            tree = ast.parse((ROOT / relative_path).read_text(encoding="utf-8"))
            manager = next(
                node
                for node in tree.body
                if isinstance(node, ast.ClassDef) and node.name == class_name
            )
            members = {node.name for node in manager.body if isinstance(node, ast.FunctionDef)}
            class_attributes = {
                node.targets[0].id
                for node in manager.body
                if isinstance(node, ast.Assign)
                and node.targets
                and isinstance(node.targets[0], ast.Name)
            }
            self.assertNotIn("__new__", members, relative_path)
            self.assertNotIn("_instance", class_attributes, relative_path)
            self.assertNotIn("_initialized", class_attributes, relative_path)

    def test_application_services_is_the_manager_composition_root(self):
        path = ROOT / "app/application_services.py"
        self.assertTrue(path.is_file())
        modules = imported_modules(path)
        self.assertFalse(any(name.startswith("gui.pages") for name in modules))
        self.assertNotIn("managers.settings_manager", imported_modules(ROOT / "app/bootstrap.py"))
        self.assertNotIn("managers.theme_manager", imported_modules(ROOT / "app/bootstrap.py"))

        for relative_path in (
            "gui/controllers/global_download_progress_controller.py",
            "gui/controllers/main_window_shutdown_controller.py",
            "gui/components/dialogs/popups.py",
        ):
            self.assertNotIn(
                "managers.network_manager",
                imported_modules(ROOT / relative_path),
                f"{relative_path} should use the injected NetworkTracker",
            )

    def test_shared_manager_construction_is_confined_to_application_services(self):
        manager_names = {
            "SettingsManager",
            "ThemeManager",
            "RuntimeThemeManager",
            "NetworkManager",
            "NetworkTracker",
            "HistoryManager",
            "NotificationManager",
            "DownloadManager",
        }
        for layer in ("app", "core", "gui", "managers", "services", "utils"):
            for path in (ROOT / layer).rglob("*.py"):
                if path == ROOT / "app/application_services.py":
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                constructed = {
                    node.func.id
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                }
                self.assertFalse(
                    manager_names & constructed,
                    f"{path.relative_to(ROOT)} constructs shared managers outside the composition root",
                )

    def test_theme_manager_owns_settings_backed_theme_state(self):
        manager_imports = imported_modules(ROOT / "managers/theme_manager.py")
        self.assertIn("utils.settings_protocol", manager_imports)
        self.assertNotIn("managers.settings_manager", manager_imports)

        for relative_path in ("utils/theme.py", "utils/platform.py", "utils/formatting.py"):
            modules = imported_modules(ROOT / relative_path)
            self.assertNotIn(
                "managers.settings_manager",
                modules,
                f"{relative_path} must not create settings dependencies",
            )

        theme_source = (ROOT / "utils/theme.py").read_text(encoding="utf-8")
        self.assertNotIn("def load_accent_theme", theme_source)
        self.assertNotIn("def get_accent_hex", theme_source)
        platform_source = (ROOT / "utils/platform.py").read_text(encoding="utf-8")
        self.assertNotIn("def is_dark_theme", platform_source)
        self.assertNotIn("def get_current_theme_color", platform_source)
        self.assertFalse((ROOT / "utils/helpers.py").exists())

        self.assertNotIn(
            "get_current_theme_color",
            (ROOT / "gui/pages/onboarding_page.py").read_text(encoding="utf-8"),
        )
        self.assertNotIn(
            "is_dark_theme",
            (ROOT / "gui/pages/downloads_page.py").read_text(encoding="utf-8"),
        )

    def test_ui_consumers_receive_settings_instead_of_importing_the_manager(self):
        paths = (
            ROOT / "gui/components/buttons.py",
            ROOT / "gui/components/dialogs/popups.py",
            ROOT / "gui/components/dialogs/add_download_dialog.py",
            ROOT / "gui/components/dialogs/advanced_download_dialogs.py",
        )
        for path in paths:
            self.assertNotIn(
                "managers.settings_manager",
                imported_modules(path),
                f"{path.relative_to(ROOT)} creates settings dependencies directly",
            )

    def test_navigation_controller_lives_in_gui_layer(self):
        controller_path = ROOT / "gui/controllers/navigation_controller.py"
        self.assertTrue(controller_path.is_file())
        self.assertFalse((ROOT / "managers/ui_manager.py").exists())
        controller_imports = imported_modules(controller_path)
        self.assertFalse(
            any(name == "managers" or name.startswith("managers.") for name in controller_imports)
        )
        source = controller_path.read_text(encoding="utf-8")
        self.assertIn("class NavigationController", source)

    def test_download_manager_does_not_manage_download_cards(self):
        manager_path = ROOT / "managers/download_manager.py"
        source = manager_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(manager_path))
        manager = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "DownloadManager"
        )
        method_names = {node.name for node in manager.body if isinstance(node, ast.FunctionDef)}
        self.assertIn("restart_download", method_names)
        self.assertNotIn("reload_download", method_names)
        self.assertNotIn("utils.locales", imported_modules(manager_path))
        self.assertFalse(
            any(name == "gui" or name.startswith("gui.") for name in imported_modules(manager_path))
        )
        self.assertNotIn(
            "card", {node.id for node in ast.walk(manager) if isinstance(node, ast.Name)}
        )

    def test_core_and_services_are_qt_free(self):
        for layer in ("core", "services"):
            for path in (ROOT / layer).rglob("*.py"):
                modules = imported_modules(path)
                self.assertFalse(
                    any(name == "PySide6" or name.startswith("PySide6.") for name in modules),
                    f"{path.relative_to(ROOT)} imports Qt directly",
                )

    def test_qt_workers_are_owned_by_gui_workers_layer(self):
        download_worker = ROOT / "gui/workers/download_worker.py"
        thumbnail_worker = ROOT / "gui/workers/thumbnail_worker.py"
        ytdlp_workers = ROOT / "gui/workers/yt_dlp_workers.py"
        self.assertTrue(download_worker.is_file())
        self.assertTrue(thumbnail_worker.is_file())
        self.assertTrue(ytdlp_workers.is_file())
        self.assertFalse((ROOT / "core/downloader.py").exists())

        thumbnail_source = thumbnail_worker.read_text(encoding="utf-8")
        self.assertIn("class ThumbnailRunnable", thumbnail_source)
        self.assertIn("class ThumbnailRunnableSignals", thumbnail_source)

        worker_source = ytdlp_workers.read_text(encoding="utf-8")
        self.assertNotIn("class ThumbnailRunnable", worker_source)
        for class_name in ("SingleInspectRunnable", "InspectWorker"):
            self.assertIn(f"class {class_name}", worker_source)

        for path in (ROOT / "core").rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("class DownloadWorker", source)
        service_source = (ROOT / "services/yt_dlp_service.py").read_text(encoding="utf-8")
        for class_name in (
            "ThumbnailRunnable",
            "SingleInspectRunnable",
            "InspectWorker",
        ):
            self.assertNotIn(f"class {class_name}", service_source)

    def test_download_manager_uses_an_injected_worker_factory(self):
        path = ROOT / "managers/download_manager.py"
        source = path.read_text(encoding="utf-8")
        modules = imported_modules(path)
        self.assertNotIn("core.downloader", modules)
        self.assertNotIn("gui.workers.download_worker", modules)
        tree = ast.parse(source, filename=str(path))
        manager = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "DownloadManager"
        )
        initializer = next(
            node
            for node in manager.body
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        self.assertIn("worker_factory", {arg.arg for arg in initializer.args.kwonlyargs})
        self.assertIn("self.worker_factory(", source)

    def test_qt_free_core_and_services_can_be_imported_without_workers(self):
        # Importing service functions must not require PySide6. This is deliberately
        # a runtime check in addition to the AST boundary checks above.
        from core import ffmpeg_handler
        from services import yt_dlp_service

        self.assertTrue(callable(yt_dlp_service.run_ytdlp_json))
        self.assertTrue(callable(yt_dlp_service.run_ytdlp_json_stream))
        self.assertTrue(callable(ffmpeg_handler.get_ffmpeg_path))

    def test_application_injects_the_download_worker_factory(self):
        composition_source = (ROOT / "app/application_services.py").read_text(encoding="utf-8")
        self.assertIn("from gui.workers.download_worker import DownloadWorker", composition_source)
        self.assertIn("worker_factory=DownloadWorker", composition_source)

        controller_source = (ROOT / "gui/controllers/download_controller.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("from gui.workers.download_worker import DownloadWorker", controller_source)


if __name__ == "__main__":
    unittest.main()
