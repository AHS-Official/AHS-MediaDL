import unittest

from core.downloads.state import DownloadState
from gui.download_state import get_download_filter_category, is_download_card_finished


class TestDownloadCardFinishedState(unittest.TestCase):
    def test_active_download_is_not_finished(self):
        self.assertFalse(is_download_card_finished(DownloadState.DOWNLOADING))

    def test_paused_download_is_not_finished(self):
        self.assertFalse(is_download_card_finished(DownloadState.PAUSED))

    def test_completed_download_is_finished(self):
        self.assertTrue(is_download_card_finished(DownloadState.COMPLETED))

    def test_failed_download_is_finished_even_without_error_symbol(self):
        self.assertTrue(is_download_card_finished(DownloadState.FAILED))

    def test_cancelled_download_is_finished(self):
        self.assertTrue(is_download_card_finished(DownloadState.CANCELLED))

    def test_play_button_also_marks_a_finished_download(self):
        self.assertTrue(
            is_download_card_finished(DownloadState.COMPLETED, play_button_visible=True)
        )

    def test_display_text_does_not_determine_completion(self):
        self.assertFalse(is_download_card_finished("Download Completed"))
        self.assertFalse(is_download_card_finished("Download failed"))

    def test_button_visibility_is_used_only_as_legacy_fallback(self):
        self.assertTrue(is_download_card_finished(None, reload_button_visible=True))
        self.assertFalse(is_download_card_finished(None))



class TestDownloadFilterCategory(unittest.TestCase):
    def test_queued_and_paused_downloads_are_in_progress(self):
        for state in (DownloadState.QUEUED, DownloadState.PAUSED):
            with self.subTest(state=state):
                self.assertEqual(get_download_filter_category(state), "in_progress")

    def test_active_lifecycle_states_are_in_progress(self):
        for state in (
            DownloadState.INSPECTING,
            DownloadState.STARTING,
            DownloadState.DOWNLOADING,
            DownloadState.PROCESSING,
            DownloadState.RETRYING,
        ):
            with self.subTest(state=state):
                self.assertEqual(get_download_filter_category(state), "in_progress")

    def test_completed_downloads_use_completed_filter(self):
        self.assertEqual(get_download_filter_category(DownloadState.COMPLETED), "completed")

    def test_failed_and_cancelled_downloads_use_failed_filter(self):
        for state in (DownloadState.FAILED, DownloadState.CANCELLED):
            with self.subTest(state=state):
                self.assertEqual(get_download_filter_category(state), "failed")

    def test_legacy_button_state_is_used_only_without_lifecycle_state(self):
        self.assertEqual(get_download_filter_category(None, reload_button_visible=True), "failed")
        self.assertEqual(get_download_filter_category(None, open_button_visible=True), "completed")
        self.assertEqual(get_download_filter_category(None, play_button_visible=True), "completed")


if __name__ == "__main__":
    unittest.main()
