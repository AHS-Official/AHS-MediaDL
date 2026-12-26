"""Structural and workflow tests for the standalone add-download dialog."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QDialog, QWidget

    from gui.components.dialogs.add_download_dialog import AddDownloadDialog
    from gui.components.dialogs.advanced_download_dialogs import (
        FormatOptionsDialog,
        PlaylistOptionsDialog,
    )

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
        self.host.settings_manager.get.side_effect = lambda _key, default=None: default
        self.host.theme_manager = None

    def create_dialog(self):
        dialog = AddDownloadDialog(self.host)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_dialog_uses_compact_responsive_size_and_stack_pages(self):
        dialog = self.create_dialog()

        self.assertFalse(hasattr(dialog, "search_page"))
        self.assertEqual(dialog.content_stack.count(), 2)
        self.assertIs(dialog.content_stack.widget(0), dialog.input_page)
        self.assertIs(dialog.content_stack.widget(1), dialog.status_page)
        self.assertIs(dialog.content_stack.currentWidget(), dialog.input_page)
        self.assertLessEqual(dialog.width(), 680)
        self.assertLessEqual(dialog.minimumWidth(), 550)
        self.assertGreaterEqual(dialog.height(), 420)

    def test_dialog_uses_frameless_header_with_close_only(self):
        from PySide6.QtCore import Qt

        dialog = self.create_dialog()

        self.assertEqual(dialog.objectName(), "AddDownloadDialog")
        self.assertTrue(bool(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint))
        self.assertEqual(dialog.title_label.objectName(), "AddDownloadTitle")
        self.assertEqual(dialog.subtitle_label.objectName(), "AddDownloadSubtitle")
        self.assertEqual(dialog.close_button.objectName(), "AddDownloadClose")
        self.assertFalse(dialog.header.isHidden())
        self.assertFalse(dialog.close_button.isHidden())
        self.assertFalse(dialog.icon_well.isHidden())
        self.assertFalse(dialog.subtitle_label.isHidden())
        self.assertTrue(dialog.back_button.isHidden())

    def test_dialog_can_retranslate_and_refresh_its_theme(self):
        dialog = self.create_dialog()

        dialog.retranslate_ui()
        dialog.update_theme()

        self.assertEqual(dialog.windowTitle(), dialog.title_label.text())
        self.assertTrue(dialog.title_label.styleSheet())
        self.assertTrue(dialog.close_button.styleSheet())
        self.assertTrue(dialog.input_page.download_button.styleSheet())
        self.assertTrue(dialog.input_page.preview_button.styleSheet())

    def test_single_url_submission_starts_inspection_and_disables_buttons(self):
        dialog = self.create_dialog()
        worker = object()
        dialog.inspection_workflow_controller.start_inspection = Mock(return_value=worker)

        dialog._on_submit(
            ["https://www.youtube.com/watch?v=example"],
            {"intent": "preview", "mode": "video", "input_mode": "single"},
        )

        dialog.inspection_workflow_controller.start_inspection.assert_called_once_with(
            "https://www.youtube.com/watch?v=example"
        )
        self.assertIs(dialog.content_stack.currentWidget(), dialog.status_page)
        self.assertFalse(dialog.back_button.isHidden())
        self.assertFalse(dialog.input_page.download_button.isEnabled())
        self.assertFalse(dialog.input_page.preview_button.isEnabled())

    def test_multiple_url_submission_passes_a_list_to_inspection(self):
        dialog = self.create_dialog()
        dialog.inspection_workflow_controller.start_inspection = Mock(return_value=object())
        urls = ["https://example.com/one", "https://example.com/two"]

        dialog._on_submit(
            urls,
            {"intent": "preview", "mode": "video", "input_mode": "multi"},
        )

        dialog.inspection_workflow_controller.start_inspection.assert_called_once_with(urls)

    def test_preview_mounts_single_options_inline_without_exec_dialog(self):
        dialog = self.create_dialog()
        url = "https://www.youtube.com/watch?v=example"
        dialog._inspection_target = url
        dialog._quick_options = None
        dialog._pending_options = {
            "intent": "preview",
            "download_subtitles": True,
            "embed_thumbnail": False,
            "embed_metadata": True,
        }
        format_options = [
            {"has_video": True, "has_audio": False, "format_id": "v1080", "height": 1080},
            {"has_video": False, "has_audio": True, "format_id": "a128", "abr": 128},
        ]

        with patch.object(QDialog, "exec", side_effect=AssertionError("exec must not be called")):
            dialog._open_single_options(
                "Sample Video",
                125,
                b"",
                {"en": {"type": "Manual"}},
                {"format_options": format_options},
            )

        preview_widget = dialog.content_stack.currentWidget()
        self.assertIs(preview_widget, dialog._preview_page)
        self.assertTrue(preview_widget.embedded)
        self.assertFalse(preview_widget.isModal())
        self.assertTrue(preview_widget.subtitles_enabled.isChecked())
        self.assertFalse(preview_widget.embed_thumbnail.isChecked())
        self.assertTrue(preview_widget.embed_metadata.isChecked())

        # Going back preserves input state and cached preview page
        dialog.input_page.url_entry.setText(url)
        dialog.input_page.quality_combo.setCurrentIndex(
            dialog.input_page.quality_combo.findData(720)
        )
        dialog.show_input_page(clear_input=False)
        self.assertIs(dialog.content_stack.currentWidget(), dialog.input_page)
        self.assertEqual(dialog.input_page.url_entry.text(), url)
        self.assertEqual(dialog.input_page.quality_combo.currentData(), 720)
        self.assertIsNotNone(dialog._preview_page)

    def test_preview_mounts_playlist_options_inline_without_exec_dialog(self):
        dialog = self.create_dialog()
        url = "https://www.youtube.com/playlist?list=PL123"
        dialog._inspection_target = url
        dialog._quick_options = None
        dialog._pending_options = {
            "intent": "preview",
            "download_subtitles": True,
            "embed_thumbnail": True,
            "embed_metadata": False,
        }
        entries = [
            {"title": "Episode 1", "url": "https://example.com/1", "duration": 60},
            {"title": "Episode 2", "url": "https://example.com/2", "duration": 90},
        ]

        with patch.object(QDialog, "exec", side_effect=AssertionError("exec must not be called")):
            dialog._open_playlist_options("My Playlist", b"", entries)

        preview_widget = dialog.content_stack.currentWidget()
        self.assertIs(preview_widget, dialog._preview_page)
        self.assertTrue(preview_widget.embedded)
        self.assertTrue(preview_widget.playlist_subtitles_enabled.isChecked())
        self.assertTrue(preview_widget.embed_thumbnail.isChecked())
        self.assertFalse(preview_widget.embed_metadata.isChecked())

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

    def test_quick_video_quality_falls_back_cleanly_when_requested_height_missing(self):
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
                {"has_video": True, "has_audio": False, "format_id": "v720", "height": 720},
                {"has_video": True, "has_audio": False, "format_id": "v480", "height": 480},
            ]
            video_combo = Combo(["bestvideo", "none", "v720", "v480"])
            audio_combo = Combo(["bestaudio", "none"])

        dialog = self.create_dialog()
        dialog._quick_options = {"mode": "video", "video_quality": 2160}

        options = Options()
        self.assertTrue(dialog._apply_quick_single_options(options))
        self.assertEqual(options.video_combo.current, "v720")
        self.assertEqual(options.audio_combo.current, "bestaudio")

    def test_quick_audio_only_selects_audio_extraction_path(self):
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
            ]
            video_combo = Combo(["bestvideo", "none"])
            audio_combo = Combo(["bestaudio", "none", "a160"])

        dialog = self.create_dialog()
        dialog._quick_options = {"mode": "audio", "audio_quality": "best"}
        options = Options()

        self.assertTrue(dialog._apply_quick_single_options(options))
        self.assertEqual(options.video_combo.current, "none")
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

    def test_quick_download_single_url_queues_immediately_without_inspect_page(self):
        self.host.download_controller = Mock()
        self.host.page_downloads = Mock()
        self.host.download_manager = Mock()
        dialog = self.create_dialog()
        dialog.inspection_workflow_controller.start_inspection = Mock()
        dialog.accept = Mock()

        url = "https://www.youtube.com/watch?v=fast123"
        dialog._on_submit(
            [url],
            {
                "intent": "download",
                "mode": "video",
                "input_mode": "single",
                "video_quality": 720,
                "download_subtitles": True,
                "embed_thumbnail": False,
                "embed_metadata": True,
            },
        )

        dialog.inspection_workflow_controller.start_inspection.assert_not_called()
        self.assertIsNot(dialog.content_stack.currentWidget(), dialog.status_page)
        self.host.download_controller.create_download_card.assert_called_once()
        kwargs = self.host.download_controller.create_download_card.call_args.kwargs
        self.assertEqual(kwargs["url"], url)
        self.assertEqual(
            kwargs["format_code"],
            "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        )
        self.assertEqual(kwargs["media_type"], "video")
        self.assertTrue(kwargs["is_playlist_sub"])
        self.assertTrue(kwargs["download_options"]["resolve_metadata_in_queue"])
        self.assertFalse(kwargs["download_options"]["embed_thumbnail"])
        self.assertTrue(kwargs["download_options"]["embed_metadata"])
        self.assertIn("playlist_subtitle_policy", kwargs["download_options"])
        self.host.download_manager.process_queue.assert_called_once_with()
        dialog.accept.assert_called_once_with()

    def test_quick_download_multiple_urls_audio_queues_all_without_inspect_page(self):
        self.host.download_controller = Mock()
        self.host.page_downloads = Mock()
        self.host.download_manager = Mock()
        dialog = self.create_dialog()
        dialog.inspection_workflow_controller.start_inspection = Mock()
        dialog.accept = Mock()

        urls = ["https://example.com/a", "https://example.com/b"]
        dialog._on_submit(
            urls,
            {
                "intent": "download",
                "mode": "audio",
                "input_mode": "multi",
                "video_quality": None,
                "download_subtitles": False,
                "embed_thumbnail": True,
                "embed_metadata": True,
            },
        )

        dialog.inspection_workflow_controller.start_inspection.assert_not_called()
        self.assertEqual(self.host.download_controller.create_download_card.call_count, 2)
        for call, expected_url in zip(
            self.host.download_controller.create_download_card.call_args_list,
            urls,
            strict=True,
        ):
            self.assertEqual(call.kwargs["url"], expected_url)
            self.assertEqual(call.kwargs["media_type"], "audio")
            self.assertEqual(call.kwargs["format_code"], "audio:bestaudio:m4a:128")
        self.host.download_manager.process_queue.assert_called_once_with()
        dialog.accept.assert_called_once_with()


    def test_quick_downloads_choose_unique_placeholder_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = {
                "download_path_type": "custom",
                "custom_path": directory,
                "video_container": "mp4",
            }
            self.host.settings_manager.get.side_effect = lambda key, default=None: (
                settings.get(key, default)
            )
            for filename in ("download_1.mp4", "download_2.mp4"):
                with open(os.path.join(directory, filename), "w", encoding="utf-8"):
                    pass

            dialog = self.create_dialog()
            dialog._queue_jobs = Mock()
            dialog._enqueue_quick_downloads(
                ["https://example.test/one", "https://example.test/two"],
                {"mode": "video"},
            )

            jobs = dialog._queue_jobs.call_args.args[0]
            self.assertEqual(
                [job["save_path"] for job in jobs],
                [
                    os.path.join(directory, "download_1_1.mp4"),
                    os.path.join(directory, "download_2_1.mp4"),
                ],
            )


    def test_playlist_quick_options_use_shared_format_selectors(self):
        cases = (
            (
                {"mode": "video", "video_quality": "worst"},
                "worstvideo+worstaudio/worst",
            ),
            (
                {"mode": "video", "video_quality": 720},
                "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
            ),
            (
                {"mode": "audio", "audio_quality": "worst"},
                "audio:worstaudio:m4a:128",
            ),
        )
        for options, expected_format in cases:
            with self.subTest(options=options):
                dialog = PlaylistOptionsDialog(
                    self.host,
                    "https://example.test/playlist",
                    "Example playlist",
                    b"",
                    [],
                    parent=self.host,
                )
                self.addCleanup(dialog.deleteLater)
                dialog.apply_quick_options(options)
                self.assertEqual(
                    dialog.preset_combo.currentData()["format_code"],
                    expected_format,
                )


    def test_queue_download_payload_normalizes_single_playlist_and_multi_url_jobs(self):
        single_job = {"url": "https://example.test/video", "title": "Video"}
        playlist_jobs = [
            {"url": "https://example.test/one", "title": "One"},
            {"url": "https://example.test/two", "title": "Two"},
        ]
        cases = (
            (single_job, [single_job], False),
            ({"jobs": playlist_jobs}, playlist_jobs, True),
            (
                {"jobs": playlist_jobs, "multi_url": True},
                playlist_jobs,
                False,
            ),
        )
        for payload, expected_jobs, expected_is_playlist in cases:
            with self.subTest(payload=payload):
                dialog = self.create_dialog()
                dialog._queue_jobs = Mock()
                pixmap = object()
                with patch.object(
                    dialog,
                    "_pixmap_from_data",
                    return_value=pixmap,
                ) as pixmap_factory:
                    dialog._queue_download_payload(
                        payload,
                        b"thumbnail",
                        is_playlist=True,
                    )

                pixmap_factory.assert_called_once_with(b"thumbnail")
                dialog._queue_jobs.assert_called_once_with(
                    expected_jobs,
                    pixmap,
                    is_playlist=expected_is_playlist,
                )

    def test_queue_download_payload_returns_to_input_when_payload_is_empty(self):
        dialog = self.create_dialog()
        dialog.show_input_page = Mock()

        dialog._queue_download_payload(None, b"")

        dialog.show_input_page.assert_called_once_with(clear_input=False)


    def test_single_and_playlist_advanced_tabs_share_the_same_settings_controls(self):
        settings = {
            "video_container": "mkv",
            "audio_container": "opus",
            "embed_subtitles": True,
            "external_sub_format": "ass",
            "audio_sub_format": "vtt",
            "embed_audio_sub": False,
            "autoplay_subtitles": True,
        }
        self.host.settings_manager.get.side_effect = lambda key, default=None: settings.get(
            key, default
        )

        dialogs = [
            FormatOptionsDialog(
                self.host,
                "https://example.test/video",
                "Example video",
                120,
                b"",
                [],
                {},
                {},
                parent=self.host,
            ),
            PlaylistOptionsDialog(
                self.host,
                "https://example.test/playlist",
                "Example playlist",
                b"",
                [],
                parent=self.host,
            ),
        ]
        for dialog in dialogs:
            self.addCleanup(dialog.deleteLater)

        for dialog in dialogs:
            with self.subTest(dialog=type(dialog).__name__):
                self.assertEqual(dialog.video_container.currentData(), "mkv")
                self.assertEqual(dialog.audio_container.currentData(), "opus")
                self.assertTrue(dialog.embed_subtitles.isChecked())
                self.assertEqual(dialog.external_subtitle_format.currentData(), "ass")
                self.assertEqual(dialog.audio_subtitle_format.currentData(), "vtt")
                self.assertFalse(dialog.embed_audio_lyrics.isChecked())
                self.assertTrue(dialog.autoplay_subtitles.isChecked())
                self.assertTrue(dialog.embed_metadata.isChecked())
                self.assertTrue(dialog.embed_thumbnail.isChecked())

        self.assertTrue(hasattr(dialogs[1], "create_playlist_folder"))
        self.assertTrue(hasattr(dialogs[1], "number_items"))

if __name__ == "__main__":
    unittest.main()
