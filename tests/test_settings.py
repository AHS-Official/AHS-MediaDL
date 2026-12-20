import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

try:
    from PySide6.QtWidgets import QApplication

    from managers.settings_manager import SettingsManager

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is not installed in this environment")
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
        self.assertFalse(mgr.get("separate_audio_dir"))
        self.assertTrue(mgr.get("audio_dir"))
        self.assertEqual(mgr.get("filename_template"), "%(title)s.%(ext)s")
        self.assertEqual(mgr.get("concurrent_fragments"), 4)
        self.assertEqual(mgr.get("default_preset"), "best_video")
        self.assertTrue(mgr.get("create_playlist_folder"))
        self.assertTrue(mgr.get("number_playlist_items"))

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

    @patch("managers.settings_manager.get_data_path")
    def test_set_emits_only_when_a_value_changes(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()
        changes = []
        mgr.setting_changed.connect(lambda key, value: changes.append((key, value)))

        mgr.set("theme", "auto", save_immediately=False)
        mgr.set("theme", "dark", save_immediately=False)
        mgr.set("theme", "dark", save_immediately=False)

        self.assertEqual(changes, [("theme", "dark")])

    @patch("managers.settings_manager.get_data_path")
    def test_set_many_saves_once_and_emits_only_changed_values(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()
        changes = []
        mgr.setting_changed.connect(lambda key, value: changes.append((key, value)))

        with patch.object(mgr, "save", wraps=mgr.save) as save:
            mgr.set_many({"theme": "dark", "language": "en", "notifications": True})

        save.assert_called_once_with()
        self.assertEqual(changes, [("theme", "dark"), ("language", "en")])
        self.assertEqual(mgr.get("theme"), "dark")
        self.assertEqual(mgr.get("language"), "en")

    @patch("managers.settings_manager.get_data_path")
    def test_corrupt_settings_are_backed_up_and_defaults_are_restored(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        corrupt_content = '{"theme": '
        with open(self.settings_file, "w", encoding="utf-8") as settings_file:
            settings_file.write(corrupt_content)

        mgr = SettingsManager()

        self.assertEqual(mgr.get("theme"), "auto")
        with open(self.settings_file + ".bak", encoding="utf-8") as backup_file:
            self.assertEqual(backup_file.read(), corrupt_content)

    @patch("managers.settings_manager.get_data_path")
    def test_external_settings_update_is_loaded_on_next_read(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()

        with open(self.settings_file, "w", encoding="utf-8") as settings_file:
            json.dump({"theme": "light"}, settings_file)
        future_mtime = time.time() + 2
        os.utime(self.settings_file, (future_mtime, future_mtime))
        mgr._last_sync_check = 0

        self.assertEqual(mgr.get("theme"), "light")
        self.assertEqual(mgr.get("language"), "system")

    @patch("managers.settings_manager.get_data_path")
    def test_custom_download_directory_falls_back_to_last_save_directory(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()
        mgr.data.update(
            {
                "download_path_type": "custom",
                "custom_path": "/tmp/custom-media",
                "last_save_dir": "/tmp/default-media",
            }
        )

        self.assertEqual(mgr.get_current_download_dir(), "/tmp/custom-media")

        mgr.data["custom_path"] = ""
        self.assertEqual(mgr.get_current_download_dir(), "/tmp/default-media")

    @patch("managers.settings_manager.get_data_path")
    def test_save_retries_temporary_permission_errors(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()
        original_replace = os.replace
        attempts = 0

        def flaky_replace(source, destination):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise PermissionError("file is temporarily locked")
            return original_replace(source, destination)

        with (
            patch("managers.settings_manager.os.replace", side_effect=flaky_replace),
            patch("managers.settings_manager.time.sleep"),
        ):
            self.assertTrue(mgr.save())

        self.assertEqual(attempts, 3)

    @patch("managers.settings_manager.get_data_path")
    def test_save_returns_false_after_permission_retries_are_exhausted(self, mock_get_path):
        mock_get_path.return_value = self.settings_file
        mgr = SettingsManager()

        with (
            patch(
                "managers.settings_manager.os.replace",
                side_effect=PermissionError("file remains locked"),
            ) as replace,
            patch("managers.settings_manager.time.sleep"),
        ):
            self.assertFalse(mgr.save())

        self.assertEqual(replace.call_count, 3)


if __name__ == "__main__":
    unittest.main()
