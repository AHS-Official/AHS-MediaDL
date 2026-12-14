use std::path::Path;
use std::sync::Arc;
use tauri::{AppHandle, State};
use serde_json::json;

use crate::binaries::{download_or_update_ffmpeg, get_ffmpeg_version, get_ytdlp_version, update_or_download_ytdlp};
use crate::clipboard::is_media_url;
use crate::database::DatabaseManager;
use crate::downloader::DownloadManager;
use crate::error::AppResult;
use crate::inspect::inspect_url;
use crate::models::{AppSettings, HistoryRecord, MediaInspection, SearchResultItem, StartDownloadPayload};
use crate::search::search_youtube;
use crate::settings::SettingsManager;

#[tauri::command]
pub fn get_settings(settings_mgr: State<Arc<SettingsManager>>) -> AppSettings {
    settings_mgr.get()
}

#[tauri::command]
pub fn save_settings(
    settings_mgr: State<Arc<SettingsManager>>,
    clip_enabled: State<Arc<std::sync::atomic::AtomicBool>>,
    settings: AppSettings,
) -> AppResult<()> {
    let clipboard_monitor = settings.clipboard_monitor;
    settings_mgr.update(settings)?;
    clip_enabled.store(clipboard_monitor, std::sync::atomic::Ordering::Relaxed);
    Ok(())
}

#[tauri::command]
pub async fn inspect_media_url(
    settings_mgr: State<'_, Arc<SettingsManager>>,
    url: String,
) -> AppResult<MediaInspection> {
    let s = settings_mgr.get();
    let browser = if s.cookies_type != "none" { Some(s.cookies_type.as_str()) } else { None };
    let custom = if !s.custom_cookies_path.is_empty() { Some(s.custom_cookies_path.as_str()) } else { None };
    let mix_limit = if s.mix_playlist_limit_type == "custom" {
        Some(s.mix_playlist_limit_value)
    } else {
        s.mix_playlist_limit_type.parse::<u32>().ok().or(Some(25))
    };
    inspect_url(&url, browser, custom, mix_limit).await
}

#[tauri::command]
pub async fn search_youtube_media(query: String, limit: Option<usize>) -> AppResult<Vec<SearchResultItem>> {
    let count = limit.unwrap_or(20);
    search_youtube(&query, count).await
}

#[tauri::command]
pub fn start_download_task(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
    payload: StartDownloadPayload,
) -> AppResult<()> {
    download_mgr.enqueue_download(app, payload)
}

#[tauri::command]
pub fn cancel_download_task(
    download_mgr: State<Arc<DownloadManager>>,
    id: String,
) -> AppResult<()> {
    download_mgr.cancel_download(&id)
}

#[tauri::command]
pub fn pause_download_task(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
    id: String,
) -> AppResult<()> {
    download_mgr.pause_download(&app, &id)
}

#[tauri::command]
pub fn resume_download_task(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
    id: String,
) -> AppResult<()> {
    download_mgr.resume_download(&app, &id)
}

#[tauri::command]
pub fn retry_download_task(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
    payload: StartDownloadPayload,
) -> AppResult<()> {
    download_mgr.retry_download(&app, payload)
}

#[tauri::command]
pub fn pause_all_tasks(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
) {
    download_mgr.pause_all(&app);
}

#[tauri::command]
pub fn resume_all_tasks(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
) {
    download_mgr.resume_all(&app);
}

#[tauri::command]
pub fn cancel_all_tasks(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
) {
    download_mgr.cancel_all(&app);
}

#[tauri::command]
pub fn set_concurrency_limit(
    app: AppHandle,
    download_mgr: State<Arc<DownloadManager>>,
    limit: usize,
) {
    download_mgr.set_concurrency(&app, limit);
}

#[tauri::command]
pub fn get_history_items(db: State<Arc<DatabaseManager>>) -> AppResult<Vec<HistoryRecord>> {
    db.get_all()
}

#[tauri::command]
pub fn delete_history_item(db: State<Arc<DatabaseManager>>, id: i64) -> AppResult<()> {
    db.delete(id)
}

#[tauri::command]
pub fn clear_history_items(db: State<Arc<DatabaseManager>>) -> AppResult<()> {
    db.clear()
}

#[tauri::command]
pub fn check_tools_status() -> AppResult<serde_json::Value> {
    let ytdlp_ver = get_ytdlp_version().ok();
    let ffmpeg_ver = get_ffmpeg_version();
    let has_ffmpeg = ffmpeg_ver.is_some();
    
    Ok(json!({
        "ytdlp_installed": ytdlp_ver.is_some(),
        "ytdlp_version": ytdlp_ver,
        "ffmpeg_installed": has_ffmpeg,
        "ffmpeg_version": ffmpeg_ver
    }))
}

#[tauri::command]
pub async fn update_ytdlp_tool() -> AppResult<String> {
    update_or_download_ytdlp().await
}

#[tauri::command]
pub async fn update_ffmpeg_tool() -> AppResult<String> {
    download_or_update_ffmpeg().await
}

#[tauri::command]
pub fn open_folder(path: String) -> AppResult<()> {
    let p = Path::new(&path);
    let target = if p.is_file() {
        p.parent().unwrap_or(p)
    } else {
        p
    };

    #[cfg(target_os = "windows")]
    {
        if p.is_file() {
            std::process::Command::new("explorer")
                .arg(format!("/select,{}", p.display()))
                .spawn()?;
        } else {
            std::process::Command::new("explorer")
                .arg(target)
                .spawn()?;
        }
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open")
            .arg(target)
            .spawn()?;
    }
    #[cfg(target_os = "linux")]
    {
        std::process::Command::new("xdg-open")
            .arg(target)
            .spawn()?;
    }

    Ok(())
}

#[tauri::command]
pub fn open_file(path: String) -> AppResult<()> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("explorer")
            .arg(&path)
            .spawn()?;
    }
    #[cfg(not(target_os = "windows"))]
    {
        std::process::Command::new("xdg-open")
            .arg(&path)
            .spawn()?;
    }
    Ok(())
}

#[tauri::command]
pub fn check_media_url(url: String) -> bool {
    is_media_url(&url)
}
