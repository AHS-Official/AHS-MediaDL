"""Tests for the standalone add-download dialog shell."""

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

    def test_dialog_hosts_existing_search_page_widget(self):
        search_page = QWidget()
        search_page.cancel_active_workers = Mock()

        dialog = AddDownloadDialog(None, search_page)
        self.addCleanup(dialog.deleteLater)

        self.assertIs(dialog.search_page, search_page)
        self.assertIs(search_page.parent(), dialog)
        self.assertEqual(dialog.minimumWidth(), 760)
        self.assertEqual(dialog.minimumHeight(), 560)

    def test_closing_dialog_cancels_search_or_inspection_workers(self):
        search_page = QWidget()
        search_page.cancel_active_workers = Mock()
        dialog = AddDownloadDialog(None, search_page)
        self.addCleanup(dialog.deleteLater)

        dialog.close()

        search_page.cancel_active_workers.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
