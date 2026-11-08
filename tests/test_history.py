import os
import unittest
import tempfile
from unittest.mock import patch
from managers.history_manager import HistoryManager


class TestHistoryManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = self.temp_dir.name

    def tearDown(self):
        self.temp_dir.cleanup()

    @patch("managers.history_manager.get_data_path")
    def test_history_add_and_load(self, mock_get_path):
        mock_get_path.return_value = self.tmp_path
        hm = HistoryManager()

        hm.add_to_history("Test Video", "10:00", "50 MB", "http://youtube.com/test", "video")

        history = hm.load_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["title"], "Test Video")
        self.assertEqual(history[0]["size"], "50 MB")

    @patch("managers.history_manager.get_data_path")
    def test_history_remove(self, mock_get_path):
        mock_get_path.return_value = self.tmp_path
        hm = HistoryManager()

        hm.add_to_history("Video 1", "05:00", "10 MB", "url1", "video")
        hm.add_to_history("Video 2", "15:00", "20 MB", "url2", "audio")

        history = hm.load_history()
        self.assertEqual(len(history), 2)

        # Remove the first item in the loaded list (Video 2 because it's sorted desc by date/id)
        hm.remove_entries([history[0]])
        history_after = hm.load_history()

        self.assertEqual(len(history_after), 1)
        self.assertEqual(history_after[0]["title"], "Video 1")


if __name__ == "__main__":
    unittest.main()
