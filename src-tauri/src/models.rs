use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VideoFormat {
    pub format_id: String,
    pub ext: String,
    pub resolution: Option<String>,
    pub height: Option<u32>,
    pub width: Option<u32>,
    pub fps: Option<f64>,
    pub vcodec: Option<String>,
    pub acodec: Option<String>,
    pub filesize: Option<u64>,
    pub filesize_approx: Option<u64>,
    pub note: Option<String>,
    pub is_audio_only: bool,
    pub is_video_only: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SubtitleTrack {
    pub lang: String,
    pub name: Option<String>,
    pub ext: Option<String>,
    pub is_auto: bool,
    #[serde(default)]
    pub is_original: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlaylistEntry {
    pub id: String,
    pub title: String,
    pub url: String,
    pub duration: Option<f64>,
    pub duration_string: Option<String>,
    pub thumbnail: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MediaInspection {
    pub is_playlist: bool,
    pub id: String,
    pub title: String,
    pub url: String,
    pub channel: Option<String>,
    pub duration: Option<f64>,
    pub duration_string: Option<String>,
    pub thumbnail: Option<String>,
    pub description: Option<String>,
    pub view_count: Option<u64>,
    pub upload_date: Option<String>,
    pub language: Option<String>,
    pub formats: Vec<VideoFormat>,
    pub subtitles: Vec<SubtitleTrack>,
    pub playlist_entries: Option<Vec<PlaylistEntry>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SearchResultItem {
    pub id: String,
    pub title: String,
    pub url: String,
    pub channel: Option<String>,
    pub duration: Option<String>,
    pub thumbnail: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StartDownloadPayload {
    pub id: String,
    pub url: String,
    pub title: String,
    pub thumbnail: Option<String>,
    pub format_code: String,
    pub is_audio_only: bool,
    pub container: String,
    pub save_path: String,
    pub sub_lang: Option<String>,
    pub embed_subtitles: bool,
    pub speed_limit: Option<u64>, // in KB/s
    #[serde(default)]
    pub duration: Option<String>,
    #[serde(default)]
    pub sub_status: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DownloadProgressPayload {
    pub id: String,
    pub percent: f64,
    pub speed_str: String,
    pub eta_str: String,
    pub downloaded_bytes: u64,
    pub total_bytes: u64,
    pub status: String, // Lifecycle state: downloading, processing, paused, waiting, completed, error.
    #[serde(default)]
    pub status_code: Option<String>,
    pub error_msg: Option<String>,
    #[serde(default)]
    pub error_code: Option<String>,
    #[serde(default)]
    pub final_path: Option<String>,
    #[serde(default)]
    pub sub_status: Option<String>,
    #[serde(default)]
    pub sub_lang: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HistoryRecord {
    pub id: Option<i64>,
    pub url: String,
    pub title: String,
    pub duration: String,
    pub size: String,
    pub media_type: String, // "video" or "audio"
    pub date: String,
    pub thumb_path: String,
    pub save_path: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct AppSettings {
    pub last_save_dir: String,
    pub language: String, // "ar", "en", "system"
    pub notifications: bool,
    pub theme: String, // "auto", "dark", "light"
    pub accent_theme: String, // "orange", "blue", "emerald", "purple", "rose"
    pub concurrent_downloads: u32,
    pub speed_limit_type: String, // "unlimited", "custom"
    pub speed_limit_value: u64, // KB/s
    pub video_container: String, // "mp4", "mkv", "webm"
    pub audio_container: String, // "mp3", "m4a", "wav"
    pub embed_subtitles: bool,
    pub primary_sub_lang: String,
    pub secondary_sub_lang: String,
    pub clipboard_monitor: bool,
    pub run_in_background: bool,
    pub cookies_type: String, // "none", "chrome", "firefox", "edge", "brave"
    pub custom_cookies_path: String,
    pub first_launch: bool,
    pub remember_quality_choice: bool,
    pub preferred_video_height: u32,
    pub preferred_audio_container: String,
    #[serde(default = "default_mix_limit_type")]
    pub mix_playlist_limit_type: String, // "25", "50", "100", "200", "400", "custom"
    #[serde(default = "default_mix_limit_val")]
    pub mix_playlist_limit_value: u32,
}

fn default_mix_limit_type() -> String {
    "25".to_string()
}

fn default_mix_limit_val() -> u32 {
    25
}

impl Default for AppSettings {
    fn default() -> Self {
        let downloads = dirs::download_dir()
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_else(|| "Downloads".to_string());

        Self {
            last_save_dir: downloads,
            language: "ar".to_string(),
            notifications: true,
            theme: "dark".to_string(),
            accent_theme: "orange".to_string(),
            concurrent_downloads: 3,
            speed_limit_type: "unlimited".to_string(),
            speed_limit_value: 1024,
            video_container: "mp4".to_string(),
            audio_container: "mp3".to_string(),
            embed_subtitles: true,
            primary_sub_lang: "ar".to_string(),
            secondary_sub_lang: "en".to_string(),
            clipboard_monitor: true,
            run_in_background: true,
            cookies_type: "none".to_string(),
            custom_cookies_path: "".to_string(),
            first_launch: true,
            remember_quality_choice: false,
            preferred_video_height: 1080,
            preferred_audio_container: "mp3".to_string(),
            mix_playlist_limit_type: "25".to_string(),
            mix_playlist_limit_value: 25,
        }
    }
}


#[cfg(test)]
mod tests {
    use super::AppSettings;

    #[test]
    fn fresh_install_shows_onboarding_and_quality_memory_is_opt_in() {
        let settings = AppSettings::default();

        assert!(settings.first_launch);
        assert!(!settings.remember_quality_choice);
        assert_eq!(settings.preferred_video_height, 1080);
        assert_eq!(settings.preferred_audio_container, "mp3");
    }
}
