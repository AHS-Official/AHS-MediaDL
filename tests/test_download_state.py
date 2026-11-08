import unittest

from utils.download_state import is_download_card_finished


class TestDownloadCardFinishedState(unittest.TestCase):

    def test_active_download_is_not_finished(self):
        self.assertFalse(is_download_card_finished("Downloading • 42%"))

    def test_paused_download_is_not_finished(self):
        self.assertFalse(is_download_card_finished("⏸️ Paused"))

    def test_completed_download_is_finished(self):
        self.assertTrue(
            is_download_card_finished("Download Completed", open_button_visible=True)
        )

    def test_failed_download_is_finished_even_without_error_symbol(self):
        self.assertTrue(
            is_download_card_finished("Connection lost", reload_button_visible=True)
        )

    def test_cancelled_download_is_finished(self):
        self.assertTrue(is_download_card_finished("❌ Canceled"))

    def test_play_button_also_marks_a_finished_download(self):
        self.assertTrue(
            is_download_card_finished("Download Completed", play_button_visible=True)
        )


if __name__ == "__main__":
    unittest.main()
