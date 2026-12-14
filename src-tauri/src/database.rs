use parking_lot::Mutex;
use rusqlite::{Connection, OptionalExtension, params};
use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::error::AppResult;
use crate::models::HistoryRecord;

pub struct DatabaseManager {
    conn: Mutex<Connection>,
}

const CURRENT_SCHEMA_VERSION: i64 = 2;

pub fn get_app_data_dir() -> AppResult<PathBuf> {
    let base_dir = dirs::data_local_dir().ok_or_else(|| {
        crate::error::AppError::Settings(
            "تعذر تحديد مجلد بيانات المستخدم لحفظ قاعدة بيانات التطبيق.".to_string(),
        )
    })?;
    let dir = base_dir.join("AHS-MediaDL");
    fs::create_dir_all(&dir)?;
    Ok(dir)
}

pub fn get_db_path() -> AppResult<PathBuf> {
    let target_dir = get_app_data_dir()?;
    let target_path = target_dir.join("history.db");

    // Auto-migrate legacy/dev ./data/history.db if target does not exist yet.
    // Checkpoint a legacy WAL before copying so committed rows are not left in
    // a sidecar file that would not be included by a plain filesystem copy.
    if !target_path.is_file() {
        let legacy = PathBuf::from("data").join("history.db");
        if legacy.is_file() {
            checkpoint_database_file(&legacy)?;
            copy_file_atomically(&legacy, &target_path)?;
        }
    }

    Ok(target_path)
}

fn copy_file_atomically(source: &Path, destination: &Path) -> AppResult<()> {
    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let file_name = destination
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("history.db");
    let temporary_path = destination.with_file_name(format!(
        ".{file_name}.copy-{}-{timestamp}.tmp",
        std::process::id()
    ));

    let result = (|| -> AppResult<()> {
        fs::copy(source, &temporary_path)?;
        OpenOptions::new()
            .read(true)
            .write(true)
            .open(&temporary_path)?
            .sync_all()?;
        fs::rename(&temporary_path, destination)?;
        Ok(())
    })();

    if result.is_err() {
        let _ = fs::remove_file(&temporary_path);
    }
    result
}

fn checkpoint_database_file(path: &Path) -> AppResult<()> {
    let connection = Connection::open(path)?;
    let (busy, _wal_frames, _checkpointed_frames): (i64, i64, i64) = connection.query_row(
        "PRAGMA wal_checkpoint(TRUNCATE)",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
    )?;
    if busy != 0 {
        return Err(crate::error::AppError::Custom(
            "تعذر ترحيل قاعدة البيانات القديمة لأن ملف WAL ما زال قيد الاستخدام.".to_string(),
        ));
    }
    Ok(())
}

impl DatabaseManager {
    pub fn new() -> AppResult<Self> {
        let path = get_db_path()?;
        let mut conn = Connection::open(&path)?;

        // Enable WAL mode for high performance concurrency.
        conn.execute_batch(
            "PRAGMA journal_mode = WAL;
             PRAGMA synchronous = NORMAL;",
        )?;
        migrate_schema(&mut conn, Some(&path))?;

        Ok(Self {
            conn: Mutex::new(conn),
        })
    }

    pub fn insert(&self, record: &HistoryRecord) -> AppResult<()> {
        let conn = self.conn.lock();
        conn.execute(
            "INSERT INTO downloads (url, title, duration, size, type, date, thumb_path, save_path)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
            params![
                record.url,
                record.title,
                record.duration,
                record.size,
                record.media_type,
                record.date,
                record.thumb_path,
                record.save_path
            ],
        )?;
        Ok(())
    }

    pub fn get_all(&self) -> AppResult<Vec<HistoryRecord>> {
        let conn = self.conn.lock();
        let mut stmt = conn.prepare(
            "SELECT id, url, title, duration, size, type, date, thumb_path, save_path 
             FROM downloads 
             ORDER BY id DESC"
        )?;

        let rows = stmt.query_map([], |row| {
            Ok(HistoryRecord {
                id: Some(row.get(0)?),
                url: row.get(1)?,
                title: row.get(2)?,
                duration: row.get(3)?,
                size: row.get(4)?,
                media_type: row.get(5)?,
                date: row.get(6)?,
                thumb_path: row.get(7)?,
                save_path: row.get(8)?,
            })
        })?;

        let mut list = Vec::new();
        for r in rows.flatten() {
            list.push(r);
        }
        Ok(list)
    }

