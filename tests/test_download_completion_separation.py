"""Regression tests for keeping completion side effects out of DownloadCard."""

import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from gui.controllers.download_controller import DownloadController
from utils.locales import tr

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeSignal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()


class FakePixmap:
    def __init__(self):
        self.saved_paths = []

    def isNull(self):
        return False

    def save(self, path, image_format):
        self.saved_paths.append((path, image_format))
        Path(path).write_bytes(b"thumbnail")
        return True


class FakeLabel:
    def __init__(self, text=""):
        self._full_text = text
        self._pixmap = FakePixmap()

    def text(self):
        return self._full_text

    def pixmap(self):
        return self._pixmap


class FakeCard:
    def __init__(self, worker, save_path):
        self.worker = worker
        self.save_path = save_path
        self.url = "https://example.test/media"
        self.duration = "03:21"
        self.media_type = "video"
        self.title_label = FakeLabel("Example media")
        self.thumb_label = FakeLabel()
        self.has_real_thumbnail = True
        self.completion_reached = FakeSignal()
        self.completed_size = None

    def set_completed_size(self, value):
        self.completed_size = value


class TestDownloadCompletionSeparation(unittest.TestCase):
    def test_completion_is_recorded_once_by_controller(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media_path = Path(temp_dir) / "example.mp4"
            media_path.write_bytes(b"x" * 1536)

            worker = MagicMock()
            worker.save_path = str(media_path)
            worker.url = "https://example.test/media"
            worker._completion_recorded = False
            card = FakeCard(worker, str(media_path))

            app = MagicMock()
            app.history_manager.add_to_history.return_value = 42
            controller = DownloadController(app)
            controller._connect_completion_handling(card)

            with patch(
                "gui.controllers.download_controller.get_data_path",
                side_effect=lambda relative: str(Path(temp_dir) / relative),
            ):
                card.completion_reached.emit()
                card.completion_reached.emit()

            app.history_manager.add_to_history.assert_called_once_with(
                "Example media",
                "03:21",
                "1.5 KB",
                "https://example.test/media",
                "video",
                thumb_path=app.page_history.add_history_item.call_args.args[0]["thumb_path"],
                save_path=str(media_path),
            )
            app.page_history.add_history_item.assert_called_once()
            app.show_notification.assert_called_once_with(
                tr("status_done"),
                "Example media",
                card.thumb_label.pixmap(),
            )
            self.assertEqual(card.completed_size, "1.5 KB")
            item = app.page_history.add_history_item.call_args.args[0]
            self.assertEqual(item["id"], 42)
            self.assertEqual(item["duration"], "03:21")
            self.assertTrue(Path(item["thumb_path"]).is_file())
            self.assertTrue(worker._completion_recorded)

    def test_completion_without_thumbnail_keeps_empty_thumbnail_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media_path = Path(temp_dir) / "example.mp4"
            media_path.write_bytes(b"media")
            worker = MagicMock()
            worker._completion_recorded = False
            card = FakeCard(worker, str(media_path))
            card.has_real_thumbnail = False
            app = MagicMock()
            controller = DownloadController(app)

            with patch(
                "gui.controllers.download_controller.get_data_path",
                side_effect=lambda relative: str(Path(temp_dir) / relative),
            ):
                controller._record_completed_download(card, worker)

            item = app.page_history.add_history_item.call_args.args[0]
            self.assertEqual(item["thumb_path"], "")

    def test_download_card_completion_handler_is_presentation_only(self):
        source = (PROJECT_ROOT / "gui/components/download_card.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        card_class = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "DownloadCard"
        )
        completed_method = next(
            node
            for node in card_class.body
            if isinstance(node, ast.FunctionDef) and node.name == "_show_completed_state"
        )
        calls = {
            node.func.attr
            for node in ast.walk(completed_method)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        forbidden = {
            "add_to_history",
            "add_history_item",
            "show_notification",
            "get_data_path",
            "getsize",
            "makedirs",
        }
        self.assertTrue(calls.isdisjoint(forbidden), calls & forbidden)
        source_names = {
            node.id for node in ast.walk(completed_method) if isinstance(node, ast.Name)
        }
        self.assertNotIn("hashlib", source_names)

        state_method = next(
            node
            for node in card_class.body
            if isinstance(node, ast.FunctionDef) and node.name == "update_download_state"
        )
        self.assertTrue(
            any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "emit"
                for node in ast.walk(state_method)
            ),
            "DownloadCard must publish completion after rendering the completed state.",
        )

    def test_history_page_can_insert_an_already_persisted_item(self):
        source = (PROJECT_ROOT / "gui/pages/history_page.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        history_class = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "HistoryPage"
        )
        method = next(
            node
            for node in history_class.body
            if isinstance(node, ast.FunctionDef) and node.name == "add_history_item"
        )
        calls = {
            node.func.attr
            for node in ast.walk(method)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        self.assertIn("_create_history_card", calls)
        self.assertNotIn("add_to_history", calls)
        names = {node.id for node in ast.walk(method) if isinstance(node, ast.Name)}
        self.assertNotIn("history_manager", names)
        self.assertNotIn(
            "add_to_history",
            {node.name for node in history_class.body if isinstance(node, ast.FunctionDef)},
        )


if __name__ == "__main__":
    unittest.main()
