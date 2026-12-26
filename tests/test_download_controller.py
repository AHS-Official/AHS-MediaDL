"""Unit tests for the GUI download orchestration controller."""

import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from gui.controllers.download_controller import DownloadController
from utils.locales import tr


class FakeSignal:
    def __init__(self):
        self.callback = None

    def connect(self, callback):
        self.callback = callback


class FakeButton:
    def __init__(self):
        self.clicked = FakeSignal()


class FakeDownloadCard:
    def __init__(self, title, thumbnail_pixmap, save_path, theme_manager=None):
        self.title = title
        self.thumbnail_pixmap = thumbnail_pixmap
        self.save_path = save_path
        self.theme_manager = theme_manager
        self.btn_reload = FakeButton()
        self.completion_reached = FakeSignal()

    def attach_worker(self, worker):
        self.worker = worker

    def reset_for_retry(self):
        self.reset_called = True

    def update_status(self, status):
        self.status = status


class TestDownloadController(unittest.TestCase):
    def test_create_download_card_connects_and_enqueues_worker(self):
        card_module = ModuleType("gui.components.cards")
        card_module.DownloadCard = FakeDownloadCard

        downloader_module = ModuleType("gui.workers.download_worker")
        downloader_module.DownloadWorker = MagicMock(name="DownloadWorker")
        app = MagicMock()
        controller = DownloadController(app)

        with patch.dict(
            "sys.modules",
            {
                "gui.components.cards": card_module,
                "gui.workers.download_worker": downloader_module,
            },
        ):
            card, worker = controller.create_download_card(
                url="https://example.test/video",
                title="Example video",
                format_code="best",
                save_path="/tmp/example.mp4",
                thumbnail_url="https://example.test/thumb.jpg",
            )

        self.assertIsInstance(card, FakeDownloadCard)
        self.assertIs(card.worker, worker)
        self.assertEqual(card.thumbnail_url, "https://example.test/thumb.jpg")
        self.assertIs(card.theme_manager, app.theme_manager)
        self.assertEqual(card.status, tr("status_waiting_queue"))
        app.cards_layout.insertWidget.assert_called_once_with(0, card)
        app.download_manager.add_worker.assert_called_once_with(worker)
        self.assertIsNotNone(card.btn_reload.clicked.callback)
        card.btn_reload.clicked.callback(False)
        self.assertTrue(card.reset_called)
        app.download_manager.restart_download.assert_called_once_with(
            worker,
            "https://example.test/video",
            "best",
            "/tmp/example.mp4",
            None,
            False,
            "https://example.test/thumb.jpg",
        )
        self.assertIs(card.worker, app.download_manager.restart_download.return_value)
        downloader_module.DownloadWorker.assert_called_once_with(
            "https://example.test/video",
            "best",
            "/tmp/example.mp4",
            sub_lang=None,
            is_playlist_sub=False,
            thumbnail_url="https://example.test/thumb.jpg",
            settings=app.settings_manager,
        )

    def test_failed_and_cancelled_attempts_are_persisted_once(self):
        history_manager = MagicMock()
        history_page = MagicMock()
        app = SimpleNamespace(
            history_manager=history_manager,
            page_history=history_page,
        )
        controller = DownloadController(app)

        for status in ("failed", "cancelled"):
            worker = SimpleNamespace(
                save_path="",
                url=f"https://example.test/{status}",
                error_message="network unavailable" if status == "failed" else "",
            )
            card = SimpleNamespace(
                worker=worker,
                url=worker.url,
                title_label=SimpleNamespace(_full_text=f"{status.title()} example"),
                duration="01:00",
                media_type="video",
                has_real_thumbnail=False,
                save_path="",
            )

            controller._record_terminal_download_state(card, worker, status)
            controller._record_terminal_download_state(card, worker, status)

        self.assertEqual(history_manager.add_to_history.call_count, 2)
        self.assertEqual(
            [call.kwargs["status"] for call in history_manager.add_to_history.call_args_list],
            ["failed", "cancelled"],
        )
        self.assertEqual(
            history_manager.add_to_history.call_args_list[0].kwargs["error_message"],
            "network unavailable",
        )
        self.assertEqual(history_page.add_history_item.call_count, 2)

    def test_completed_download_uses_shared_history_persistence_and_notifies(self):
        history_manager = MagicMock()
        history_manager.add_to_history.return_value = 42
        history_page = MagicMock()
        show_notification = MagicMock()
        app = SimpleNamespace(
            history_manager=history_manager,
            page_history=history_page,
            show_notification=show_notification,
        )
        controller = DownloadController(app)
        pixmap = object()
        worker = SimpleNamespace(
            save_path="/tmp/example.mp4",
            url="https://example.test/video",
        )
        card = SimpleNamespace(
            worker=worker,
            url=worker.url,
            save_path=worker.save_path,
            title_label=SimpleNamespace(_full_text="Successful example"),
            duration="02:30",
            media_type="video",
            set_completed_size=MagicMock(),
            thumb_label=SimpleNamespace(pixmap=MagicMock(return_value=pixmap)),
        )

        with (
            patch("gui.controllers.download_controller.os.path.exists", return_value=True),
            patch("gui.controllers.download_controller.os.path.getsize", return_value=1536),
            patch.object(controller, "_save_completion_thumbnail", return_value="/tmp/thumb.png"),
        ):
            controller._record_completed_download(card, worker)

        history_manager.add_to_history.assert_called_once_with(
            "Successful example",
            "02:30",
            "1.5 KB",
            "https://example.test/video",
            "video",
            thumb_path="/tmp/thumb.png",
            save_path="/tmp/example.mp4",
        )
        history_record = history_page.add_history_item.call_args.args[0]
        self.assertEqual(history_record["id"], 42)
        self.assertEqual(history_record["status"], "completed")
        self.assertEqual(history_record["error_message"], "")
        self.assertEqual(history_record["thumb_path"], "/tmp/thumb.png")
        card.set_completed_size.assert_called_once_with("1.5 KB")
        show_notification.assert_called_once_with(
            tr("status_done"), "Successful example", pixmap
        )

    def test_reload_download_resets_card_and_restarts_worker(self):
        app = MagicMock()
        controller = DownloadController(app)
        old_worker = object()
        new_worker = object()
        card = FakeDownloadCard("Example", None, "/tmp/example.mp4")
        card.worker = old_worker
        card.thumbnail_url = "https://example.test/thumb.jpg"
        app.download_manager.restart_download.return_value = new_worker

        result = controller.reload_download(
            card,
            "https://example.test/video",
            "best",
            "/tmp/example.mp4",
            "ar",
            True,
        )

        self.assertIs(result, new_worker)
        self.assertTrue(card.reset_called)
        self.assertIs(card.worker, new_worker)
        app.download_manager.restart_download.assert_called_once_with(
            old_worker,
            "https://example.test/video",
            "best",
            "/tmp/example.mp4",
            "ar",
            True,
            "https://example.test/thumb.jpg",
        )


if __name__ == "__main__":
    unittest.main()
