"""Structural tests for settings-page section ownership."""

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def class_methods(path: Path, class_name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef) and item.name == class_name
    )
    return {
        item.name for item in node.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


class TestSettingsPageStructure(unittest.TestCase):
    def test_engine_tools_have_a_dedicated_component(self):
        widget_path = ROOT / "gui/components/settings/engine_tools.py"
        self.assertTrue(widget_path.is_file())
        methods = class_methods(widget_path, "EngineToolsWidget")
        self.assertTrue({"_start_update", "_on_update_finished", "_release_worker"} <= methods)

    def test_settings_page_does_not_manage_binary_workers(self):
        page_path = ROOT / "gui/pages/settings_page.py"
        page_source = page_path.read_text(encoding="utf-8")
        methods = class_methods(page_path, "SettingsPage")

        self.assertNotIn("BinaryDownloaderWorker", page_source)
        self.assertNotIn("BinaryManager", page_source)
        self.assertNotIn("check_and_update_ytdlp", methods)
        self.assertNotIn("check_and_update_ffmpeg", methods)
        general_section = ROOT / "gui/components/settings/sections/general.py"
        self.assertIn("GeneralSettingsSection", page_source)
        self.assertIn("EngineToolsWidget", general_section.read_text(encoding="utf-8"))

    def test_engine_tools_receive_explicit_dependencies(self):
        widget_path = ROOT / "gui/components/settings/engine_tools.py"
        tree = ast.parse(widget_path.read_text(encoding="utf-8"))
        widget = next(
            item for item in tree.body
            if isinstance(item, ast.ClassDef) and item.name == "EngineToolsWidget"
        )
        initializer = next(
            item for item in widget.body
            if isinstance(item, ast.FunctionDef) and item.name == "__init__"
        )
        args = [argument.arg for argument in initializer.args.args]
        self.assertEqual(args[:3], ["self", "download_manager", "theme_manager"])

        modules = {
            node.module for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        }
        self.assertNotIn("managers.settings_manager", modules)

    def test_settings_page_forwards_theme_and_translation_updates(self):
        source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        self.assertIn("self.engine_tools_widget.retranslate_ui()", source)
        self.assertIn("self.engine_tools_widget.update_accent_colors()", source)

    def test_engine_worker_lifetime_is_cleaned_after_thread_finishes(self):
        widget_path = ROOT / "gui/components/settings/engine_tools.py"
        source = widget_path.read_text(encoding="utf-8")
        self.assertIn('worker.finished.connect(self._on_worker_thread_finished)', source)
        self.assertIn('worker.finished_signal.connect(self._on_ytdlp_update_finished)', source)
        self.assertIn('worker.finished_signal.connect(self._on_ffmpeg_update_finished)', source)
        self.assertIn('self._workers.pop(tool_name, None)', source)
        self.assertIn('self._tool_widgets[tool_name]["button"].setEnabled(True)', source)


if __name__ == "__main__":
    unittest.main()
