"""SQLite persistent download history store."""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from typing import List

from .config import get_data_dir
from .models import DownloadItem, HistoryEntry
from .thumbnails import clear_thumbnail_cache


class HistoryStore:
    """Thread-safe SQLite store for completed/failed/cancelled downloads."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_data_dir() / "history.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._thumbnails_dir: Path | None = (db_path.parent / "thumbnails") if db_path is not None else None
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS downloads_history (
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
                    completed_at TEXT NOT NULL DEFAULT '',
                    thumbnail_path TEXT NOT NULL DEFAULT ''
                );
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(downloads_history);").fetchall()
            }
            if "thumbnail_path" not in cols:
                conn.execute(
                    "ALTER TABLE downloads_history ADD COLUMN thumbnail_path TEXT NOT NULL DEFAULT '';"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_created ON downloads_history(created_at DESC);"
            )

    def record_item(self, item: DownloadItem) -> None:
        filesize = item.total_bytes or item.downloaded_bytes or 0
        if item.output_path and os.path.isfile(item.output_path):
            try:
                filesize = os.path.getsize(item.output_path)
            except OSError:
                pass
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO downloads_history (
                    id, url, title, uploader, preset, status,
                    output_path, filesize, error_message, created_at, completed_at, thumbnail_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    uploader=excluded.uploader,
                    preset=excluded.preset,
                    status=excluded.status,
                    output_path=excluded.output_path,
                    filesize=excluded.filesize,
                    error_message=excluded.error_message,
                    completed_at=excluded.completed_at,
                    thumbnail_path=CASE
                        WHEN excluded.thumbnail_path != '' THEN excluded.thumbnail_path
                        ELSE downloads_history.thumbnail_path
                    END;
                """,
                (
                    item.id,
                    item.url,
                    item.title,
                    item.uploader,
                    item.options.preset.value,
                    item.status.value,
                    item.output_path,
                    int(filesize),
                    item.error_message,
                    item.created_at,
                    item.completed_at,
                    item.thumbnail_path,
                ),
            )

    def list_entries(
        self,
        search: str = "",
        status_filter: str = "all",
        limit: int = 300,
    ) -> List[HistoryEntry]:
        clauses = []
        params: list[object] = []

        if status_filter == "completed":
            clauses.append("status = 'completed'")
        elif status_filter == "failed":
            clauses.append("status IN ('failed', 'cancelled')")

        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(title LIKE ? OR url LIKE ? OR uploader LIKE ?)")
            params.extend([like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, url, title, uploader, preset, status,
                   output_path, filesize, error_message, created_at, completed_at, thumbnail_path
            FROM downloads_history
            {where_sql}
            ORDER BY COALESCE(NULLIF(completed_at, ''), created_at) DESC
            LIMIT ?
        """
        params.append(int(limit))

        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            HistoryEntry(
                id=row["id"],
                url=row["url"],
                title=row["title"],
                uploader=row["uploader"],
                preset=row["preset"],
                status=row["status"],
                output_path=row["output_path"],
                filesize=int(row["filesize"] or 0),
                error_message=row["error_message"],
                created_at=row["created_at"],
                completed_at=row["completed_at"],
                thumbnail_path=row["thumbnail_path"] or "",
            )
            for row in rows
        ]

    def delete_entry(self, entry_id: str) -> None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT thumbnail_path FROM downloads_history WHERE id = ?;", (entry_id,)
            ).fetchone()
            conn.execute("DELETE FROM downloads_history WHERE id = ?;", (entry_id,))
            if row and row["thumbnail_path"]:
                other = conn.execute(
                    "SELECT 1 FROM downloads_history WHERE thumbnail_path = ? LIMIT 1;",
                    (row["thumbnail_path"],),
                ).fetchone()
                if not other and os.path.isfile(row["thumbnail_path"]):
                    try:
                        os.unlink(row["thumbnail_path"])
                    except OSError:
                        pass

    def clear_all(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM downloads_history;")
        clear_thumbnail_cache(base_dir=self._thumbnails_dir)
