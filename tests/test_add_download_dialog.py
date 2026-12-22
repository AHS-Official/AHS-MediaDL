"""Structural and workflow tests for the standalone add-download dialog."""

import os
import unittest
from unittest.mock import Mock, patch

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
        dialog.inspection_workflow_controller.start_inspection = Mock(return_value=worker)

        dialog._on_submit(
            ["https://www.youtube.com/watch?v=example"],
            {"mode": "scan", "input_mode": "single"},
        )

        dialog.inspection_workflow_controller.start_inspection.assert_called_once_with(
            "https://www.youtube.com/watch?v=example"
        )
        self.assertIs(dialog.content_stack.currentWidget(), dialog.status_page)
        self.assertFalse(dialog.back_button.isHidden())

    def test_multiple_url_submission_passes_a_list_to_inspection(self):
        dialog = self.create_dialog()
        dialog.inspection_workflow_controller.start_inspection = Mock(return_value=object())
        urls = ["https://example.com/one", "https://example.com/two"]

        dialog._on_submit(
            urls,
            {"mode": "scan", "input_mode": "multi"},
        )

        dialog.inspection_workflow_controller.start_inspection.assert_called_once_with(urls)


    def test_prepare_single_url_asks_before_separating_video_and_playlist(self):
        video_button = object()
        playlist_button = object()
        cancel_button = object()
        url = (
            "https://www.youtube.com/watch?list=PL123&feature=share"
            "&v=video456&t=90"
        )

        with patch(
            "gui.components.dialogs.add_download_dialog.QMessageBox"
        ) as message_box_class:
            message_box = message_box_class.return_value
            message_box.addButton.side_effect = [
                playlist_button,
                video_button,
                cancel_button,
            ]
            message_box.clickedButton.return_value = video_button

            result = AddDownloadDialog._prepare_single_url(url, self.host)

        self.assertEqual(
            result,
            "https://www.youtube.com/watch?feature=share&v=video456&t=90",
        )
        message_box.exec.assert_called_once_with()

    def test_prepare_single_url_canonicalizes_playlist_selection(self):
        video_button = object()
        playlist_button = object()
        cancel_button = object()
        url = "https://youtu.be/video456?list=RD123"

        with patch(
            "gui.components.dialogs.add_download_dialog.QMessageBox"
        ) as message_box_class:
            message_box = message_box_class.return_value
            message_box.addButton.side_effect = [
                playlist_button,
                video_button,
                cancel_button,
            ]
            message_box.clickedButton.return_value = playlist_button

            result = AddDownloadDialog._prepare_single_url(url, self.host)

        self.assertEqual(result, "https://www.youtube.com/playlist?list=RD123")

    def test_prepare_single_url_cancel_keeps_the_user_on_input_page(self):
        video_button = object()
        playlist_button = object()
        cancel_button = object()
        url = "https://www.youtube.com/watch?v=video456&list=PL123"

        with patch(
            "gui.components.dialogs.add_download_dialog.QMessageBox"
        ) as message_box_class:
            message_box = message_box_class.return_value
            message_box.addButton.side_effect = [
                playlist_button,
                video_button,
                cancel_button,
            ]
            message_box.clickedButton.return_value = cancel_button

            result = AddDownloadDialog._prepare_single_url(url, self.host)

        self.assertIsNone(result)

    def test_prepare_single_url_preserves_short_link_parameters_without_playlist(self):
        url = "https://youtu.be/video456?si=share&t=90"
        self.assertEqual(AddDownloadDialog._prepare_single_url(url, self.host), url)

    def test_quick_video_quality_selects_the_best_available_stream_under_limit(self):
        class Combo:
            def __init__(self, values):
                self.values = list(values)
                self.current = None

            def findData(self, value):
                try:
                    return self.values.index(value)
                except ValueError:
                    return -1

            def setCurrentIndex(self, index):
                self.current = self.values[index]

        class Options:
            format_options = [
                {"has_video": True, "has_audio": False, "format_id": "v1080", "height": 1080},
                {"has_video": True, "has_audio": False, "format_id": "v720", "height": 720},
                {"has_video": True, "has_audio": False, "format_id": "v480", "height": 480},
            ]
            video_combo = Combo(["bestvideo", "none", "v1080", "v720", "v480"])
            audio_combo = Combo(["bestaudio", "none"])

        dialog = self.create_dialog()
        dialog._quick_options = {"mode": "video", "video_quality": 720}

        options = Options()
        self.assertTrue(dialog._apply_quick_single_options(options))
        self.assertEqual(options.video_combo.current, "v720")
        self.assertEqual(options.audio_combo.current, "bestaudio")

    def test_quick_audio_worst_selects_the_lowest_available_bitrate(self):
        class Combo:
            def __init__(self, values):
                self.values = list(values)
                self.current = None

            def findData(self, value):
                try:
                    return self.values.index(value)
                except ValueError:
                    return -1

            def setCurrentIndex(self, index):
                self.current = self.values[index]

        class Options:
            format_options = [
                {"has_video": False, "has_audio": True, "format_id": "a160", "abr": 160},
                {"has_video": False, "has_audio": True, "format_id": "a96", "abr": 96},
            ]
            video_combo = Combo(["bestvideo", "none"])
            audio_combo = Combo(["bestaudio", "none", "a160", "a96"])

        dialog = self.create_dialog()
        dialog._quick_options = {"mode": "audio", "audio_quality": "worst"}
        options = Options()

        self.assertTrue(dialog._apply_quick_single_options(options))
        self.assertEqual(options.video_combo.current, "none")
        self.assertEqual(options.audio_combo.current, "a96")

    def test_closing_dialog_cancels_inspection_workers(self):
        dialog = self.create_dialog()
        dialog.inspection_workflow_controller.cancel_active_workers = Mock()

        dialog.close()

        dialog.inspection_workflow_controller.cancel_active_workers.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
