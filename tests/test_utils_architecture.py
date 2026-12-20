"""Architecture guards for the utility and GUI support modules."""

import ast
import builtins
import importlib
import os
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class TestUtilsArchitecture(unittest.TestCase):
    def test_utils_do_not_depend_on_application_layers_or_qt(self):
        forbidden_roots = {"app", "core", "gui", "managers", "services", "PySide6"}
        violations = []

        for path in (ROOT / "utils").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                else:
                    continue

                for module in modules:
                    root = module.split(".", 1)[0]
                    if root in forbidden_roots:
                        violations.append(f"{path.relative_to(ROOT)}:{node.lineno}: {module}")

        self.assertEqual(
            violations, [], "Utility layer has outward dependencies:\n" + "\n".join(violations)
        )

    def test_download_domain_logic_is_not_kept_in_utils(self):
        misplaced_modules = (
            "download_queue.py",
            "download_state.py",
            "download_recovery.py",
        )
        for filename in misplaced_modules:
            with self.subTest(filename=filename):
                self.assertFalse((ROOT / "utils" / filename).exists())

        expected_modules = (
            ROOT / "core" / "downloads" / "state.py",
            ROOT / "core" / "downloads" / "recovery.py",
            ROOT / "managers" / "download_queue.py",
            ROOT / "gui" / "download_state.py",
        )
        for module_path in expected_modules:
            with self.subTest(module=module_path.relative_to(ROOT)):
                self.assertTrue(module_path.is_file())

    def test_download_domain_core_remains_qt_free(self):
        for path in (ROOT / "core" / "downloads").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                else:
                    continue
                self.assertFalse(
                    any(name == "PySide6" or name.startswith("PySide6.") for name in modules),
                    f"{path.relative_to(ROOT)} imports Qt directly",
                )

    def test_mixed_helpers_module_has_been_removed(self):
        self.assertFalse((ROOT / "utils/helpers.py").exists())
        legacy_module = "utils" + "." + "helpers"
        for path in (
            ROOT / "app",
            ROOT / "core",
            ROOT / "gui",
            ROOT / "managers",
            ROOT / "services",
            ROOT / "utils",
        ):
            for source in path.rglob("*.py"):
                tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        self.assertNotEqual(node.module, legacy_module, str(source))
                    elif isinstance(node, ast.Import):
                        self.assertFalse(
                            any(alias.name == legacy_module for alias in node.names), str(source)
                        )

    def test_helper_responsibilities_live_in_focused_modules(self):
        expected = {
            "paths.py": {"resource_path", "get_data_path", "get_app_root_dir"},
            "formatting.py": {"format_bytes", "parse_eta_seconds", "clean_and_shorten_title"},
            "subtitles.py": {"resolve_best_subtitle", "get_full_language_name", "convert_to_lrc"},
            "platform.py": {
                "detect_system_theme",
                "open_file_or_folder",
                "trim_working_set_memory",
            },
        }
        for filename, functions in expected.items():
            tree = ast.parse((ROOT / "utils" / filename).read_text(encoding="utf-8"))
            defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
            self.assertTrue(functions.issubset(defined), filename)

        icon_tree = ast.parse((ROOT / "gui/icons.py").read_text(encoding="utf-8"))
        icon_functions = {node.name for node in icon_tree.body if isinstance(node, ast.FunctionDef)}
        self.assertTrue({"get_colored_icon", "get_masked_app_icon"}.issubset(icon_functions))

    def test_locale_import_does_not_read_settings_or_files(self):
        import utils.locales as locales

        previous_language = locales.lang
        try:
            with patch.object(
                builtins, "open", side_effect=AssertionError("locale import must not read files")
            ):
                importlib.reload(locales)
            self.assertEqual(locales.lang, "en")
            self.assertEqual(locales.tr("add_new_download"), locales.LANGUAGE_CATALOGS["en"]["add_new_download"])
        finally:
            locales.set_current_language(previous_language)

    def test_system_language_falls_back_to_environment_locale(self):
        from utils.locales import resolve_lang

        with (
            patch("utils.locales.locale.getlocale", return_value=(None, None)),
            patch.dict(os.environ, {"LC_ALL": "", "LC_MESSAGES": "", "LANG": "ar_EG.UTF-8"}),
        ):
            self.assertEqual(resolve_lang("system"), "ar")

    def test_bootstrap_activates_saved_language_before_importing_gui(self):
        tree = ast.parse((ROOT / "app/bootstrap.py").read_text(encoding="utf-8"))
        run_mode = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "run_main_app_mode"
        )
        locale_activation_line = None
        gui_import_line = None
        for node in ast.walk(run_mode):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "set_current_language"
            ):
                locale_activation_line = node.lineno
            if isinstance(node, ast.ImportFrom) and node.module == "gui.main_window":
                gui_import_line = node.lineno
        self.assertIsNotNone(locale_activation_line)
        self.assertIsNotNone(gui_import_line)
        self.assertLess(locale_activation_line, gui_import_line)

    def test_windows_system_language_uses_windows_user_interface_language(self):
        from utils.locales import resolve_lang

        ctypes_stub = ModuleType("ctypes")
        ctypes_stub.windll = SimpleNamespace(
            kernel32=SimpleNamespace(GetUserDefaultUILanguage=lambda: 0x0401)
        )
        with (
            patch("utils.locales.sys.platform", "win32"),
            patch.dict("sys.modules", {"ctypes": ctypes_stub}),
        ):
            self.assertEqual(resolve_lang("system"), "ar")

    def test_system_language_resolution_falls_back_when_locale_detection_raises(self):
        from utils.locales import resolve_lang

        with patch("utils.locales.locale.getlocale", side_effect=OSError("locale unavailable")):
            self.assertEqual(resolve_lang("system"), "en")

    def test_explicit_or_missing_language_does_not_require_system_detection(self):
        from utils.locales import resolve_lang

        with patch(
            "utils.locales.locale.getlocale",
            side_effect=AssertionError("explicit languages must bypass system detection"),
        ):
            self.assertEqual(resolve_lang("ar"), "ar")
            self.assertEqual(resolve_lang(None), "en")

    def test_unknown_runtime_language_keeps_english_fallback(self):
        import utils.locales as locales

        previous_language = locales.lang
        try:
            locales.set_current_language("xx")
            self.assertEqual(locales.tr("add_new_download"), locales.EN_STRINGS["add_new_download"])
            self.assertEqual(locales.tr("missing_translation_key"), "missing_translation_key")
        finally:
            locales.set_current_language(previous_language)


if __name__ == "__main__":
    unittest.main()
