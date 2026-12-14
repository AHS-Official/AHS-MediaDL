use parking_lot::Mutex;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::error::{AppError, AppResult};
use crate::models::AppSettings;

static TEMP_FILE_SEQUENCE: AtomicU64 = AtomicU64::new(0);

pub struct SettingsManager {
    settings: Mutex<AppSettings>,
    load_warning: Option<String>,
}

pub fn get_settings_path() -> AppResult<PathBuf> {
    let target_dir = crate::database::get_app_data_dir()?;
    let target_path = target_dir.join("settings.json");

    // Auto-migrate legacy/dev ./data/settings.json only when the managed file
    // does not exist. A failed copy is surfaced instead of silently ignoring it.
    if !target_path.is_file() {
        let legacy = PathBuf::from("data").join("settings.json");
        if legacy.is_file() {
            let legacy_contents = fs::read(&legacy)?;
            write_file_atomically(&target_path, &legacy_contents)?;
        }
    }

    Ok(target_path)
}

impl SettingsManager {
    pub fn new() -> AppResult<Self> {
        let path = get_settings_path()?;
        let (loaded, load_warning) = load_settings(&path)?;

        Ok(Self {
            settings: Mutex::new(loaded),
            load_warning,
        })
    }

    pub fn get(&self) -> AppSettings {
        self.settings.lock().clone()
    }

    /// Returns a startup warning when a damaged settings file was preserved
    /// and defaults were loaded so the app can continue without silent loss.
    pub fn load_warning(&self) -> Option<String> {
        self.load_warning.clone()
    }

    pub fn update(&self, new_settings: AppSettings) -> AppResult<()> {
        let path = get_settings_path()?;
        let serialized = serde_json::to_vec_pretty(&new_settings)?;

        // Serialize concurrent updates and publish the in-memory value only
        // after the replacement has been durably written.
        let mut current = self.settings.lock();
        write_file_atomically(&path, &serialized)?;
        *current = new_settings;
        Ok(())
    }
}

fn load_settings(path: &Path) -> AppResult<(AppSettings, Option<String>)> {
    let bytes = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            return Ok((AppSettings::default(), None));
        }
        Err(error) => return Err(AppError::Io(error)),
    };

    let content = match String::from_utf8(bytes) {
        Ok(content) => content,
        Err(error) => {
            let backup_path = preserve_corrupt_settings(path)?;
            let warning = format!(
                "تعذر قراءة إعدادات التطبيق لأن الملف لا يحتوي على UTF-8 صالح ({error}). تم الاحتفاظ بالملف الأصلي في:\n{}\n\nسيعمل التطبيق بالإعدادات الافتراضية إلى أن تحفظ إعدادات جديدة.",
                backup_path.display()
            );
            return Ok((AppSettings::default(), Some(warning)));
        }
    };

    match serde_json::from_str::<AppSettings>(&content) {
        Ok(settings) => Ok((settings, None)),
        Err(parse_error) => {
            let backup_path = preserve_corrupt_settings(path)?;
            let warning = format!(
                "تعذر قراءة إعدادات التطبيق لأن ملف JSON تالف ({parse_error}). تم الاحتفاظ بالملف الأصلي في:\n{}\n\nسيعمل التطبيق بالإعدادات الافتراضية إلى أن تحفظ إعدادات جديدة.",
                backup_path.display()
            );
            Ok((AppSettings::default(), Some(warning)))
        }
    }
}

fn preserve_corrupt_settings(path: &Path) -> AppResult<PathBuf> {
    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let file_name = path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("settings.json");
    let backup_path = path.with_file_name(format!("{file_name}.corrupt-{timestamp}.bak"));
    let original_contents = fs::read(path)?;
    write_file_atomically(&backup_path, &original_contents)?;
    Ok(backup_path)
}

fn write_file_atomically(path: &Path, contents: &[u8]) -> AppResult<()> {
    let parent = path.parent().ok_or_else(|| {
        AppError::Settings("تعذر تحديد مجلد ملف الإعدادات.".to_string())
    })?;
    fs::create_dir_all(parent)?;

    let file_name = path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("settings.json");

    let (temporary_path, mut temporary_file) = loop {
        let sequence = TEMP_FILE_SEQUENCE.fetch_add(1, Ordering::Relaxed);
        let candidate = parent.join(format!(
            ".{file_name}.{}.{}.tmp",
            std::process::id(),
            sequence
        ));
        match OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&candidate)
        {
            Ok(file) => break (candidate, file),
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(AppError::Io(error)),
        }
    };

    let write_result = (|| -> io::Result<()> {
        temporary_file.write_all(contents)?;
        temporary_file.sync_all()?;
        Ok(())
    })();
    drop(temporary_file);

    if let Err(error) = write_result {
        let _ = fs::remove_file(&temporary_path);
        return Err(AppError::Io(error));
    }

    if let Err(error) = replace_file_atomically(&temporary_path, path) {
        let _ = fs::remove_file(&temporary_path);
        return Err(AppError::Io(error));
    }

    // Persist the directory entry on Unix-like systems. The file itself was
    // synced before rename; directory sync makes the rename durable as well.
    #[cfg(unix)]
    if let Ok(directory) = File::open(parent) {
        let _ = directory.sync_all();
    }

    Ok(())
}

#[cfg(not(windows))]
fn replace_file_atomically(source: &Path, destination: &Path) -> io::Result<()> {
    fs::rename(source, destination)
}

