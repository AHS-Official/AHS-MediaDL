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


if __name__ == "__main__":
    unittest.main()
