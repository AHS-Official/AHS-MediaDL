"""Behavior tests for SQLite-backed download history and legacy migration."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from managers.history_manager import HistoryManager


class TestHistoryManager(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = self.temp_dir.name

    def tearDown(self):
        self.temp_dir.cleanup()

    def _create_manager(self):
        with patch("managers.history_manager.get_data_path", return_value=self.tmp_path):
            return HistoryManager()

    def test_history_add_and_load(self):
        hm = self._create_manager()

        hm.add_to_history("Test Video", "10:00", "50 MB", "http://youtube.com/test", "video")

        history = hm.load_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["title"], "Test Video")
        self.assertEqual(history[0]["size"], "50 MB")

    def test_history_remove(self):
        hm = self._create_manager()

        hm.add_to_history("Video 1", "05:00", "10 MB", "url1", "video")
        hm.add_to_history("Video 2", "15:00", "20 MB", "url2", "audio")

        history = hm.load_history()
        self.assertEqual(len(history), 2)

        # The first item is Video 2 because records are ordered by descending id.
        hm.remove_entries([history[0]])
        history_after = hm.load_history()

        self.assertEqual(len(history_after), 1)
        self.assertEqual(history_after[0]["title"], "Video 1")

    def test_same_url_can_have_video_and_audio_records(self):
        hm = self._create_manager()

        hm.add_to_history("Video", "10:00", "50 MB", "same-url", "video")
        hm.add_to_history("Audio", "10:00", "5 MB", "same-url", "audio")

        records = hm.load_history()
        self.assertEqual({record["type"] for record in records}, {"video", "audio"})

    def test_repeated_url_and_type_attempts_are_preserved_independently(self):
        hm = self._create_manager()

        hm.add_to_history("First attempt", "10:00", "0 KB", "same-url", "video", status="failed")
        hm.add_to_history("Second attempt", "11:00", "60 MB", "same-url", "video")

        records = hm.load_history()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["title"], "Second attempt")
        self.assertEqual(records[0]["status"], "completed")
        self.assertEqual(records[1]["title"], "First attempt")
        self.assertEqual(records[1]["status"], "failed")

    def test_load_history_respects_limit_and_newest_first(self):
        hm = self._create_manager()
        for title in ("First", "Second", "Third"):
            hm.add_to_history(title, "01:00", "1 MB", title, "video")

        records = hm.load_history(limit=2)
        self.assertEqual([record["title"] for record in records], ["Third", "Second"])

    def test_failed_filter_includes_failed_and_cancelled_attempts(self):
        hm = self._create_manager()
        hm.add_to_history("Completed", "01:00", "1 MB", "url-1", "video")
        hm.add_to_history(
            "Failed", "01:00", "0 KB", "url-2", "video",
            status="failed", error_message="network error",
        )
        hm.add_to_history("Canceled", "01:00", "0 KB", "url-3", "video", status="cancelled")

        failed = hm.load_history(status_filter="failed")
        completed = hm.load_history(status_filter="completed")
        self.assertEqual([entry["status"] for entry in failed], ["cancelled", "failed"])
        self.assertEqual([entry["title"] for entry in completed], ["Completed"])
        self.assertEqual(failed[1]["error_message"], "network error")

    def test_migrates_json_history_and_replaces_old_backup(self):
        old_json = Path(self.tmp_path) / "history.json"
        backup = Path(f"{old_json}.bak")
        old_json.write_text(
            json.dumps(
                [
                    {
                        "url": "legacy-url",
                        "title": "Legacy video",
                        "duration": "02:00",
                        "size": "12 MB",
                        "type": "video",
                        "date": "2025-01-02 03:04",
                        "thumb_path": "legacy-thumb.png",
                        "save_path": "legacy-video.mp4",
                    }
                ]
            ),
            encoding="utf-8",
        )
        backup.write_text("old backup", encoding="utf-8")

        hm = self._create_manager()

        records = hm.load_history()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["title"], "Legacy video")
        self.assertEqual(records[0]["thumb_path"], "legacy-thumb.png")
        self.assertEqual(records[0]["status"], "completed")
        self.assertFalse(old_json.exists())
        self.assertTrue(backup.exists())
        self.assertNotEqual(backup.read_text(encoding="utf-8"), "old backup")

    def test_empty_json_history_is_archived_without_records(self):
        old_json = Path(self.tmp_path) / "history.json"
        old_json.write_text("[]", encoding="utf-8")

        hm = self._create_manager()

        self.assertEqual(hm.load_history(), [])
        self.assertFalse(old_json.exists())
        self.assertTrue(Path(f"{old_json}.bak").exists())

    def test_invalid_json_is_left_in_place_and_does_not_break_manager(self):
        old_json = Path(self.tmp_path) / "history.json"
        old_json.write_text("{invalid json", encoding="utf-8")

        hm = self._create_manager()

        self.assertTrue(old_json.exists())
        self.assertFalse(Path(f"{old_json}.bak").exists())
        self.assertEqual(hm.load_history(), [])

    def test_migrates_legacy_database_unique_url_constraint(self):
        db_file = Path(self.tmp_path) / "history.db"
        with closing(sqlite3.connect(db_file)) as connection, connection:
            connection.execute(
                """CREATE TABLE downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT UNIQUE,
                    title TEXT,
                    duration TEXT,
                    size TEXT,
                    type TEXT,
                    date TEXT,
                    thumb_path TEXT,
                    save_path TEXT
                )"""
            )
            connection.execute(
                """INSERT INTO downloads
                   (url, title, duration, size, type, date, thumb_path, save_path)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                ("same-url", "Existing video", "1:00", "1 MB", "video", "date", "", ""),
            )

        hm = self._create_manager()
        result = hm.add_to_history("Audio", "1:00", "1 MB", "same-url", "audio")

        self.assertIsNotNone(result)
        self.assertEqual(len(hm.load_history()), 2)

    def test_migrates_current_unique_url_type_schema_and_keeps_old_rows(self):
        db_file = Path(self.tmp_path) / "history.db"
        with closing(sqlite3.connect(db_file)) as connection, connection:
            connection.execute(
                """CREATE TABLE downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT, title TEXT, duration TEXT, size TEXT, type TEXT,
                    date TEXT, thumb_path TEXT, save_path TEXT,
                    UNIQUE(url, type)
                )"""
            )
            connection.execute(
                """INSERT INTO downloads
                   (url, title, duration, size, type, date, thumb_path, save_path)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                ("same-url", "Old completed entry", "1:00", "1 MB", "video", "date", "", ""),
            )

        hm = self._create_manager()
        hm.add_to_history(
            "New failed attempt", "1:00", "0 KB", "same-url", "video", status="failed"
        )

        records = hm.load_history()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["status"], "failed")
        self.assertEqual(records[1]["status"], "completed")

    def test_clear_history_removes_records_and_thumbnails(self):
        hm = self._create_manager()
        thumbnail = Path(self.tmp_path) / "thumbnail.png"
        thumbnail.write_bytes(b"thumbnail")
        hm.add_to_history("Video", "01:00", "1 MB", "url", "video", thumb_path=str(thumbnail))

        self.assertTrue(hm.clear_history())
        self.assertEqual(hm.load_history(), [])
        self.assertFalse(thumbnail.exists())

    def test_remove_entry_deletes_saved_file_and_orphan_thumbnail(self):
        hm = self._create_manager()
        saved_file = Path(self.tmp_path) / "video.mp4"
        thumbnail = Path(self.tmp_path) / "thumbnail.png"
        saved_file.write_bytes(b"video")
        thumbnail.write_bytes(b"thumbnail")
        hm.add_to_history(
            "Video",
            "01:00",
            "1 MB",
            "url",
            "video",
            thumb_path=str(thumbnail),
            save_path=str(saved_file),
        )

        self.assertTrue(hm.remove_entries(hm.load_history(), delete_files=True))
        self.assertEqual(hm.load_history(), [])
        self.assertFalse(saved_file.exists())
        self.assertFalse(thumbnail.exists())

    def test_active_download_file_is_preserved_when_removing_history(self):
        hm = self._create_manager()
        saved_file = Path(self.tmp_path) / "active.mp4"
        thumbnail = Path(self.tmp_path) / "active-thumbnail.png"
        saved_file.write_bytes(b"video")
        thumbnail.write_bytes(b"thumbnail")
        hm.add_to_history(
            "Active video",
            "01:00",
            "1 MB",
            "active-url",
            "video",
            thumb_path=str(thumbnail),
            save_path=str(saved_file),
        )

        with patch("managers.history_manager.logger.warning") as warning:
            self.assertTrue(
                hm.remove_entries(
                    hm.load_history(),
                    delete_files=True,
                    is_active_cb=lambda path: path == str(saved_file),
                )
            )

        self.assertTrue(saved_file.exists())
        self.assertFalse(thumbnail.exists())
        self.assertEqual(hm.load_history(), [])
        warning.assert_called_once()

    def test_shared_thumbnail_is_kept_until_last_record_is_removed(self):
        hm = self._create_manager()
        thumbnail = Path(self.tmp_path) / "shared-thumbnail.png"
        thumbnail.write_bytes(b"thumbnail")
        hm.add_to_history("First", "01:00", "1 MB", "url-1", "video", str(thumbnail))
        hm.add_to_history("Second", "01:00", "1 MB", "url-2", "video", str(thumbnail))

        records = hm.load_history()
        self.assertTrue(hm.remove_entries([records[0]]))
        self.assertTrue(thumbnail.exists())

        self.assertTrue(hm.remove_entries([hm.load_history()[0]]))
        self.assertFalse(thumbnail.exists())

    def test_remove_entry_can_match_legacy_record_without_id(self):
        hm = self._create_manager()
        hm.add_to_history("Legacy", "01:00", "1 MB", "legacy-url", "video")
        record = hm.load_history()[0]
        legacy_entry = {key: record[key] for key in ("url", "date")}

        self.assertTrue(hm.remove_entries([legacy_entry]))
        self.assertEqual(hm.load_history(), [])

    def test_legacy_entry_removal_can_delete_saved_file_and_thumbnail(self):
        hm = self._create_manager()
        saved_file = Path(self.tmp_path) / "legacy-video.mp4"
        thumbnail = Path(self.tmp_path) / "legacy-thumbnail.png"
        saved_file.write_bytes(b"video")
        thumbnail.write_bytes(b"thumbnail")
        hm.add_to_history(
            "Legacy video",
            "01:00",
            "1 MB",
            "legacy-url",
            "video",
            thumb_path=str(thumbnail),
            save_path=str(saved_file),
        )
        record = hm.load_history()[0]
        legacy_entry = {key: record[key] for key in ("url", "date")}

        self.assertTrue(hm.remove_entries([legacy_entry], delete_files=True))
        self.assertEqual(hm.load_history(), [])
        self.assertFalse(saved_file.exists())
        self.assertFalse(thumbnail.exists())

    def test_empty_remove_request_returns_false(self):
        hm = self._create_manager()

        self.assertFalse(hm.remove_entries([]))

    def test_database_errors_return_safe_fallback_values(self):
        hm = self._create_manager()
        with patch.object(
            hm, "_get_connection", side_effect=sqlite3.OperationalError("database unavailable")
        ):
            self.assertEqual(hm.load_history(), [])
            self.assertIsNone(hm.add_to_history("Video", "1:00", "1 MB", "url", "video"))
            self.assertFalse(hm.clear_history())
            self.assertFalse(hm.remove_entries([{"id": 1}]))


if __name__ == "__main__":
    unittest.main()
