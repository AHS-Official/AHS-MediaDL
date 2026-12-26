"""Tests for the simplified single/multiple URL input page."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from gui.components.dialogs.add_download_input import AddDownloadInputPage
    from utils.locales import tr

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for input-page tests")
class TestAddDownloadInputPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = AddDownloadInputPage()
        self.addCleanup(self.page.deleteLater)

    def test_single_mode_is_the_default_with_unified_quality_combo(self):
        self.assertEqual(self.page.input_mode, "single")
        self.assertEqual(self.page.input_stack.currentIndex(), 0)
        self.assertTrue(self.page.single_mode_button.isChecked())
        self.assertFalse(hasattr(self.page, "video_switch"))
        self.assertFalse(hasattr(self.page, "audio_switch"))
        self.assertFalse(hasattr(self.page, "video_quality_combo"))
        self.assertFalse(hasattr(self.page, "audio_quality_combo"))

        expected_data = [144, 240, 360, 480, 720, 1080, 1440, 2160, "audio"]
        actual_data = [
            self.page.quality_combo.itemData(i)
            for i in range(self.page.quality_combo.count())
        ]
        self.assertEqual(actual_data, expected_data)
        self.assertEqual(
            self.page.quality_combo.itemText(self.page.quality_combo.count() - 1),
            tr("add_dialog_audio_only"),
        )

    def test_multiple_mode_ignores_blank_and_duplicate_lines(self):
        self.page._set_input_mode("multi")
        self.page.multi_text.setPlainText(
            "https://example.com/one\n\nhttps://example.com/two\nhttps://example.com/one"
        )
        self.assertEqual(
            self.page._collect_urls(),
            ["https://example.com/one", "https://example.com/two"],
        )

    def test_url_normalization_adds_scheme_and_removes_dl_prefix(self):
        self.page.url_entry.setText("dl:www.example.com/video")
        self.assertEqual(
            self.page._collect_urls(),
            ["https://www.example.com/video"],
        )

    def test_single_input_rejects_unsupported_or_malformed_urls(self):
        for value in ("ftp://example.com/video", "javascript:alert(1)", "https:/bad"):
            with self.subTest(value=value):
                self.page.url_entry.setText(value)
                self.assertEqual(self.page._collect_urls(), [])

    def test_multiple_input_uses_shared_normalization_and_deduplication(self):
        self.page._set_input_mode("multi")
        self.page.multi_text.setPlainText(
            "www.example.com/video\n"
            "https://WWW.example.com:443/video/#fragment\n"
            "ftp://example.com/video\n"
            "https://vimeo.com/123"
        )

        self.assertEqual(
            self.page._collect_urls(),
            ["https://www.example.com/video", "https://vimeo.com/123"],
        )

    def test_action_button_labels_remain_fixed_across_quality_choices(self):
        expected_download = tr("add_dialog_download_action")
        expected_preview = tr("add_dialog_preview_action")

        for idx in range(self.page.quality_combo.count()):
            self.page.quality_combo.setCurrentIndex(idx)
            self.assertEqual(self.page.download_button.text(), expected_download)
            self.assertEqual(self.page.preview_button.text(), expected_preview)

        self.page.set_busy(True)
        self.assertFalse(self.page.download_button.isEnabled())
        self.assertFalse(self.page.preview_button.isEnabled())
        self.assertEqual(self.page.download_button.text(), expected_download)
        self.assertEqual(self.page.preview_button.text(), expected_preview)

    def test_mode_toggle_and_url_input_are_grouped_together(self):
        self.assertIs(self.page.mode_frame.parentWidget(), self.page.url_group)
        self.assertIs(self.page.input_stack.parentWidget(), self.page.url_group)

    def test_action_buttons_follow_advanced_options_in_natural_layout(self):
        adv_index = self.page.content_layout.indexOf(self.page.advanced_group)
        actions_index = self.page.content_layout.indexOf(self.page.actions_frame)
        self.assertGreaterEqual(adv_index, 0)
        self.assertGreater(actions_index, adv_index)

    def test_advanced_options_toggle_and_defaults(self):
        self.assertFalse(self.page.advanced_toggle.isChecked())
        self.assertTrue(self.page.advanced_panel.isHidden())
        self.assertFalse(self.page.subtitles_checkbox.isChecked())
        self.assertTrue(self.page.embed_cover_checkbox.isChecked())
        self.assertTrue(self.page.embed_metadata_checkbox.isChecked())

        self.page.advanced_toggle.setChecked(True)
        self.assertFalse(self.page.advanced_panel.isHidden())

    def test_submit_download_emits_selected_video_quality_and_advanced_options(self):
        self.page.url_entry.setText("example.com/video")
        self.page.quality_combo.setCurrentIndex(
            self.page.quality_combo.findData(1440)
        )
        self.page.subtitles_checkbox.setChecked(True)
        self.page.embed_cover_checkbox.setChecked(False)
        self.page.embed_metadata_checkbox.setChecked(True)
        emitted = []
        self.page.submitted.connect(lambda urls, options: emitted.append((urls, options)))

        self.page.submit(intent="download")

        self.assertEqual(emitted[0][0], ["https://example.com/video"])
        self.assertEqual(emitted[0][1]["intent"], "download")
        self.assertEqual(emitted[0][1]["mode"], "video")
        self.assertEqual(emitted[0][1]["video_quality"], 1440)
        self.assertTrue(emitted[0][1]["download_subtitles"])
        self.assertFalse(emitted[0][1]["embed_thumbnail"])
        self.assertTrue(emitted[0][1]["embed_metadata"])

    def test_submit_audio_only_emits_audio_mode(self):
        self.page.url_entry.setText("example.com/song")
        self.page.quality_combo.setCurrentIndex(
            self.page.quality_combo.findData("audio")
        )
        emitted = []
        self.page.submitted.connect(lambda urls, options: emitted.append((urls, options)))

        self.page.submit(intent="download")

        self.assertEqual(emitted[0][1]["mode"], "audio")
        self.assertIsNone(emitted[0][1]["video_quality"])

    def test_submit_preview_emits_preview_intent(self):
        self.page.url_entry.setText("example.com/video")
        emitted = []
        self.page.submitted.connect(lambda urls, options: emitted.append((urls, options)))

        self.page.submit(intent="preview")

        self.assertEqual(emitted[0][1]["intent"], "preview")

    def test_empty_submit_shows_validation_without_emitting(self):
        emitted = []
        self.page.submitted.connect(lambda *args: emitted.append(args))

        self.page.submit()

        self.assertEqual(emitted, [])
        self.assertFalse(self.page.validation_label.isHidden())


if __name__ == "__main__":
    unittest.main()