#[cfg(windows)]
#[link(name = "kernel32")]
unsafe extern "system" {
    #[link_name = "MoveFileExW"]
    fn move_file_ex_w(existing_file_name: *const u16, new_file_name: *const u16, flags: u32) -> i32;
}

#[cfg(windows)]
fn replace_file_atomically(source: &Path, destination: &Path) -> io::Result<()> {
    use std::os::windows::ffi::OsStrExt;

    const MOVEFILE_REPLACE_EXISTING: u32 = 0x0000_0001;
    const MOVEFILE_WRITE_THROUGH: u32 = 0x0000_0008;

    let source_wide: Vec<u16> = source.as_os_str().encode_wide().chain(Some(0)).collect();
    let destination_wide: Vec<u16> = destination
        .as_os_str()
        .encode_wide()
        .chain(Some(0))
        .collect();

    // MoveFileExW with REPLACE_EXISTING performs replacement on the same
    // volume without first deleting the old settings file.
    let result = unsafe {
        move_file_ex_w(
            source_wide.as_ptr(),
            destination_wide.as_ptr(),
            MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH,
        )
    };

    if result == 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_directory(label: &str) -> PathBuf {
        let timestamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "ahs-mediadl-settings-{label}-{}-{timestamp}",
            std::process::id()
        ));
        fs::create_dir_all(&path).expect("create test directory");
        path
    }

    #[test]
    fn missing_settings_file_uses_defaults_without_warning() {
        let directory = test_directory("missing");
        let path = directory.join("settings.json");
        let (settings, warning) = load_settings(&path).expect("load missing settings");
        assert_eq!(settings.language, AppSettings::default().language);
        assert!(warning.is_none());
        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn older_settings_with_missing_fields_use_model_defaults() {
        let directory = test_directory("legacy-partial");
        let path = directory.join("settings.json");
        fs::write(&path, br#"{"language":"en"}"#).expect("write partial legacy settings");

        let (settings, warning) = load_settings(&path).expect("load partial legacy settings");
        assert_eq!(settings.language, "en");
        assert_eq!(settings.audio_container, AppSettings::default().audio_container);
        assert!(settings.first_launch);
        assert!(!settings.remember_quality_choice);
        assert_eq!(settings.preferred_video_height, 1080);
        assert_eq!(settings.preferred_audio_container, "mp3");
        assert!(warning.is_none());

        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn unreadable_settings_are_reported_instead_of_replaced_with_defaults() {
        let directory = test_directory("unreadable");
        let path = directory.join("settings.json");
        fs::create_dir_all(&path).expect("create directory at settings path");

        assert!(load_settings(&path).is_err());
        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn invalid_utf8_settings_are_backed_up_and_reported() {
        let directory = test_directory("invalid-utf8");
        let path = directory.join("settings.json");
        let original = [0xff, 0xfe, 0xfd, 0x00];
        fs::write(&path, original).expect("write invalid UTF-8 settings");

        let (settings, warning) = load_settings(&path).expect("recover invalid UTF-8 settings");
        assert_eq!(settings.language, AppSettings::default().language);
        assert!(warning.expect("invalid UTF-8 should warn").contains("UTF-8"));
        assert_eq!(fs::read(&path).expect("read original file").as_slice(), original.as_slice());

        let backup_path = fs::read_dir(&directory)
            .expect("list test directory")
            .filter_map(Result::ok)
            .map(|entry| entry.path())
            .find(|candidate| {
                candidate
                    .file_name()
                    .and_then(|name| name.to_str())
                    .is_some_and(|name| name.starts_with("settings.json.corrupt-") && name.ends_with(".bak"))
            })
            .expect("invalid UTF-8 backup should exist");
        assert_eq!(fs::read(backup_path).expect("read backup").as_slice(), original.as_slice());
        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn corrupt_settings_are_backed_up_and_reported() {
        let directory = test_directory("corrupt");
        let path = directory.join("settings.json");
        let original = b"{ this is not valid JSON";
        fs::write(&path, original).expect("write corrupt settings");

        let (settings, warning) = load_settings(&path).expect("recover corrupt settings");
        assert_eq!(settings.language, AppSettings::default().language);
        let warning = warning.expect("corrupt settings should produce a warning");
        assert!(warning.contains("settings.json.corrupt-"));

        let backup_path = fs::read_dir(&directory)
            .expect("list test directory")
            .filter_map(Result::ok)
            .map(|entry| entry.path())
            .find(|candidate| {
                candidate
                    .file_name()
                    .and_then(|name| name.to_str())
                    .is_some_and(|name| name.starts_with("settings.json.corrupt-") && name.ends_with(".bak"))
            })
            .expect("corrupt settings backup should exist");
        assert_eq!(fs::read(backup_path).expect("read backup").as_slice(), original.as_slice());
        assert_eq!(fs::read(&path).expect("original file should remain available"), original);
        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn atomic_settings_write_replaces_existing_file_without_temp_leaks() {
        let directory = test_directory("atomic");
        let path = directory.join("settings.json");
        fs::write(&path, b"old settings").expect("write old settings");

        write_file_atomically(&path, b"new settings").expect("replace settings atomically");

        assert_eq!(fs::read(&path).expect("read new settings"), b"new settings");
        let leftovers: Vec<_> = fs::read_dir(&directory)
            .expect("list test directory")
            .filter_map(Result::ok)
            .filter(|entry| entry.file_name().to_string_lossy().ends_with(".tmp"))
            .collect();
        assert!(leftovers.is_empty(), "temporary files should be cleaned up");
        fs::remove_dir_all(directory).expect("remove test directory");
    }
}
