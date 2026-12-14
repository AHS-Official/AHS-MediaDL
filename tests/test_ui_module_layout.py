"""Structural tests for the staged UI module refactor."""

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "ahs_mediadl"
UI = PACKAGE / "ui"


class UiModuleLayoutTests(unittest.TestCase):
    def _parse(self, path: Path):
        return ast.parse(path.read_text(encoding="utf-8"))

    def _classes(self, path: Path):
        tree = self._parse(path)
        return {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}

    def test_legacy_module_is_a_small_compatibility_facade(self):
        legacy = PACKAGE / "legacy_app.py"
        tree = self._parse(legacy)
        self.assertLessEqual(len(legacy.read_text(encoding="utf-8").splitlines()), 20)
        imports = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        self.assertTrue({"AddDialog", "MainWindow", "DownloaderApp"}.issubset(imports))

    def test_add_dialog_is_composed_from_one_window_and_workflow_mixins(self):
        classes = self._classes(UI / "add_dialog.py")
        dialog = classes["AddDialog"]
        base_names = [ast.unparse(base) for base in dialog.bases]
        self.assertEqual(base_names[0], "Adw.Window")
        self.assertEqual(
            set(base_names[1:]),
            {
                "AddDialogInputMixin",
                "AddDialogMultiMixin",
                "AddDialogScanMixin",
                "AddDialogResultsMixin",
            },
        )

    def test_add_dialog_uses_segmented_input_and_two_quick_switches(self):
        source = (UI / "add_dialog_input.py").read_text(encoding="utf-8")

        # One/multiple URL selection is a mutually-exclusive segmented control.
        self.assertIn("self.multi_mode_button = Gtk.ToggleButton()", source)
        self.assertIn("self.single_mode_button = Gtk.ToggleButton()", source)
        self.assertIn("self.single_mode_button.set_group(self.multi_mode_button)", source)
        self.assertIn('"toggled", self._on_input_mode_button_toggled, "multi"', source)
        self.assertIn('"toggled", self._on_input_mode_button_toggled, "single"', source)
        self.assertIn("self.url_entry = Gtk.Entry()", source)
        self.assertIn("self.multi_text = Gtk.TextView()", source)
        self.assertNotIn("self.input_mode_switch", source)
        self.assertIn('self.input_stack.set_visible_child_name(mode)', source)

        # Video and audio quick-download switches remain separate.
        self.assertIn("self.quick_video_expander = Adw.ExpanderRow()", source)
        self.assertIn("self.quick_audio_expander = Adw.ExpanderRow()", source)
        self.assertIn("self.quick_video_switch = Gtk.Switch()", source)
        self.assertIn("self.quick_audio_switch = Gtk.Switch()", source)
        self.assertIn("self.quick_video_quality_row = Adw.ComboRow()", source)
        self.assertIn("self.quick_audio_quality_row = Adw.ComboRow()", source)
        self.assertIn("build_quick_video_selector(video_quality)", source)
        self.assertIn("build_quick_audio_selector(audio_quality)", source)
        self.assertIn("download_mode_from_switches(", source)
        self.assertIn("self._on_quick_mode_switch_changed", source)
        self.assertNotIn("download_mode_buttons", source)
        self.assertNotIn("_on_change_path", source)
        self.assertNotIn("path_group", source)

    def test_single_video_scan_has_separate_video_audio_source_choices(self):
        results_source = (UI / "add_dialog_results.py").read_text(encoding="utf-8")
        scan_source = (UI / "add_dialog_scan.py").read_text(encoding="utf-8")

        self.assertIn("self.result_video_format_row = Adw.ComboRow()", results_source)
        self.assertIn("self.result_audio_format_row = Adw.ComboRow()", results_source)
        self.assertIn("build_format_selector(video_choice, audio_choice)", results_source)
        self.assertIn('"output_filename": filename', results_source)
        self.assertIn("self.result_filename_row = Adw.EntryRow()", results_source)
        self.assertIn("self.result_folder_entry = Gtk.Entry()", results_source)
        self.assertIn("FileService.prepare_directory(download_dir)", results_source)
        self.assertIn("get_available_video_formats(info)", scan_source)
        self.assertIn("get_available_audio_formats(info)", scan_source)
        self.assertIn('"video_formats": video_formats', scan_source)
        self.assertIn('"audio_formats": audio_formats', scan_source)

    def test_playlist_result_has_independent_video_and_audio_quality_choices(self):
        results_source = (UI / "add_dialog_results.py").read_text(encoding="utf-8")
        scan_source = (UI / "add_dialog_scan.py").read_text(encoding="utf-8")

        self.assertIn("self.playlist_video_quality_row = Adw.ComboRow()", results_source)
        self.assertIn("self.playlist_audio_quality_row = Adw.ComboRow()", results_source)
        self.assertIn("QUICK_VIDEO_QUALITY_VALUES", results_source)
        self.assertIn("QUICK_AUDIO_QUALITY_VALUES", results_source)
        self.assertIn('"playlist_video_quality": video_quality', scan_source)
        self.assertIn('"playlist_audio_quality": audio_quality', scan_source)
        self.assertNotIn("self.result_format_row", scan_source)

    def test_main_window_is_composed_from_one_window_and_behavior_mixins(self):
        classes = self._classes(UI / "main_window.py")
        main_window = classes["MainWindow"]
        base_names = [ast.unparse(base) for base in main_window.bases]
        self.assertEqual(base_names[0], "Adw.ApplicationWindow")
        self.assertEqual(
            set(base_names[1:]),
            {
                "DownloadsViewMixin",
                "QueueActionsMixin",
                "ToolsViewMixin",
                "SettingsViewMixin",
                "AboutViewMixin",
            },
        )


    def test_multi_url_dialog_uses_the_shared_quality_height_choices(self):
        tree = self._parse(UI / "add_dialog_multi.py")
        imported = {
            alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module == "settings"
            for alias in node.names
        }
        self.assertIn("QUICK_VIDEO_HEIGHTS", imported)
        self.assertFalse(
            any(
                isinstance(node, ast.Attribute) and node.attr == "MULTI_QUALITY_HEIGHTS"
                for node in ast.walk(tree)
            )
        )

    def test_split_gnome_header_keeps_app_identity_in_sidebar_and_page_title_in_content(self):
        main_source = (UI / "main_window.py").read_text(encoding="utf-8")
        navigation_source = (UI / "downloads_view.py").read_text(encoding="utf-8")
        sidebar_source = (UI / "sidebar.py").read_text(encoding="utf-8")
        theme_source = (UI / "theme.py").read_text(encoding="utf-8")

        self.assertIn("sidebar_toolbar = Adw.ToolbarView()", main_source)
        self.assertIn("sidebar_toolbar.set_size_request(SIDEBAR_WIDTH, -1)", main_source)
        self.assertIn("sidebar_header.pack_start(self.search_button)", main_source)
        self.assertIn("sidebar_header.set_title_widget(self.app_title)", main_source)
        self.assertIn("sidebar_header.pack_end(self.app_menu_button)", main_source)
        self.assertIn("sidebar_header.set_show_start_title_buttons(False)", main_source)
        self.assertIn("sidebar_header.set_show_end_title_buttons(False)", main_source)
        self.assertIn("content_header.set_title_widget(self.page_title_label)", main_source)
        self.assertIn("self.content_toolbar.add_top_bar(content_header)", main_source)
        self.assertIn("self._update_main_page_title(page)", navigation_source)
        self.assertIn("سجل التنزيلات", main_source)
        self.assertIn("SIDEBAR_WIDTH = 208", sidebar_source)
        self.assertIn(".ahs-sidebar-header-rtl", theme_source)
        self.assertIn(".ahs-sidebar-header-ltr", theme_source)
        self.assertNotIn("header_sidebar", main_source)
        self.assertNotIn("ahs-sidebar-toolbar", theme_source)

    def test_sidebar_add_action_is_connected_from_main_window(self):
        tree = self._parse(UI / "main_window.py")
        sidebar_calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "MainSidebar"
        ]
        self.assertEqual(len(sidebar_calls), 1)
        self.assertIn("self._on_add_clicked", [ast.unparse(arg) for arg in sidebar_calls[0].args])
        string_values = {
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        self.assertIn("AHS MediaDL", string_values)

    def test_settings_are_built_as_a_lazy_main_stack_page(self):
        tree = self._parse(UI / "settings_view.py")
        methods = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        settings_source = ast.unparse(methods["_on_settings"])
        builder_source = ast.unparse(methods["_build_settings_page"])
        self.assertIn("_build_settings_page", settings_source)
        self.assertIn("_switch_main_page", settings_source)
        self.assertIn('add_named(page_root', builder_source)
        self.assertNotIn("Adw.Window(", builder_source)

    def test_about_is_a_lazy_main_stack_page_and_inspects_tools_in_background(self):
        tree = self._parse(UI / "about_view.py")
        methods = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        about_source = ast.unparse(methods["_on_about"])
        builder_source = ast.unparse(methods["_build_about_page"])
        self.assertIn("_build_about_page", about_source)
        self.assertIn("_switch_main_page", about_source)
        self.assertIn('add_named(scroll', builder_source)
        self.assertIn("threading.Thread", builder_source)
        self.assertIn("GLib.idle_add", builder_source)
        self.assertNotIn("Adw.Window(", builder_source)

    def test_tool_status_refresh_does_not_scan_tools_on_the_gtk_thread(self):
        tree = self._parse(UI / "tools_view.py")
        methods = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        refresh_source = ast.unparse(methods["_refresh_tool_status"])
        self.assertIn("threading.Thread", refresh_source)
        self.assertIn("GLib.idle_add", refresh_source)
        self.assertNotIn("row.set_subtitle", refresh_source)

    def test_main_navigation_includes_settings_and_about_pages(self):
        tree = self._parse(UI / "downloads_view.py")
        switch_method = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_switch_main_page"
        )
        page_names = {
            node.value for node in ast.walk(switch_method)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        self.assertTrue({"downloads", "history", "settings", "about"}.issubset(page_names))

    def test_sidebar_omits_redundant_brand_section_headers_and_counts(self):
        source = (UI / "sidebar.py").read_text(encoding="utf-8")
        self.assertNotIn("ahs-sidebar-brand", source)
        self.assertNotIn("_count_labels", source)
        self.assertNotIn("section_label", source)
        self.assertNotIn("actions_label", source)
        self.assertNotIn("label=\"المكتبة\"", source)
        self.assertNotIn("set_counts", source)

    def test_download_bulk_controls_use_one_contextual_pause_resume_button(self):
        main_source = (UI / "main_window.py").read_text(encoding="utf-8")
        actions_source = (UI / "queue_actions.py").read_text(encoding="utf-8")
        self.assertIn("self.pause_resume_all_button", main_source)
        self.assertNotIn("self.pause_all_button", main_source)
        self.assertNotIn("self.resume_all_button", main_source)
        self.assertIn("queue_controls.set_visible(False)", main_source)
        self.assertIn("self.queue_controls.set_visible", actions_source)
        self.assertIn("self.cancel_all_button.set_visible(can_cancel)", actions_source)
        self.assertIn("self.clear_queue_button.set_visible(can_clear)", actions_source)

    def test_history_uses_the_main_header_title_without_a_duplicate_page_heading(self):
        source = (UI / "main_window.py").read_text(encoding="utf-8")
        self.assertIn("self._update_main_page_title(page)", (UI / "downloads_view.py").read_text(encoding="utf-8"))
        self.assertNotIn("history_heading", source)
        self.assertNotIn("history_title", source)
        self.assertIn("history_toolbar.set_margin_top(16)", source)
        self.assertNotIn("history_description", source)
        self.assertNotIn("history_count_label", source)

    def test_settings_home_has_rtl_grid_and_no_redundant_intro_or_page_subtitle(self):
        source = (UI / "settings_view.py").read_text(encoding="utf-8")
        self.assertIn("grid.set_direction", source)
        self.assertIn("heading.set_hexpand(True)", source)
        self.assertNotIn("page_subtitle_label", source)
        self.assertNotIn("intro_box", source)
        self.assertIn("image.set_halign(Gtk.Align.CENTER)", source)

    def test_about_page_uses_main_header_without_a_duplicate_page_heading(self):
        source = (UI / "about_view.py").read_text(encoding="utf-8")
        self.assertNotIn("حول التطبيق", source)
        self.assertIn('Gtk.Label(label="AHS MediaDL")', source)
        self.assertNotIn("معلومات AHS MediaDL والتقنيات المستخدمة", source)
        self.assertNotIn("app_group.set_description", source)
        self.assertNotIn("system_group.set_description", source)
        self.assertNotIn("diagnostic_group.set_description", source)

    def test_settings_home_hides_its_duplicate_title_but_keeps_section_heading(self):
        source = (UI / "settings_view.py").read_text(encoding="utf-8")
        self.assertIn("page_header.set_visible(False)", source)
        self.assertIn("page_header.set_visible(name != \"home\")", source)
        self.assertIn("page_title_label.set_text(page_titles.get(name, page_titles[\"home\"]))", source)

    def test_sidebar_has_a_separator_between_add_action_and_navigation(self):
        source = (UI / "sidebar.py").read_text(encoding="utf-8")
        self.assertIn('add_separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)', source)
        self.assertIn('self.append(add_separator)', source)
        self.assertLess(source.index('self.append(add_button)'), source.index('self.append(add_separator)'))
        self.assertLess(source.index('self.append(add_separator)'), source.index('self.append(self.navigation)'))

    def test_history_thumbnails_are_downscaled_for_list_cards(self):
        source = (UI / "downloads_view.py").read_text(encoding="utf-8")
        self.assertIn("thumb_stack.set_size_request(112, 63)", source)
        self.assertIn("pixbuf.scale_simple", source)
        self.assertIn("112 / max(1, width)", source)
        self.assertIn("63 / max(1, height)", source)

    def test_application_entrypoint_uses_the_new_lifecycle_module(self):
        tree = self._parse(PACKAGE / "application.py")
        imports = [
            node for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module == "ui.downloader_app"
        ]
        self.assertEqual(len(imports), 1)
        self.assertIn("DownloaderApp", {a.name for a in imports[0].names})

    def test_each_refactored_module_compiles_and_declares_a_class(self):
        required = {
            "add_dialog_input.py": "AddDialogInputMixin",
            "add_dialog_multi.py": "AddDialogMultiMixin",
            "add_dialog_scan.py": "AddDialogScanMixin",
            "add_dialog_results.py": "AddDialogResultsMixin",
            "downloads_view.py": "DownloadsViewMixin",
            "queue_actions.py": "QueueActionsMixin",
            "tools_view.py": "ToolsViewMixin",
            "settings_view.py": "SettingsViewMixin",
            "about_view.py": "AboutViewMixin",
            "downloader_app.py": "DownloaderApp",
        }
        for filename, class_name in required.items():
            with self.subTest(module=filename):
                classes = self._classes(UI / filename)
                self.assertIn(class_name, classes)


if __name__ == "__main__":
    unittest.main()