    pub fn delete(&self, id: i64) -> AppResult<()> {
        let conn = self.conn.lock();
        conn.execute("DELETE FROM downloads WHERE id = ?1", params![id])?;
        Ok(())
    }

    pub fn clear(&self) -> AppResult<()> {
        let conn = self.conn.lock();
        conn.execute("DELETE FROM downloads", [])?;
        Ok(())
    }
}

/// Apply ordered SQLite schema migrations. Existing databases are backed up
/// after a WAL checkpoint and before the first pending migration is committed.
fn migrate_schema(conn: &mut Connection, database_path: Option<&Path>) -> AppResult<()> {
    let current_version: i64 = conn.pragma_query_value(None, "user_version", |row| row.get(0))?;
    if current_version > CURRENT_SCHEMA_VERSION {
        return Err(crate::error::AppError::Custom(format!(
            "قاعدة البيانات بإصدار مخطط أحدث ({current_version}) من الإصدار المدعوم ({CURRENT_SCHEMA_VERSION})."
        )));
    }

    let table_exists = downloads_table_exists(conn)?;
    if current_version > 0 && !table_exists {
        return Err(crate::error::AppError::Custom(format!(
            "قاعدة البيانات تعلن عن إصدار مخطط {current_version} لكن جدول التنزيلات غير موجود."
        )));
    }
    if current_version == CURRENT_SCHEMA_VERSION {
        return Ok(());
    }
    if table_exists {
        if let Some(path) = database_path {
            backup_database_before_migration(conn, path, current_version)?;
        }
    }

    let tx = conn.transaction()?;
    let mut version = current_version;

    // Migration 1: establish the downloads table without changing existing rows.
    if version < 1 {
        tx.execute_batch(
            "CREATE TABLE IF NOT EXISTS downloads (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 url TEXT,
                 title TEXT,
                 duration TEXT,
                 size TEXT,
                 type TEXT,
                 date TEXT,
                 thumb_path TEXT,
                 save_path TEXT
             );",
        )?;
        tx.pragma_update(None, "user_version", 1_i64)?;
        version = 1;
    }

    // Migration 2: remove the historical UNIQUE(url) constraint while
    // preserving every row and the AUTOINCREMENT high-water mark.
    if version < 2 {
        if has_unique_url_index(&tx)? {
            let previous_sequence = tx
                .query_row(
                    "SELECT seq FROM sqlite_sequence WHERE name = 'downloads'",
                    [],
                    |row| row.get::<_, i64>(0),
                )
                .optional()?
                .unwrap_or(0);

            tx.execute_batch(
                "CREATE TABLE downloads_migration (
                     id INTEGER PRIMARY KEY AUTOINCREMENT,
                     url TEXT,
                     title TEXT,
                     duration TEXT,
                     size TEXT,
                     type TEXT,
                     date TEXT,
                     thumb_path TEXT,
                     save_path TEXT
                 );
                 INSERT INTO downloads_migration (
                     id, url, title, duration, size, type, date, thumb_path, save_path
                 )
                 SELECT id, url, title, duration, size, type, date, thumb_path, save_path
                 FROM downloads;
                 DROP TABLE downloads;
                 ALTER TABLE downloads_migration RENAME TO downloads;",
            )?;

            if previous_sequence > 0 {
                let updated = tx.execute(
                    "UPDATE sqlite_sequence SET seq = MAX(seq, ?1) WHERE name = 'downloads'",
                    [previous_sequence],
                )?;
                if updated == 0 {
                    tx.execute(
                        "INSERT INTO sqlite_sequence (name, seq) VALUES ('downloads', ?1)",
                        [previous_sequence],
                    )?;
                }
            }
        }

        // Non-unique by design: repeated downloads are distinct history events.
        tx.execute_batch(
            "CREATE INDEX IF NOT EXISTS idx_url_date ON downloads (url, date);",
        )?;
        tx.pragma_update(None, "user_version", CURRENT_SCHEMA_VERSION)?;
    }

    tx.commit()?;
    Ok(())
}

fn downloads_table_exists(conn: &Connection) -> AppResult<bool> {
    Ok(conn.query_row(
        "SELECT EXISTS(
             SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'downloads'
         )",
        [],
        |row| row.get(0),
    )?)
}

