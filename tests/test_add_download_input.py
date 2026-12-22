"""Tests for the new single/multiple URL input page."""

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

    def test_single_mode_is_the_default(self):
        self.assertEqual(self.page.input_mode, "single")
        self.assertEqual(self.page.input_stack.currentIndex(), 0)
        self.assertTrue(self.page.single_mode_button.isChecked())
        self.assertFalse(self.page.video_switch.isChecked())
        self.assertFalse(self.page.audio_switch.isChecked())
        self.assertFalse(self.page.video_quality_combo.isEnabled())
        self.assertFalse(self.page.audio_quality_combo.isEnabled())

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

    def test_quick_modes_are_mutually_exclusive(self):
        self.page.video_switch.setChecked(True)
        self.assertTrue(self.page.video_switch.isChecked())
        self.assertFalse(self.page.audio_switch.isChecked())
        self.assertTrue(self.page.video_quality_combo.isEnabled())
        self.assertFalse(self.page.audio_quality_combo.isEnabled())
        self.assertEqual(self.page.action_button.text(), tr("add_dialog_quick_video_action"))

        self.page.audio_switch.setChecked(True)
        self.assertFalse(self.page.video_switch.isChecked())
        self.assertTrue(self.page.audio_switch.isChecked())
        self.assertFalse(self.page.video_quality_combo.isEnabled())
        self.assertTrue(self.page.audio_quality_combo.isEnabled())
        self.assertEqual(self.page.action_button.text(), tr("add_dialog_quick_audio_action"))

        self.page.audio_switch.setChecked(False)
        self.assertFalse(self.page.audio_quality_combo.isEnabled())
        self.assertEqual(self.page.action_button.text(), tr("add_dialog_scan_action"))

    def test_submit_emits_urls_and_selected_quick_quality(self):
        self.page.url_entry.setText("example.com/video")
        self.page.video_switch.setChecked(True)
        self.page.video_quality_combo.setCurrentIndex(
            self.page.video_quality_combo.findData(720)
        )
        emitted = []
        self.page.submitted.connect(lambda urls, options: emitted.append((urls, options)))

        self.page.submit()

        self.assertEqual(emitted[0][0], ["https://example.com/video"])
        self.assertEqual(emitted[0][1]["mode"], "video")
        self.assertEqual(emitted[0][1]["video_quality"], 720)

    def test_empty_submit_shows_validation_without_emitting(self):
        emitted = []
        self.page.submitted.connect(lambda *args: emitted.append(args))

        self.page.submit()

        self.assertEqual(emitted, [])
        self.assertTrue(self.page.validation_label.isHidden() is False)


if __name__ == "__main__":
    unittest.main()
