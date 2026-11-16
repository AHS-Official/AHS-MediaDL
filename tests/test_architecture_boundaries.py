"""Guard the intended boundaries between application, GUI, services and utilities."""

import ast
from pathlib import Path
import unittest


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
        self.assertFalse(any(name == "managers" or name.startswith("managers.") for name in modules))
        self.assertFalse(any(name.startswith("PyQt6") for name in modules))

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
            any(name == "PyQt6" or name.startswith("PyQt6.") for name in service_imports)
        )
        self.assertNotIn("gui.workers.binary_downloader", service_imports)

        worker_imports = imported_modules(worker_path)
        self.assertIn("PyQt6.QtCore", worker_imports)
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
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "NetworkTracker"
        )
        initializer = next(
            node for node in tracker.body
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        self.assertEqual(initializer.args.args[1].arg, "settings")

    def test_theme_manager_owns_settings_backed_theme_state(self):
        manager_imports = imported_modules(ROOT / "managers/theme_manager.py")
        self.assertIn("utils.settings_protocol", manager_imports)
        self.assertNotIn("managers.settings_manager", manager_imports)

        for relative_path in ("utils/theme.py", "utils/helpers.py"):
            modules = imported_modules(ROOT / relative_path)
            self.assertNotIn(
                "managers.settings_manager", modules,
                f"{relative_path} must not create settings dependencies",
            )

        theme_source = (ROOT / "utils/theme.py").read_text(encoding="utf-8")
        self.assertNotIn("def load_accent_theme", theme_source)
        self.assertNotIn("def get_accent_hex", theme_source)
        helper_source = (ROOT / "utils/helpers.py").read_text(encoding="utf-8")
        self.assertNotIn("def is_dark_theme", helper_source)
        self.assertNotIn("def get_current_theme_color", helper_source)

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
            ROOT / "gui/components/dialogs/download_dialogs.py",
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
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "DownloadManager"
        )
        method_names = {
            node.name for node in manager.body if isinstance(node, ast.FunctionDef)
        }
        self.assertIn("restart_download", method_names)
        self.assertNotIn("reload_download", method_names)
        self.assertNotIn("utils.locales", imported_modules(manager_path))
        self.assertFalse(
            any(name == "gui" or name.startswith("gui.") for name in imported_modules(manager_path))
        )
        self.assertNotIn("card", {node.id for node in ast.walk(manager) if isinstance(node, ast.Name)})


if __name__ == "__main__":
    unittest.main()
