"""Structural tests for settings-page section ownership."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def class_methods(path: Path, class_name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body if isinstance(item, ast.ClassDef) and item.name == class_name
    )
    return {
        item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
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
            item
            for item in tree.body
            if isinstance(item, ast.ClassDef) and item.name == "EngineToolsWidget"
        )
        initializer = next(
            item
            for item in widget.body
            if isinstance(item, ast.FunctionDef) and item.name == "__init__"
        )
        args = [argument.arg for argument in initializer.args.args]
        self.assertEqual(args[:3], ["self", "download_manager", "theme_manager"])

        modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertNotIn("managers.settings_manager", modules)

    def test_each_settings_section_owns_its_load_and_save_logic(self):
        section_methods = {
            "general.py": ("section_general", ("load_general_settings", "save_general_settings")),
            "appearance.py": ("section_appearance", ("load_appearance_settings", "save_appearance_settings")),
            "downloads.py": ("section_downloads", ("load_downloads_settings", "save_downloads_settings")),
            "subtitles.py": ("section_subtitles", ("load_subtitles_settings", "save_subtitles_settings")),
            "output.py": ("section_output", ("load_output_settings", "save_output_settings")),
        }
        page_source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        for filename, (section_name, methods) in section_methods.items():
            section_source = (
                ROOT / "gui/components/settings/sections" / filename
            ).read_text(encoding="utf-8")
            for method in methods:
                self.assertIn(f"def {method}(", section_source, filename)
                self.assertIn(f"return self.{section_name}.{method}()", page_source)

        self.assertNotIn("self._downloads_debounce", page_source)
        self.assertNotIn("self._appearance_debounce", page_source)

    def test_settings_page_delegates_translation_icon_and_accent_updates(self):
        page_source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        sections_dir = ROOT / "gui/components/settings/sections"
        section_names = ("general", "appearance", "downloads", "subtitles", "output")
        for name in section_names:
            section_source = (sections_dir / f"{name}.py").read_text(encoding="utf-8")
            self.assertIn("def retranslate_ui(self):", section_source, name)

        for name in ("general", "downloads", "subtitles", "output"):
            section_source = (sections_dir / f"{name}.py").read_text(encoding="utf-8")
            self.assertIn("def update_icon_colors(self, icon_color):", section_source, name)

        base_source = (sections_dir / "base.py").read_text(encoding="utf-8")
        general_source = (sections_dir / "general.py").read_text(encoding="utf-8")
        self.assertIn("section.retranslate_ui()", page_source)
        self.assertIn("section.update_icon_colors(icon_color)", page_source)
        self.assertIn("section.update_accent_colors()", page_source)
        self.assertIn("def update_accent_colors(self):", base_source)
        self.assertIn("super().update_accent_colors()", general_source)
        self.assertIn("self.engine_tools_widget.retranslate_ui()", general_source)
        self.assertIn("self.engine_tools_widget.update_accent_colors()", general_source)

    def test_subtitle_language_options_have_one_shared_definition(self):
        source = (ROOT / "gui/components/settings/sections/subtitles.py").read_text(encoding="utf-8")
        self.assertIn("def _language_options():", source)
        self.assertEqual(source.count("self._language_options()"), 2)

    def test_engine_worker_lifetime_is_cleaned_after_thread_finishes(self):
        widget_path = ROOT / "gui/components/settings/engine_tools.py"
        source = widget_path.read_text(encoding="utf-8")
        self.assertIn("worker.finished.connect(self._on_worker_thread_finished)", source)
        self.assertIn("worker.finished_signal.connect(self._on_ytdlp_update_finished)", source)
        self.assertIn("worker.finished_signal.connect(self._on_ffmpeg_update_finished)", source)
        self.assertIn("self._workers.pop(tool_name, None)", source)
        self.assertIn('self._tool_widgets[tool_name]["button"].setEnabled(True)', source)

    def test_settings_page_uses_a_card_overview_instead_of_a_splitter_list(self):
        source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        self.assertIn("QGridLayout", source)
        self.assertIn("self.settings_content_stack", source)
        self.assertIn("self.settings_cards_grid", source)
        self.assertIn("SettingsCategoryCard", source)
        self.assertIn("self.btn_back.hide()", source)
        self.assertIn("self.title_lbl.hide()", source)
        self.assertIn("self.btn_back.show()", source)
        self.assertNotIn("QSplitter", source)
        self.assertNotIn("QListWidget", source)

    def test_all_five_existing_sections_are_reached_from_cards(self):
        source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        self.assertIn("self._settings_card_definitions = (", source)
        self.assertIn("self.change_section(section_index)", source)
        for section in (
            "GeneralSettingsSection",
            "AppearanceSettingsSection",
            "DownloadsSettingsSection",
            "SubtitlesSettingsSection",
            "OutputSettingsSection",
        ):
            self.assertIn(section, source)

    def test_section_back_button_returns_to_overview_before_leaving_settings(self):
        source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        self.assertIn("def handle_back_navigation(self):", source)
        self.assertIn("self.settings_content_stack.setCurrentWidget(self.overview_scroll)", source)
        self.assertIn("self.main_app.navigation_controller.change_page(1)", source)

    def test_overview_reset_card_uses_existing_reset_confirmation(self):
        source = (ROOT / "gui/pages/settings_page.py").read_text(encoding="utf-8")
        self.assertIn("self.btn_reset_overview.clicked.connect(self.reset_settings_to_defaults)", source)
        self.assertIn("QMessageBox.question(", source)

if __name__ == "__main__":
    unittest.main()
