import os
import unittest
import tempfile
from unittest.mock import patch

try:
    from PyQt6.QtCore import QCoreApplication
    from managers.settings_manager import SettingsManager
    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is not installed in this environment")
class TestSettingsManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.settings_file = os.path.join(self.temp_dir.name, "settings.json")
        SettingsManager._instance = None
        SettingsManager._initialized = False
        self.app = QCoreApplication.instance() or QCoreApplication([])

    def tearDown(self):
        SettingsManager._instance = None
        SettingsManager._initialized = False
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

        # Re-instantiate to simulate application restart
        SettingsManager._instance = None
        SettingsManager._initialized = False
        mgr2 = SettingsManager()

        self.assertEqual(mgr2.get("theme"), "dark")
        self.assertEqual(mgr2.get("custom_concurrent_value"), 5)


if __name__ == "__main__":
    unittest.main()
