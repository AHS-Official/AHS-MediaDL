"""Tests for ConfigManager and HistoryStore."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ahs_mediadl.config import AppSettings, ConfigManager
from ahs_mediadl.history import HistoryStore
from ahs_mediadl.models import DownloadItem, DownloadOptions, DownloadStatus, PresetType
from ahs_mediadl.thumbnails import download_thumbnail, find_cached_thumbnail


class TestConfigAndHistory(unittest.TestCase):
    def test_config_roundtrip_and_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            mgr = ConfigManager(config_path=cfg_path)
            self.assertEqual(mgr.settings.language, "ar")
            self.assertTrue(cfg_path.exists())

            mgr.settings.language = "en"
            mgr.settings.max_concurrent_downloads = 4
            mgr.settings.cookies_browser = "firefox"
            mgr.save()

            mgr2 = ConfigManager(config_path=cfg_path)
            self.assertEqual(mgr2.settings.language, "en")
            self.assertEqual(mgr2.settings.max_concurrent_downloads, 4)
            self.assertEqual(mgr2.settings.cookies_browser, "firefox")

            s = AppSettings(
                max_concurrent_downloads=99,
                language="invalid",
                default_container="auto",
                mix_limit_preset="custom",
                mix_playlist_limit=999,
            )
            self.assertEqual(s.max_concurrent_downloads, 6)
            self.assertEqual(s.language, "ar")
            self.assertEqual(s.default_container, "mp4")
            self.assertEqual(s.effective_mix_limit(), 500)

            s_preset = AppSettings(mix_limit_preset="200", mix_playlist_limit=10)
            self.assertEqual(s_preset.effective_mix_limit(), 200)

            s_min = AppSettings(mix_limit_preset="custom", mix_playlist_limit=0)
            self.assertEqual(s_min.effective_mix_limit(), 1)

    def test_history_crud_and_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "history.db"
            store = HistoryStore(db_path=db_path)

            item1 = DownloadItem(
                id="item-1",
                url="https://youtube.com/watch?v=abc",
                title="Python GTK4 Tutorial",
                uploader="AHS",
                options=DownloadOptions(preset=PresetType.VIDEO_1080P),
                status=DownloadStatus.COMPLETED,
                total_bytes=123456,
                completed_at="2026-12-02T12:00:00+00:00",
            )
            item2 = DownloadItem(
                id="item-2",
                url="https://soundcloud.com/track/xyz",
                title="Lo-Fi Mix",
                uploader="Artist",
                options=DownloadOptions(preset=PresetType.AUDIO_MP3),
                status=DownloadStatus.FAILED,
                error_message="Network timeout",
                completed_at="2026-12-02T12:05:00+00:00",
            )
            store.record_item(item1)
            store.record_item(item2)

            all_rows = store.list_entries()
            self.assertEqual(len(all_rows), 2)
            self.assertEqual(all_rows[0].id, "item-2")

            done_rows = store.list_entries(status_filter="completed")
            self.assertEqual([r.id for r in done_rows], ["item-1"])

            failed_rows = store.list_entries(status_filter="failed")
            self.assertEqual([r.id for r in failed_rows], ["item-2"])

            search_rows = store.list_entries(search="GTK4")
            self.assertEqual([r.id for r in search_rows], ["item-1"])

            store.delete_entry("item-1")
            self.assertEqual(len(store.list_entries()), 1)

            store.clear_all()
            self.assertEqual(len(store.list_entries()), 0)

    def test_history_migration_and_thumbnail_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy_history.db"
            # Simulate an older DB without thumbnail_path column
            with sqlite3.connect(str(db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE downloads_history (
                        id TEXT PRIMARY KEY,
                        url TEXT NOT NULL,
                        title TEXT NOT NULL,
                        uploader TEXT NOT NULL DEFAULT '',
                        preset TEXT NOT NULL DEFAULT 'best_video',
                        status TEXT NOT NULL,
                        output_path TEXT NOT NULL DEFAULT '',
                        filesize INTEGER NOT NULL DEFAULT 0,
                        error_message TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        completed_at TEXT NOT NULL DEFAULT ''
                    );
                    """
                )

            store = HistoryStore(db_path=db_path)
            thumb_dir = Path(tmp) / "thumbnails"
            fake_resp = mock.MagicMock()
            fake_resp.headers = {"Content-Type": "image/jpeg"}
            fake_resp.read.return_value = b"\xff\xd8\xff\xe0FAKEJPEG"
            fake_resp.__enter__.return_value = fake_resp
            fake_opener = mock.MagicMock()
            fake_opener.open.return_value = fake_resp

            with mock.patch("ahs_mediadl.thumbnails.urllib.request.build_opener", return_value=fake_opener):
                cached = download_thumbnail("https://example.com/thumb.jpg", base_dir=thumb_dir)

            self.assertTrue(cached.endswith(".jpg"))
            self.assertTrue(Path(cached).is_file())
            self.assertEqual(find_cached_thumbnail("https://example.com/thumb.jpg", base_dir=thumb_dir), cached)

            item = DownloadItem(
                id="thumb-1",
                url="https://youtube.com/watch?v=thumb1",
                title="With Thumb",
                thumbnail_path=cached,
                status=DownloadStatus.COMPLETED,
                completed_at="2026-12-03T12:00:00+00:00",
            )
            store.record_item(item)
            entries = store.list_entries()
            self.assertEqual(entries[0].thumbnail_path, cached)

            store.clear_all()
            self.assertFalse(Path(cached).exists())


if __name__ == "__main__":
    unittest.main()
