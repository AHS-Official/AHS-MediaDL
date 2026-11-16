import os
import tempfile
import unittest
from unittest.mock import patch

try:
    from PyQt6.QtWidgets import QApplication

    from managers.settings_manager import SettingsManager
    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is not installed in this environment")
class TestSettingsManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.settings_file = os.path.join(self.temp_dir.name, "settings.json")
        self.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        self.temp_dir.cleanup()

    @patch("managers.settings_manager.get_data_path")
    def test_settings_defaults(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()

        self.assertEqual(mgr.get("theme"), "auto")
        self.assertEqual(mgr.get("language"), "system")
        self.assertEqual(mgr.get("concurrent_type"), "3")

    @patch("managers.settings_manager.get_data_path")
    def test_settings_save_and_load(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()

        mgr.set("theme", "dark")
        mgr.set("custom_concurrent_value", 5)

        # A new manager instance reloads persisted values from the same file.
        mgr2 = SettingsManager()
        self.assertIsNot(mgr, mgr2)

        self.assertEqual(mgr2.get("theme"), "dark")
        self.assertEqual(mgr2.get("custom_concurrent_value"), 5)

    @patch("managers.settings_manager.get_data_path")
    def test_each_settings_manager_has_independent_instance_state(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        first = SettingsManager()
        second = SettingsManager()

        self.assertIsNot(first, second)
        self.assertIsNot(first.data, second.data)
        self.assertIsNot(first.data["collected_links"], second.data["collected_links"])
        first.data["collected_links"].append("https://example.test/video")
        self.assertEqual(second.data["collected_links"], [])

    @patch("managers.settings_manager.get_data_path")
    def test_save_reports_success(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()

        mgr.set("theme", "dark", save_immediately=False)

        self.assertTrue(mgr.save())

    @patch("managers.settings_manager.get_data_path")
    def test_save_reports_failure_when_atomic_replace_fails(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()

        with patch("managers.settings_manager.os.replace", side_effect=OSError("disk full")):
            self.assertFalse(mgr.save())


if __name__ == "__main__":
    unittest.main()
