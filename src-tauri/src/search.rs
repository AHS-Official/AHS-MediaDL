use std::time::Duration;
use serde_json::Value;
use tokio::process::Command;
use crate::binaries::get_ytdlp_path;
use crate::error::{AppError, AppResult};
use crate::models::SearchResultItem;
use crate::process::run_with_limits;

pub async fn search_youtube(query: &str, limit: usize) -> AppResult<Vec<SearchResultItem>> {
    let ytdlp_bin = get_ytdlp_path()?;
    let search_arg = format!("ytsearch{}:{}", limit, query);

    let mut cmd = Command::new(&ytdlp_bin);
    cmd.arg("--dump-single-json");
    cmd.arg("--flat-playlist");
    cmd.arg("--no-warnings");
    cmd.arg("--");
    cmd.arg(&search_arg);

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        cmd.as_std_mut().creation_flags(0x08000000); // CREATE_NO_WINDOW
    }

    let output = run_with_limits(
        cmd,
        "البحث في يوتيوب",
        Duration::from_secs(45),
        8 * 1024 * 1024,
        256 * 1024,
    )
    .await?;

    if !output.status.success() {
        let err = String::from_utf8_lossy(&output.stderr).to_string();
        return Err(AppError::Custom(if err.is_empty() { "فشل البحث في يوتيوب.".to_string() } else { err }));
    }

    let stdout_str = String::from_utf8_lossy(&output.stdout);
    let json: Value = serde_json::from_str(&stdout_str)?;

    let mut items = Vec::new();
    if let Some(entries) = json.get("entries").and_then(|v| v.as_array()) {
        for entry in entries {
            let id = entry.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
            if id.is_empty() {
                continue;
            }
            let title = entry.get("title").and_then(|v| v.as_str()).unwrap_or("بدون عنوان").to_string();
            let url = format!("https://www.youtube.com/watch?v={}", id);
            let channel = entry.get("channel").or_else(|| entry.get("uploader")).and_then(|v| v.as_str()).map(|s| s.to_string());
            
            let duration = entry.get("duration").and_then(|v| v.as_f64()).map(|d| {
                let secs = d as u64;
                format!("{:02}:{:02}", secs / 60, secs % 60)
            }).or_else(|| entry.get("duration_string").and_then(|v| v.as_str()).map(|s| s.to_string()));

            let thumbnail = entry.get("thumbnail")
                .or_else(|| entry.get("thumbnails").and_then(|t| t.as_array()).and_then(|a| a.last()).and_then(|t| t.get("url")))
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .or_else(|| Some(format!("https://img.youtube.com/vi/{}/hqdefault.jpg", id)));

            items.push(SearchResultItem {
                id,
                title,
                url,
                channel,
                duration,
                thumbnail,
            });
        }
    }

    Ok(items)
}
