"""Structural contracts for language-aware RTL/LTR layout and label alignment."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "ahs_mediadl" / "ui"


class RtlAlignmentTests(unittest.TestCase):
    def test_shared_label_helper_sets_widget_direction_and_paragraph_alignment(self):
        source = (UI / "i18n.py").read_text(encoding="utf-8")
        helper = source.split("def align_label(label)", 1)[1].split("\ndef _(", 1)[0]
        self.assertIn("label.set_direction", helper)
        self.assertIn("label.set_halign(Gtk.Align.START)", helper)
        self.assertIn("label.set_xalign", helper)
        self.assertIn("label.set_justify", helper)
        self.assertIn("Gtk.Justification.RIGHT", helper)
        self.assertIn("Gtk.Justification.LEFT", helper)

    def test_page_titles_cards_and_download_rows_use_shared_label_alignment(self):
        for filename in (
            "main_window.py",
            "settings_view.py",
            "about_view.py",
            "downloads_view.py",
            "sidebar.py",
            "add_dialog_input.py",
            "add_dialog_multi.py",
            "add_dialog_scan.py",
            "add_dialog_results.py",
        ):
            with self.subTest(module=filename):
                source = (UI / filename).read_text(encoding="utf-8")
                self.assertIn("align_label", source)
                self.assertNotIn("set_xalign(start_alignment())", source)

    def test_settings_card_arrow_points_toward_content_edge_in_each_language(self):
        source = (UI / "settings_view.py").read_text(encoding="utf-8")
        self.assertIn(
            '"go-next-symbolic" if is_rtl() else "go-previous-symbolic"',
            source,
        )

    def test_embedded_pages_and_preferences_groups_receive_active_direction(self):
        settings = (UI / "settings_view.py").read_text(encoding="utf-8")
        about = (UI / "about_view.py").read_text(encoding="utf-8")
        main = (UI / "main_window.py").read_text(encoding="utf-8")
        self.assertIn("page.set_direction(direction)", settings)
        self.assertIn("group.set_direction(direction)", settings)
        self.assertIn("content.set_direction(direction)", about)
        self.assertIn("app_group.set_direction(direction)", about)
        self.assertIn("system_group.set_direction(direction)", about)
        self.assertIn("self.main_page_stack.set_direction(direction)", main)
        self.assertIn("history_page.set_direction(direction)", main)


if __name__ == "__main__":
    unittest.main()
