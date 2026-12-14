use std::time::Duration;
use serde_json::Value;
use tokio::process::Command;
use crate::binaries::get_ytdlp_path;
use crate::error::{AppError, AppResult};
use crate::models::{MediaInspection, PlaylistEntry, SubtitleTrack, VideoFormat};
use crate::process::run_with_limits;

pub async fn inspect_url(
    url: &str,
    cookies_browser: Option<&str>,
    custom_cookies: Option<&str>,
    mix_limit: Option<u32>,
) -> AppResult<MediaInspection> {
    let ytdlp_bin = get_ytdlp_path()?;

    let mut cmd = Command::new(&ytdlp_bin);
    cmd.arg("--dump-single-json");
    cmd.arg("--no-warnings");
    cmd.arg("--flat-playlist");

    let is_playlist_url = {
        let lower = url.to_lowercase();
        lower.contains("list=") || lower.contains("/playlist")
    };

    if !is_playlist_url {
        cmd.arg("--no-playlist");
    }

    let is_auto_mix = {
        let upper = url.to_uppercase();
        upper.contains("LIST=RD") || upper.contains("LIST=UL") || upper.contains("LIST=LL") || upper.contains("LIST=LM") || upper.contains("LIST=WL")
    };

    if is_auto_mix || is_playlist_url {
        let limit = mix_limit.unwrap_or(25);
        if limit > 0 {
            cmd.arg("--playlist-end").arg(limit.to_string());
        }
    }

    if let Some(browser) = cookies_browser {
        if browser != "none" && !browser.is_empty() {
            cmd.arg("--cookies-from-browser").arg(browser);
        }
    } else if let Some(custom) = custom_cookies {
        if !custom.is_empty() && std::path::Path::new(custom).exists() {
            cmd.arg("--cookies").arg(custom);
        }
    }

    cmd.arg("--");
    cmd.arg(url);

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        cmd.as_std_mut().creation_flags(0x08000000); // CREATE_NO_WINDOW
    }

    let output = run_with_limits(
        cmd,
        "فحص الرابط",
        Duration::from_secs(90),
        32 * 1024 * 1024,
        256 * 1024,
    )
    .await?;

    if !output.status.success() {
        let err = String::from_utf8_lossy(&output.stderr).to_string();
        return Err(AppError::Custom(if err.is_empty() { "فشل فحص الرابط المحدد.".to_string() } else { err }));
    }

    let stdout_str = String::from_utf8_lossy(&output.stdout);
    let json: Value = serde_json::from_str(&stdout_str)?;

    let is_playlist = json.get("_type").and_then(|t| t.as_str()) == Some("playlist");

    let id = json.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let title = json.get("title").and_then(|v| v.as_str()).unwrap_or(url).to_string();
    let channel = json.get("channel").or_else(|| json.get("uploader")).and_then(|v| v.as_str()).map(|s| s.to_string());
    let duration = json.get("duration").and_then(|v| v.as_f64());
    let duration_string = json.get("duration_string").and_then(|v| v.as_str()).map(|s| s.to_string())
        .or_else(|| duration.map(|d| {
            let total_secs = d as u64;
            let mins = total_secs / 60;
            let secs = total_secs % 60;
            format!("{:02}:{:02}", mins, secs)
        }));
    let thumbnail = json.get("thumbnail").and_then(|v| v.as_str()).map(|s| s.to_string());
    let description = json.get("description").and_then(|v| v.as_str()).map(|s| s.to_string());
    let view_count = json.get("view_count").and_then(|v| v.as_u64());
    let upload_date = json.get("upload_date").and_then(|v| v.as_str()).map(|s| s.to_string());
    let language = json.get("language").and_then(|v| v.as_str()).map(|s| s.to_string());

    // Parse formats
    let mut formats = Vec::new();
    if let Some(fmts) = json.get("formats").and_then(|v| v.as_array()) {
        for f in fmts {
            let format_id = f.get("format_id").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let ext = f.get("ext").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let resolution = f.get("resolution").and_then(|v| v.as_str()).map(|s| s.to_string());
            let height = f.get("height").and_then(|v| v.as_u64()).map(|h| h as u32);
            let width = f.get("width").and_then(|v| v.as_u64()).map(|w| w as u32);
            let fps = f.get("fps").and_then(|v| v.as_f64());
            let vcodec = f.get("vcodec").and_then(|v| v.as_str()).map(|s| s.to_string());
            let acodec = f.get("acodec").and_then(|v| v.as_str()).map(|s| s.to_string());
            let filesize = f.get("filesize").and_then(|v| v.as_u64());
            let filesize_approx = f.get("filesize_approx").and_then(|v| v.as_u64());
            let note = f.get("format_note").and_then(|v| v.as_str()).map(|s| s.to_string());

            let is_video = vcodec.as_deref().unwrap_or("none") != "none";
            let is_audio = acodec.as_deref().unwrap_or("none") != "none";

            let is_audio_only = !is_video && is_audio;
            let is_video_only = is_video && !is_audio;

            formats.push(VideoFormat {
                format_id,
                ext,
                resolution,
                height,
                width,
                fps,
                vcodec,
                acodec,
                filesize,
                filesize_approx,
                note,
                is_audio_only,
                is_video_only,
            });
        }
    }

    // Parse subtitles (filtering out live_chat and identifying original tracks)
    let mut subtitles = Vec::new();
    if let Some(subs) = json.get("subtitles").and_then(|v| v.as_object()) {
        for (lang, tracks) in subs {
            let lower = lang.to_lowercase();
            if lower.contains("live_chat") || lower.contains("chat") {
                continue;
            }
            let is_orig = lower.contains("-orig") || lower.contains("-original") || 
                language.as_deref().map(|l| lower.starts_with(&l.to_lowercase())).unwrap_or(false);

            let ext = tracks.as_array().and_then(|t| t.first()).and_then(|tr| tr.get("ext")).and_then(|e| e.as_str()).map(|s| s.to_string());
            let name = tracks.as_array().and_then(|t| t.first()).and_then(|tr| tr.get("name")).and_then(|n| n.as_str()).map(|s| s.to_string());
            subtitles.push(SubtitleTrack {
                lang: lang.clone(),
                name,
                ext,
                is_auto: false,
                is_original: is_orig,
            });
        }
    }
    if let Some(auto_subs) = json.get("automatic_captions").and_then(|v| v.as_object()) {
        for (lang, tracks) in auto_subs {
            let lower = lang.to_lowercase();
            if lower.contains("live_chat") || lower.contains("chat") {
                continue;
            }
            // Skip if already in manual subtitles with exact language code
            if subtitles.iter().any(|s| s.lang == *lang) {
                continue;
            }
            let is_orig = lower.contains("-orig") || lower.contains("-original") || 
                language.as_deref().map(|l| lower.starts_with(&l.to_lowercase())).unwrap_or(false);

            let ext = tracks.as_array().and_then(|t| t.first()).and_then(|tr| tr.get("ext")).and_then(|e| e.as_str()).map(|s| s.to_string());
            let name = tracks.as_array().and_then(|t| t.first()).and_then(|tr| tr.get("name")).and_then(|n| n.as_str()).map(|s| s.to_string());
            subtitles.push(SubtitleTrack {
                lang: lang.clone(),
                name,
                ext,
                is_auto: true,
                is_original: is_orig,
            });
        }
    }

    // Parse playlist entries if playlist
    let mut playlist_entries = None;
    if is_playlist {
        if let Some(entries) = json.get("entries").and_then(|v| v.as_array()) {
            let mut list = Vec::new();
            for item in entries {
                let entry_id = item.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let entry_title = item.get("title").and_then(|v| v.as_str()).unwrap_or("").to_string();
                let entry_url = item.get("url").and_then(|v| v.as_str())
                    .map(|s| s.to_string())
                    .unwrap_or_else(|| format!("https://www.youtube.com/watch?v={}", entry_id));
                let entry_dur = item.get("duration").and_then(|v| v.as_f64());
                let entry_dur_str = entry_dur.map(|d| {
                    let s = d as u64;
                    format!("{:02}:{:02}", s / 60, s % 60)
                });
                let entry_thumb = item.get("thumbnail").or_else(|| item.get("thumbnails").and_then(|t| t.as_array()).and_then(|a| a.last()).and_then(|t| t.get("url"))).and_then(|v| v.as_str()).map(|s| s.to_string());

                list.push(PlaylistEntry {
                    id: entry_id,
                    title: entry_title,
                    url: entry_url,
                    duration: entry_dur,
                    duration_string: entry_dur_str,
                    thumbnail: entry_thumb,
                });
            }
            playlist_entries = Some(list);
        }
    }

    Ok(MediaInspection {
        is_playlist,
        id,
        title,
        url: url.to_string(),
        channel,
        duration,
        duration_string,
        thumbnail,
        description,
        view_count,
        upload_date,
        language,
        formats,
        subtitles,
        playlist_entries,
    })
}
