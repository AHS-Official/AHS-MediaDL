"""Structural and workflow tests for the standalone add-download dialog."""

import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QWidget
    from gui.components.dialogs.add_download_dialog import AddDownloadDialog

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for dialog tests")
class TestAddDownloadDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.host = QWidget()
        self.host.settings_manager = Mock()
        self.host.theme_manager = None

    def create_dialog(self):
        dialog = AddDownloadDialog(self.host)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_dialog_owns_input_and_status_pages_without_legacy_search_page(self):
        dialog = self.create_dialog()

        self.assertFalse(hasattr(dialog, "search_page"))
        self.assertEqual(dialog.content_stack.count(), 2)
        self.assertIs(dialog.content_stack.widget(0), dialog.input_page)
        self.assertIs(dialog.content_stack.widget(1), dialog.status_page)
        self.assertIs(dialog.content_stack.currentWidget(), dialog.input_page)
        self.assertEqual(dialog.minimumWidth(), 760)
        self.assertEqual(dialog.minimumHeight(), 560)

    def test_dialog_builds_a_dedicated_header_and_close_control(self):
        dialog = self.create_dialog()

        self.assertEqual(dialog.objectName(), "AddDownloadDialog")
        self.assertEqual(dialog.title_label.objectName(), "AddDownloadTitle")
        self.assertEqual(dialog.subtitle_label.objectName(), "AddDownloadSubtitle")
        self.assertEqual(dialog.close_button.objectName(), "AddDownloadClose")
        self.assertTrue(dialog.close_button.isEnabled())
        self.assertTrue(dialog.back_button.isHidden())

    def test_dialog_can_retranslate_and_refresh_its_theme(self):
        dialog = self.create_dialog()

        dialog.retranslate_ui()
        dialog.update_theme()

        self.assertEqual(dialog.windowTitle(), dialog.title_label.text())
        self.assertTrue(dialog.title_label.styleSheet())
        self.assertTrue(dialog.close_button.styleSheet())
        self.assertTrue(dialog.input_page.action_button.styleSheet())

    def test_single_url_submission_starts_inspection_without_search_page(self):
        dialog = self.create_dialog()
        worker = object()
        dialog.search_workflow_controller.start_inspection = Mock(return_value=worker)

        dialog._on_submit(
            ["https://www.youtube.com/watch?v=example"],
            {"mode": "scan", "input_mode": "single"},
        )

        dialog.search_workflow_controller.start_inspection.assert_called_once_with(
            "https://www.youtube.com/watch?v=example"
        )
        self.assertIs(dialog.content_stack.currentWidget(), dialog.status_page)
        self.assertFalse(dialog.back_button.isHidden())

    def test_multiple_url_submission_passes_a_list_to_inspection(self):
        dialog = self.create_dialog()
        dialog.search_workflow_controller.start_inspection = Mock(return_value=object())
        urls = ["https://example.com/one", "https://example.com/two"]

        dialog._on_submit(
            urls,
            {"mode": "scan", "input_mode": "multi"},
        )

        dialog.search_workflow_controller.start_inspection.assert_called_once_with(urls)

    def test_closing_dialog_cancels_inspection_workers(self):
        dialog = self.create_dialog()
        dialog.search_workflow_controller.cancel_active_workers = Mock()

        dialog.close()

        dialog.search_workflow_controller.cancel_active_workers.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