fn backup_database_before_migration(
    conn: &Connection,
    database_path: &Path,
    schema_version: i64,
) -> AppResult<PathBuf> {
    // Flush the WAL into the main database file before copying it. The app has
    // not exposed the connection yet, so a busy checkpoint indicates a real
    // migration-safety problem and must stop startup rather than make a bad backup.
    let (busy, _wal_frames, _checkpointed_frames): (i64, i64, i64) = conn.query_row(
        "PRAGMA wal_checkpoint(TRUNCATE)",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
    )?;
    if busy != 0 {
        return Err(crate::error::AppError::Custom(
            "تعذر تأمين قاعدة البيانات قبل الترحيل لأن WAL ما زال مشغولًا.".to_string(),
        ));
    }

    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let file_name = database_path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("history.db");
    let backup_path = database_path.with_file_name(format!(
        "{file_name}.pre-migration-v{schema_version}-{timestamp}.bak"
    ));

    copy_file_atomically(database_path, &backup_path)?;
    Ok(backup_path)
}

/// Returns true only when a unique index constrains the URL column by itself.
fn has_unique_url_index(conn: &Connection) -> AppResult<bool> {
    let indexes = {
        let mut statement = conn.prepare("PRAGMA index_list(downloads)")?;
        let rows = statement.query_map([], |row| {
            Ok((row.get::<_, String>(1)?, row.get::<_, bool>(2)?))
        })?;
        rows.collect::<rusqlite::Result<Vec<_>>>()?
    };

    for (index_name, is_unique) in indexes {
        if !is_unique {
            continue;
        }

        // The index name comes from SQLite metadata. Quote it as an identifier
        // and escape embedded quotes before using it in the PRAGMA statement.
        let escaped_name = index_name.replace('"', "\"\"");
        let pragma = format!("PRAGMA index_info(\"{escaped_name}\")");
        let columns = {
            let mut statement = conn.prepare(&pragma)?;
            let rows = statement.query_map([], |row| row.get::<_, Option<String>>(2))?;
            rows.collect::<rusqlite::Result<Vec<_>>>()?
        };

        if columns.len() == 1 && columns[0].as_deref() == Some("url") {
            return Ok(true);
        }
    }

    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn history_record(url: &str, title: &str) -> HistoryRecord {
        HistoryRecord {
            id: None,
            url: url.to_string(),
            title: title.to_string(),
            duration: "01:00".to_string(),
            size: "10 MB".to_string(),
            media_type: "video".to_string(),
            date: "2026-12-05 12:00".to_string(),
            thumb_path: String::new(),
            save_path: format!("/downloads/{title}.mp4"),
        }
    }

    #[test]
    fn migrates_unique_url_schema_and_preserves_existing_history() {
        let mut conn = Connection::open_in_memory().expect("open in-memory database");
        conn.execute_batch(
            "CREATE TABLE downloads (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 url TEXT UNIQUE,
                 title TEXT,
                 duration TEXT,
                 size TEXT,
                 type TEXT,
                 date TEXT,
                 thumb_path TEXT,
                 save_path TEXT
             );
             INSERT INTO downloads (
                 url, title, duration, size, type, date, thumb_path, save_path
             ) VALUES (
                 'https://example.com/video', 'Original', '01:00', '10 MB',
                 'video', '2026-12-04 12:00', '', '/downloads/original.mp4'
             );
             INSERT INTO downloads (
                 url, title, duration, size, type, date, thumb_path, save_path
             ) VALUES (
                 'https://example.com/removed', 'Removed', '01:00', '10 MB',
                 'video', '2026-12-04 12:01', '', '/downloads/removed.mp4'
             );
             DELETE FROM downloads WHERE id = 2;",
        )
        .expect("create legacy schema");

        assert!(has_unique_url_index(&conn).expect("inspect legacy index"));
        migrate_schema(&mut conn, None).expect("migrate legacy schema");
        // Opening the database again must not rebuild or lose migrated rows.
        migrate_schema(&mut conn, None).expect("reopen migrated schema");
        assert!(!has_unique_url_index(&conn).expect("inspect migrated index"));
        let schema_version: i64 = conn
            .pragma_query_value(None, "user_version", |row| row.get(0))
            .expect("read schema version");
        assert_eq!(schema_version, CURRENT_SCHEMA_VERSION);

        let db = DatabaseManager {
            conn: Mutex::new(conn),
        };
        db.insert(&history_record("https://example.com/video", "Repeated"))
            .expect("insert repeated URL");

        let history = db.get_all().expect("read history");
        assert_eq!(history.len(), 2);
        assert_eq!(history[0].title, "Repeated");
        assert_eq!(history[0].id, Some(3));
        assert_eq!(history[1].title, "Original");
        assert_eq!(history[1].id, Some(1));
    }

    #[test]
    fn migration_creates_a_backup_before_upgrading_a_disk_database() {
        let timestamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let directory = std::env::temp_dir().join(format!(
            "ahs-mediadl-db-migration-{}-{timestamp}",
            std::process::id()
        ));
        fs::create_dir_all(&directory).expect("create test directory");
        let database_path = directory.join("history.db");

        {
            let legacy = Connection::open(&database_path).expect("create legacy database");
            legacy
                .execute_batch(
                    "CREATE TABLE downloads (
                         id INTEGER PRIMARY KEY AUTOINCREMENT,
                         url TEXT UNIQUE,
                         title TEXT,
                         duration TEXT,
                         size TEXT,
                         type TEXT,
                         date TEXT,
                         thumb_path TEXT,
                         save_path TEXT
                     );
                     INSERT INTO downloads (url, title) VALUES
                         ('https://example.com/backup', 'Keep me');
                     PRAGMA journal_mode = WAL;",
                )
                .expect("populate legacy database");
        }

        let mut conn = Connection::open(&database_path).expect("reopen legacy database");
        migrate_schema(&mut conn, Some(&database_path)).expect("upgrade with backup");

        let backup_path = fs::read_dir(&directory)
            .expect("list test directory")
            .filter_map(Result::ok)
            .map(|entry| entry.path())
            .find(|path| {
                path.file_name()
                    .and_then(|name| name.to_str())
                    .is_some_and(|name| name.starts_with("history.db.pre-migration-v0-") && name.ends_with(".bak"))
            })
            .expect("migration backup should exist");
        let backup = Connection::open(&backup_path).expect("open backup database");
        let backup_title: String = backup
            .query_row("SELECT title FROM downloads WHERE id = 1", [], |row| row.get(0))
            .expect("read backup row");
        assert_eq!(backup_title, "Keep me");

        let migrated_title: String = conn
            .query_row("SELECT title FROM downloads WHERE id = 1", [], |row| row.get(0))
            .expect("read migrated row");
        assert_eq!(migrated_title, "Keep me");
        assert!(!has_unique_url_index(&conn).expect("inspect upgraded index"));

        drop(backup);
        drop(conn);
        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn rejects_current_schema_version_when_downloads_table_is_missing() {
        let mut conn = Connection::open_in_memory().expect("open in-memory database");
        conn.pragma_update(None, "user_version", CURRENT_SCHEMA_VERSION)
            .expect("set current schema version");

        assert!(migrate_schema(&mut conn, None).is_err());
    }

    #[test]
    fn upgrades_patch_003_non_unique_schema_without_losing_history() {
        let mut conn = Connection::open_in_memory().expect("open in-memory database");
        conn.execute_batch(
            "CREATE TABLE downloads (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 url TEXT,
                 title TEXT,
                 duration TEXT,
                 size TEXT,
                 type TEXT,
                 date TEXT,
                 thumb_path TEXT,
                 save_path TEXT
             );
             CREATE INDEX idx_url_date ON downloads (url, date);
             INSERT INTO downloads (url, title) VALUES
                 ('https://example.com/repeated', 'First'),
                 ('https://example.com/repeated', 'Second');",
        )
        .expect("create Patch 003 schema");

        migrate_schema(&mut conn, None).expect("version Patch 003 schema");

        let version: i64 = conn
            .pragma_query_value(None, "user_version", |row| row.get(0))
            .expect("read migrated version");
        assert_eq!(version, CURRENT_SCHEMA_VERSION);
        let count: i64 = conn
            .query_row("SELECT COUNT(*) FROM downloads", [], |row| row.get(0))
            .expect("count preserved rows");
        assert_eq!(count, 2);
        assert!(!has_unique_url_index(&conn).expect("inspect non-unique index"));
    }

    #[test]
    fn newer_unknown_schema_versions_are_rejected() {
        let mut conn = Connection::open_in_memory().expect("open in-memory database");
        conn.pragma_update(None, "user_version", CURRENT_SCHEMA_VERSION + 1)
            .expect("set future schema version");
        assert!(migrate_schema(&mut conn, None).is_err());
    }

    #[test]
    fn fresh_schema_allows_multiple_records_for_the_same_url() {
        let mut conn = Connection::open_in_memory().expect("open in-memory database");
        migrate_schema(&mut conn, None).expect("create current schema");

        let db = DatabaseManager {
            conn: Mutex::new(conn),
        };
        db.insert(&history_record("https://example.com/video", "First"))
            .expect("insert first download");
        db.insert(&history_record("https://example.com/video", "Second"))
            .expect("insert second download");

        assert_eq!(db.get_all().expect("read history").len(), 2);
    }
}
