use std::collections::{HashMap, VecDeque};
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::thread::JoinHandle;

use parking_lot::Mutex;
use regex::Regex;
use tauri::{AppHandle, Emitter};
use tauri_plugin_notification::NotificationExt;

use crate::binaries::{get_ffmpeg_path, get_ytdlp_path};
use crate::database::DatabaseManager;
use crate::error::AppResult;
use crate::models::{DownloadProgressPayload, HistoryRecord, StartDownloadPayload};
use crate::settings::SettingsManager;

struct RunningTask {
    child_id: u32,
    payload: StartDownloadPayload,
    captured_paths: Arc<Mutex<Vec<PathBuf>>>,
    worker: Arc<Mutex<Option<JoinHandle<()>>>>,
}

struct PausedTask {
    payload: StartDownloadPayload,
    captured_paths: Vec<PathBuf>,
}

struct QueueState {
    active_tasks: HashMap<String, RunningTask>,
    active_order: VecDeque<String>,
    paused_tasks: HashMap<String, PausedTask>,
    paused_order: VecDeque<String>,
    pending_queue: VecDeque<StartDownloadPayload>,
    max_concurrent: usize,
    queue_paused: bool,
}

impl QueueState {
    fn track_paused_id(&mut self, task_id: &str) {
        track_id_once(&mut self.paused_order, task_id);
    }

    fn insert_paused_task(&mut self, task: PausedTask) {
        let task_id = task.payload.id.clone();
        self.track_paused_id(&task_id);
        self.paused_tasks.insert(task_id, task);
    }

    fn remove_paused_task(&mut self, task_id: &str) -> Option<PausedTask> {
        self.paused_order
            .retain(|queued_id| queued_id.as_str() != task_id);
        self.paused_tasks.remove(task_id)
    }

    fn track_active_id(&mut self, task_id: &str) {
        self.active_order
            .retain(|active_id| active_id.as_str() != task_id);
        self.active_order.push_back(task_id.to_string());
    }

    fn remove_active_id(&mut self, task_id: &str) {
        self.active_order
            .retain(|active_id| active_id.as_str() != task_id);
    }
}

fn track_id_once(order: &mut VecDeque<String>, task_id: &str) {
    if !order.iter().any(|queued_id| queued_id.as_str() == task_id) {
        order.push_back(task_id.to_string());
    }
}

#[derive(Clone)]
pub struct DownloadManager {
    state: Arc<Mutex<QueueState>>,
    db: Arc<DatabaseManager>,
    settings: Arc<SettingsManager>,
}

const FINAL_PATH_MARKER: &str = "__AHS_MEDIA_FINAL_PATH__:";

fn parse_final_path_line(line: &str) -> Option<PathBuf> {
    let value = line.trim().strip_prefix(FINAL_PATH_MARKER)?.trim();
    let value = value.trim_matches('"').trim();
    if value.is_empty() {
        None
    } else {
        Some(PathBuf::from(value))
    }
}

fn verified_final_file(path: Option<PathBuf>) -> Option<PathBuf> {
    path.filter(|candidate| candidate.is_file())
}

fn language_code_matches(requested: &str, actual: &str) -> bool {
    let requested = requested
        .split(['-', '_', '.'])
        .next()
        .unwrap_or(requested)
        .trim()
        .to_ascii_lowercase();
    let actual = actual
        .split(['-', '_', '.'])
        .next()
        .unwrap_or(actual)
        .trim()
        .to_ascii_lowercase();

    if requested.is_empty() || actual.is_empty() {
        return false;
    }
    if requested == actual {
        return true;
    }

    let aliases: &[&str] = match requested.as_str() {
        "ar" => &["ara"],
        "en" => &["eng"],
        "es" => &["spa"],
        "fr" => &["fra", "fre"],
        "de" => &["deu", "ger"],
        "it" => &["ita"],
        "pt" => &["por"],
        "ru" => &["rus"],
        "ja" => &["jpn"],
        "zh" => &["zho", "chi"],
        "tr" => &["tur"],
        "ko" => &["kor"],
        "hi" => &["hin"],
        "ur" => &["urd"],
        "fa" => &["fas", "per"],
        "nl" => &["nld", "dut"],
        "pl" => &["pol"],
        "uk" => &["ukr"],
        "sv" => &["swe"],
        "no" => &["nor"],
        "fi" => &["fin"],
        "da" => &["dan"],
        "el" => &["ell", "gre"],
        "he" => &["heb"],
        "id" => &["ind"],
        "vi" => &["vie"],
        "th" => &["tha"],
        "ms" => &["msa"],
        _ => &[],
    };
    aliases.contains(&actual.as_str())
}

fn parse_subtitle_streams(output: &[u8], requested_lang: &str) -> Option<bool> {
    let value: serde_json::Value = serde_json::from_slice(output).ok()?;
    let streams = value.get("streams")?.as_array()?;
    if streams.is_empty() {
        return Some(false);
    }

    let requested = requested_lang.trim();
    if requested.is_empty()
        || requested.eq_ignore_ascii_case("best")
        || requested.eq_ignore_ascii_case("all")
        || requested.contains(".*")
    {
        return Some(true);
    }

    let requested_codes: Vec<&str> = requested
        .split(',')
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .collect();
    Some(streams.iter().any(|stream| {
        let language = stream
            .get("tags")
            .and_then(|tags| tags.get("language"))
            .and_then(serde_json::Value::as_str);
        language.is_some_and(|actual| {
            requested_codes
                .iter()
                .any(|code| language_code_matches(code, actual))
        })
    }))
}

fn has_requested_subtitle_stream(path: &Path, requested_lang: &str) -> Option<bool> {
    let ffprobe_path = crate::binaries::get_ffprobe_path()?;
    let mut command = Command::new(ffprobe_path);
    crate::process::sanitize_std_command(&mut command);
    command.args([
        "-v",
        "error",
        "-select_streams",
        "s",
        "-show_entries",
        "stream=index:stream_tags=language",
        "-of",
        "json",
    ]);
    command.arg(path);

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }

    let output = command.output().ok()?;
    if !output.status.success() {
        return None;
    }

    parse_subtitle_streams(&output.stdout, requested_lang)
}

fn resolve_subtitle_status(
    embed_subtitles: bool,
    previous_status: Option<&str>,
    subtitle_language: Option<String>,
    probe_result: Option<bool>,
) -> (Option<String>, Option<String>) {
    if previous_status == Some("failed") {
        (Some("failed".to_string()), subtitle_language)
    } else if embed_subtitles {
        let verified = probe_result.unwrap_or(false);
        (
            Some(if verified { "downloaded" } else { "failed" }.to_string()),
            subtitle_language,
        )
    } else {
        (None, None)
    }
}

fn download_error_payload(
    task_id: String,
    message: String,
    error_code: &str,
    sub_status: Option<String>,
    sub_lang: Option<String>,
) -> DownloadProgressPayload {
    DownloadProgressPayload {
        id: task_id,
        percent: 0.0,
        speed_str: String::new(),
        eta_str: String::new(),
        downloaded_bytes: 0,
        total_bytes: 0,
        status: "error".to_string(),
        status_code: Some("error".to_string()),
        error_msg: Some(message),
        error_code: Some(error_code.to_string()),
        final_path: None,
        sub_status,
        sub_lang,
    }
}

fn emit_download_error(
    app: &AppHandle,
    task_id: String,
    message: String,
    error_code: &str,
    sub_status: Option<String>,
    sub_lang: Option<String>,
) {
    let _ = app.emit(
        "download-progress",
        download_error_payload(task_id, message, error_code, sub_status, sub_lang),
    );
}

/// Remove only files derived from the exact destination reported by yt-dlp.
/// Never infer ownership from a title prefix: separate downloads can have
/// identical or very similar titles.
fn cleanup_partial_files(captured_paths: &[PathBuf]) {
    for path in captured_paths {
        let _ = std::fs::remove_file(path);

        if let Some(extension) = path.extension().and_then(|ext| ext.to_str()) {
            let _ = std::fs::remove_file(path.with_extension(format!("{extension}.part")));
            let _ = std::fs::remove_file(path.with_extension(format!("{extension}.ytdl")));
        }
    }
}

/// Keep output names isolated between concurrent tasks, including two
/// downloads that resolve to the same video title and extension.
fn task_output_suffix(task_id: &str) -> String {
    // Keep a short readable prefix, then append a stable hash of the original
    // ID so sanitization cannot make two different IDs share an output name.
    let prefix: String = task_id
        .chars()
        .filter(|character| character.is_ascii_alphanumeric() || matches!(character, '-' | '_'))
        .take(24)
        .collect();

    let mut hash = 0xcbf29ce484222325_u64;
    for byte in task_id.as_bytes() {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x100000001b3);
    }

    let readable_prefix = if prefix.is_empty() { "task" } else { &prefix };
    format!("{readable_prefix}-{hash:016x}")
}

fn add_captured_path(paths: &Arc<Mutex<Vec<PathBuf>>>, path: PathBuf) {
    let mut captured_paths = paths.lock();
    if !captured_paths.contains(&path) {
        captured_paths.push(path);
    }
}


impl DownloadManager {
    pub fn new(db: Arc<DatabaseManager>, settings: Arc<SettingsManager>, max_concurrent: usize) -> Self {
        Self {
            state: Arc::new(Mutex::new(QueueState {
                active_tasks: HashMap::new(),
                active_order: VecDeque::new(),
                paused_tasks: HashMap::new(),
                paused_order: VecDeque::new(),
                pending_queue: VecDeque::new(),
                max_concurrent: if max_concurrent == 0 { 3 } else { max_concurrent },
                queue_paused: false,
            })),
            db,
            settings,
        }
    }

    pub fn active_count(&self) -> usize {
        let s = self.state.lock();
        s.active_tasks.len()
    }

    pub fn set_concurrency(&self, app: &AppHandle, limit: usize) {
        let mut s = self.state.lock();
        s.max_concurrent = if limit == 0 { 3 } else { limit };
        drop(s);
        self.process_queue(app);
    }

    pub fn enqueue_download(&self, app: AppHandle, payload: StartDownloadPayload) -> AppResult<()> {
        let (should_start, should_pause) = {
            let mut s = self.state.lock();
            if s.queue_paused {
                s.insert_paused_task(PausedTask {
                    payload: payload.clone(),
                    captured_paths: Vec::new(),
                });
                (false, true)
            } else if s.active_tasks.len() < s.max_concurrent {
                (true, false)
            } else {
                s.pending_queue.push_back(payload.clone());
                (false, false)
            }
        };

        if should_start {
            self.spawn_download_process(app, payload)?;
        } else if should_pause {
            let _ = app.emit("download-progress", DownloadProgressPayload {
                id: payload.id,
                percent: 0.0,
                speed_str: String::new(),
                eta_str: "".to_string(),
                downloaded_bytes: 0,
                total_bytes: 0,
                status: "paused".to_string(),
                status_code: Some("paused".to_string()),
                error_msg: None,
                error_code: None,
                final_path: None,
                sub_status: None,
                sub_lang: None,
            });
        } else {
            let _ = app.emit("download-progress", DownloadProgressPayload {
                id: payload.id,
                percent: 0.0,
                speed_str: String::new(),
                eta_str: "".to_string(),
                downloaded_bytes: 0,
                total_bytes: 0,
                status: "waiting".to_string(),
                status_code: Some("waiting".to_string()),
                error_msg: None,
                error_code: None,
                final_path: None,
                sub_status: None,
                sub_lang: None,
            });
        }

        Ok(())
    }

    fn spawn_download_process(&self, app: AppHandle, payload: StartDownloadPayload) -> AppResult<()> {
        let ytdlp_path = get_ytdlp_path()?;
        let task_id = payload.id.clone();

        let mut cmd = Command::new(&ytdlp_path);
        crate::process::sanitize_std_command(&mut cmd);
        cmd.arg("--newline");
        cmd.arg("--no-color");
        // Ask yt-dlp for the actual post-processed path. Title-based directory
        // scans can accidentally return a previous download with a similar name.
        cmd.arg("--print");
        cmd.arg(format!("after_move:{FINAL_PATH_MARKER}%(filepath)s"));
        // --print implies --quiet. Re-enable progress explicitly so the
        // existing progress-template consumer continues receiving updates.
        cmd.arg("--progress");
        cmd.arg("--progress-template");
        cmd.arg("%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s");

        // Cookies from user settings
        let current_settings = self.settings.get();
        if current_settings.cookies_type != "none" && !current_settings.cookies_type.is_empty() {
            cmd.arg("--cookies-from-browser").arg(&current_settings.cookies_type);
        } else if !current_settings.custom_cookies_path.is_empty()
            && Path::new(&current_settings.custom_cookies_path).exists()
        {
            cmd.arg("--cookies").arg(&current_settings.custom_cookies_path);
        }

        // FFmpeg directory
        if let Some(ffmpeg) = get_ffmpeg_path() {
            if let Some(parent) = ffmpeg.parent() {
                cmd.arg("--ffmpeg-location").arg(parent);
            }
        }

        // Save output template
        let save_dir = Path::new(&payload.save_path);
        let output_suffix = task_output_suffix(&payload.id);
        let out_template = save_dir.join(format!("%(title).150B [ahs-{output_suffix}].%(ext)s"));
        cmd.arg("-o").arg(out_template.to_string_lossy().to_string());

        // Audio vs Video
        if payload.is_audio_only {
            cmd.arg("-x");
            cmd.arg("--audio-format").arg(&payload.container);
            // Match the MP3 option advertised in the UI. yt-dlp otherwise
            // chooses its default FFmpeg quality, which is not guaranteed
            // to produce a 320 kbps MP3.
            if payload.container.eq_ignore_ascii_case("mp3") {
                cmd.arg("--audio-quality").arg("320K");
            }
        } else {
            if !payload.format_code.is_empty() {
                cmd.arg("-f").arg(&payload.format_code);
            }
            if !payload.container.is_empty() {
                cmd.arg("--merge-output-format").arg(&payload.container);
            }
        }

        // Subtitles
        if payload.embed_subtitles {
            let sub_pattern = match &payload.sub_lang {
                Some(lang) if lang == "best" || lang.is_empty() => {
                    format!("{},{},.*-orig", current_settings.primary_sub_lang, current_settings.secondary_sub_lang)
                }
                Some(lang) => lang.clone(),
                None => format!("{},{},.*-orig", current_settings.primary_sub_lang, current_settings.secondary_sub_lang),
            };

            cmd.arg("--write-subs");
            cmd.arg("--write-auto-subs");
            cmd.arg("--sub-langs").arg(&sub_pattern);
            cmd.arg("--embed-subs");
        }

        // Rate limit
        if let Some(speed_limit) = payload.speed_limit {
            if speed_limit > 0 {
                cmd.arg("-r").arg(format!("{}K", speed_limit));
            }
        }

        // Network resilience & smart retries
        cmd.arg("--retries").arg("10");
        cmd.arg("--fragment-retries").arg("10");
        cmd.arg("--retry-sleep").arg("exp=1:5");

        // Enforce single video download: never cascade into full playlists
        cmd.arg("--no-playlist");

        // Argument separation flag to prevent CLI argument injection
        cmd.arg("--");
        cmd.arg(&payload.url);

        cmd.stdout(Stdio::piped());
        cmd.stderr(Stdio::piped());

        #[cfg(target_os = "windows")]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
        }

        // Put yt-dlp in its own process group so FFmpeg/ffprobe descendants
        // inherit the group and can be terminated together on Unix systems.
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            cmd.process_group(0);
        }

        let captured_paths = Arc::new(Mutex::new(Vec::<PathBuf>::new()));
        // Serialize the final queue check, process spawn, and active-task
        // registration with Pause All. Without holding this lock, a task can
        // pass the initial queue check, then start after Pause All has already
        // collected its active-task IDs.
        let mut state = self.state.lock();
        if state.queue_paused {
            state.insert_paused_task(PausedTask {
                payload: payload.clone(),
                captured_paths: Vec::new(),
            });
            drop(state);
            let _ = app.emit("download-progress", DownloadProgressPayload {
                id: task_id,
                percent: 0.0,
                speed_str: String::new(),
                eta_str: "".to_string(),
                downloaded_bytes: 0,
                total_bytes: 0,
                status: "paused".to_string(),
                status_code: Some("paused".to_string()),
                error_msg: None,
                error_code: None,
                final_path: None,
                sub_status: None,
                sub_lang: None,
            });
            return Ok(());
        }

        // process_queue can be called by multiple completion/pause events.
        // Recheck capacity here so concurrent callers cannot overfill it.
        if state.active_tasks.len() >= state.max_concurrent {
            state.pending_queue.push_back(payload.clone());
            drop(state);
            let _ = app.emit("download-progress", DownloadProgressPayload {
                id: task_id,
                percent: 0.0,
                speed_str: String::new(),
                eta_str: "".to_string(),
                downloaded_bytes: 0,
                total_bytes: 0,
                status: "waiting".to_string(),
                status_code: Some("waiting".to_string()),
                error_msg: None,
                error_code: None,
                final_path: None,
                sub_status: None,
                sub_lang: None,
            });
            return Ok(());
        }

        let mut child = cmd.spawn().map_err(|e| crate::error::AppError::Downloader(format!("فشل بدء التحميل: {}", e)))?;
        let child_id = child.id();
        let stdout = match child.stdout.take() {
            Some(stdout) => stdout,
            None => {
                kill_process(child_id);
                return Err(crate::error::AppError::Downloader("فشل الوصول إلى مخرجات العملية".to_string()));
            }
        };
        let stderr = child.stderr.take();

        let stderr_buf = Arc::new(Mutex::new(String::new()));
        let stderr_buf_clone = stderr_buf.clone();
        let worker_handle_slot = Arc::new(Mutex::new(None));

        state.active_tasks.insert(
            task_id.clone(),
            RunningTask {
                child_id,
                payload: payload.clone(),
                captured_paths: captured_paths.clone(),
                worker: worker_handle_slot.clone(),
            },
        );
        state.track_active_id(&task_id);

        // Emit while the queue lock is still held, preserving the event order
        // relative to a Pause All request that follows this registration.
        let _ = app.emit("download-progress", DownloadProgressPayload {
            id: task_id.clone(),
            percent: 0.0,
            speed_str: String::new(),
            eta_str: "--:--".to_string(),
            downloaded_bytes: 0,
            total_bytes: 0,
            status: "downloading".to_string(),
            status_code: Some("connecting".to_string()),
            error_msg: None,
            error_code: None,
            final_path: None,
            sub_status: None,
            sub_lang: payload.sub_lang.clone(),
        });

        if let Some(mut err_reader) = stderr {
            std::thread::spawn(move || {
                let mut buf = String::new();
                let _ = std::io::Read::read_to_string(&mut err_reader, &mut buf);
                *stderr_buf_clone.lock() = buf;
            });
        }

        let task_id_clone = task_id.clone();
        let payload_clone = payload.clone();
        let app_clone = app.clone();
        let db = self.db.clone();
        let mgr = self.clone();
        let captured_paths_clone = captured_paths.clone();

        // Spawn background thread to stream stdout
        let worker_handle = std::thread::spawn(move || {
            let reader = BufReader::new(stdout);
            let percent_regex = Regex::new(r"(\d+(?:\.\d+)?)%").unwrap();

            let is_video_plus_audio = !payload_clone.is_audio_only && (
                payload_clone.format_code.contains('+') || payload_clone.format_code.is_empty() || payload_clone.format_code.contains("bestvideo")
            );
            let mut download_phase: u8 = 1;
            let mut last_raw_percent: f64 = 0.0;
            let mut reported_final_path: Option<PathBuf> = None;

            for line in reader.lines().flatten() {
                let trimmed = line.trim();
                if let Some(path) = parse_final_path_line(trimmed) {
                    reported_final_path = Some(path);
                    continue;
                }

                // Check for destination reporting
                if let Some(dest) = trimmed.strip_prefix("[download] Destination:") {
                    let p = PathBuf::from(dest.trim().trim_matches('"'));
                    add_captured_path(&captured_paths_clone, p);
                    // Detect audio stream phase
                    let lower = dest.to_lowercase();
                    if is_video_plus_audio && (lower.contains(".f140.") || lower.contains(".f251.") || lower.ends_with(".m4a") || lower.ends_with(".opus") || lower.ends_with(".mp3")) {
                        download_phase = 2;
                    }
                } else if trimmed.starts_with("[Merger] Merging formats into ") {
                    if let Some(start) = trimmed.find('"') {
                        if let Some(end) = trimmed.rfind('"') {
                            if start < end {
                                let merged_path = &trimmed[start + 1..end];
                                let p = PathBuf::from(merged_path.trim());
                                add_captured_path(&captured_paths_clone, p);
                            }
                        }
                    }
                    let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                        id: task_id_clone.clone(),
                        percent: 99.0,
                        speed_str: String::new(),
                        eta_str: "00:00".to_string(),
                        downloaded_bytes: 0,
                        total_bytes: 0,
                        status: "processing".to_string(),
                        status_code: Some("merging".to_string()),
                        error_msg: None,
                        error_code: None,
                        final_path: None,
                        sub_status: None,
                        sub_lang: payload_clone.sub_lang.clone(),
                    });
                } else if let Some(dest) = trimmed.strip_prefix("[ExtractAudio] Destination:") {
                    let p = PathBuf::from(dest.trim().trim_matches('"'));
                    add_captured_path(&captured_paths_clone, p);
                    let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                        id: task_id_clone.clone(),
                        percent: 99.0,
                        speed_str: String::new(),
                        eta_str: "00:00".to_string(),
                        downloaded_bytes: 0,
                        total_bytes: 0,
                        status: "processing".to_string(),
                        status_code: Some("extracting_audio".to_string()),
                        error_msg: None,
                        error_code: None,
                        final_path: None,
                        sub_status: None,
                        sub_lang: payload_clone.sub_lang.clone(),
                    });
                }

                // Detect network retry / reconnecting state
                if trimmed.contains("Retrying") || trimmed.contains("Connection reset") || trimmed.contains("timed out") || trimmed.contains("Network is unreachable") {
                    let current_pct = if is_video_plus_audio {
                        if download_phase == 2 { 85.0 + (last_raw_percent * 0.13) } else { last_raw_percent * 0.85 }
                    } else {
                        last_raw_percent
                    };
                    let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                        id: task_id_clone.clone(),
                        percent: current_pct,
                        speed_str: String::new(),
                        eta_str: "--:--".to_string(),
                        downloaded_bytes: 0,
                        total_bytes: 0,
                        status: "downloading".to_string(),
                        status_code: Some("retrying".to_string()),
                        error_msg: None,
                        error_code: None,
                        final_path: None,
                        sub_status: None,
                        sub_lang: payload_clone.sub_lang.clone(),
                    });
                }

                // Format: %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s
                let parts: Vec<&str> = trimmed.split('|').collect();
                if parts.len() >= 5 {
                    let pct_str = parts[0].replace('%', "").trim().to_string();
                    let raw_pct: f64 = pct_str.parse().unwrap_or(0.0);

                    // Phase switch detection: if raw percentage dropped sharply from >65% to <25%, we entered Phase 2 (audio)
                    if is_video_plus_audio && download_phase == 1 && last_raw_percent > 65.0 && raw_pct < 25.0 {
                        download_phase = 2;
                    }
                    last_raw_percent = raw_pct;

                    // Smooth mapped percentage
                    let percent: f64 = if is_video_plus_audio {
                        if download_phase == 1 {
                            raw_pct * 0.85
                        } else {
                            85.0 + (raw_pct * 0.13)
                        }
                    } else {
                        raw_pct
                    };

                    let speed_str = parts[1].trim().to_string();
                    let eta_str = parts[2].trim().to_string();
                    let downloaded_bytes: u64 = parts[3].trim().parse().unwrap_or(0);
                    let total_bytes: u64 = parts[4].trim().parse().unwrap_or(0);

                    let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                        id: task_id_clone.clone(),
                        percent,
                        speed_str,
                        eta_str,
                        downloaded_bytes,
                        total_bytes,
                        status: "downloading".to_string(),
                        status_code: Some("downloading".to_string()),
                        error_msg: None,
                        error_code: None,
                        final_path: None,
                        sub_status: None,
                        sub_lang: payload_clone.sub_lang.clone(),
                    });
                } else if trimmed.contains("[Merger]") || trimmed.contains("[ExtractAudio]") || trimmed.contains("[EmbedSubtitle]") {
                    let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                        id: task_id_clone.clone(),
                        percent: 99.0,
                        speed_str: String::new(),
                        eta_str: "00:00".to_string(),
                        downloaded_bytes: 0,
                        total_bytes: 0,
                        status: "processing".to_string(),
                        status_code: Some("merging".to_string()),
                        error_msg: None,
                        error_code: None,
                        final_path: None,
                        sub_status: None,
                        sub_lang: payload_clone.sub_lang.clone(),
                    });
                } else if let Some(caps) = percent_regex.captures(trimmed) {
                    if let Some(m) = caps.get(1) {
                        let raw_pct: f64 = m.as_str().parse().unwrap_or(0.0);
                        if is_video_plus_audio && download_phase == 1 && last_raw_percent > 65.0 && raw_pct < 25.0 {
                            download_phase = 2;
                        }
                        last_raw_percent = raw_pct;

                        let percent: f64 = if is_video_plus_audio {
                            if download_phase == 1 {
                                raw_pct * 0.85
                            } else {
                                85.0 + (raw_pct * 0.13)
                            }
                        } else {
                            raw_pct
                        };

                        let speed_extracted = if let Some(at_idx) = trimmed.find(" at ") {
                            let after_at = &trimmed[at_idx + 4..];
                            after_at.split_whitespace().next().unwrap_or("").to_string()
                        } else {
                            "".to_string()
                        };
                        let eta_extracted = if let Some(eta_idx) = trimmed.find("ETA ") {
                            let after_eta = &trimmed[eta_idx + 4..];
                            after_eta.split_whitespace().next().unwrap_or("").to_string()
                        } else {
                            "".to_string()
                        };

                        let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                            id: task_id_clone.clone(),
                            percent,
                            speed_str: speed_extracted,
                            eta_str: eta_extracted,
                            downloaded_bytes: 0,
                            total_bytes: 0,
                            status: "downloading".to_string(),
                            status_code: Some("downloading".to_string()),
                            error_msg: None,
                            error_code: None,
                            final_path: None,
                            sub_status: None,
                            sub_lang: payload_clone.sub_lang.clone(),
                        });
                    }
                }
            }

            let status = child.wait();

            // Check if task was paused or removed
            let is_still_active = {
                let mut s = mgr.state.lock();
                let removed = s.active_tasks.remove(&task_id_clone).is_some();
                if removed {
                    s.remove_active_id(&task_id_clone);
                }
                removed
            };

            if is_still_active {
                match status {
                    Ok(exit_code) if exit_code.success() => {
                        // Only complete a task when yt-dlp reported its exact
                        // post-processed output and that path is a real file.
                        let final_file_path = verified_final_file(reported_final_path);
                        let Some(final_file_path) = final_file_path else {
                            emit_download_error(
                                &app_clone,
                                task_id_clone.clone(),
                                "The downloader finished without a valid final file.".to_string(),
                                "missing_final_file",
                                if payload_clone.embed_subtitles
                                    || payload_clone.sub_status.as_deref() == Some("failed")
                                {
                                    Some("failed".to_string())
                                } else {
                                    None
                                },
                                payload_clone.sub_lang.clone(),
                            );
                            // Do not record the save directory or an older file
                            // as a successful download.
                            mgr.process_queue(&app_clone);
                            return;
                        };

                        let final_path_str = final_file_path.to_string_lossy().to_string();

                        // Measure exact size on disk
                        let size_str = if final_file_path.is_file() {
                            if let Ok(meta) = std::fs::metadata(&final_file_path) {
                                let mb = (meta.len() as f64) / (1024.0 * 1024.0);
                                if mb >= 1024.0 {
                                    format!("{:.2} GB", mb / 1024.0)
                                } else {
                                    format!("{:.1} MB", mb)
                                }
                            } else {
                                "".to_string()
                            }
                        } else {
                            "".to_string()
                        };

                        let subtitle_probe = if payload_clone.embed_subtitles
                            && payload_clone.sub_status.as_deref() != Some("failed")
                        {
                            payload_clone
                                .sub_lang
                                .as_deref()
                                .and_then(|language| {
                                    has_requested_subtitle_stream(&final_file_path, language)
                                })
                        } else {
                            None
                        };
                        let (sub_status_val, sub_lang_val) = resolve_subtitle_status(
                            payload_clone.embed_subtitles,
                            payload_clone.sub_status.as_deref(),
                            payload_clone.sub_lang.clone(),
                            subtitle_probe,
                        );

                        let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                            id: task_id_clone.clone(),
                            percent: 100.0,
                            speed_str: String::new(),
                            eta_str: "00:00".to_string(),
                            downloaded_bytes: 0,
                            total_bytes: 0,
                            status: "completed".to_string(),
                            status_code: Some("completed".to_string()),
                            error_msg: None,
                            error_code: None,
                            final_path: Some(final_path_str.clone()),
                            sub_status: sub_status_val,
                            sub_lang: sub_lang_val,
                        });

                        // Show desktop notification if enabled
                        let notification_settings = mgr.settings.get();
                        if notification_settings.notifications {
                            let (notification_title, notification_body) =
                                if notification_settings.language == "en" {
                                    ("Download complete", format!("Downloaded: {}", payload_clone.title))
                                } else {
                                    ("اكتمل التحميل", format!("تم تحميل: {}", payload_clone.title))
                                };
                            let _ = app_clone.notification()
                                .builder()
                                .title(notification_title)
                                .body(&notification_body)
                                .show();
                        }

                        // Record to history
                        let now = chrono::Local::now().format("%Y-%m-%d %H:%M").to_string();
                        let record = HistoryRecord {
                            id: None,
                            url: payload_clone.url,
                            title: payload_clone.title,
                            duration: payload_clone.duration.unwrap_or_default(),
                            size: size_str,
                            media_type: if payload_clone.is_audio_only { "audio" } else { "video" }.to_string(),
                            date: now,
                            thumb_path: payload_clone.thumbnail.unwrap_or_default(),
                            save_path: final_path_str,
                        };
                        let _ = db.insert(&record);
                    }
                    _ => {
                        let mut err_msg = "فشل التحميل".to_string();
                        let buf = stderr_buf.lock().clone();
                        if !buf.trim().is_empty() {
                            err_msg = buf;
                        }

                        // Subtitle failure resilience fallback
                        let lower_err = err_msg.to_lowercase();
                        let is_sub_err = lower_err.contains("subtitle") || lower_err.contains("subtitles");
                        if payload_clone.embed_subtitles && payload_clone.sub_lang.is_some() && is_sub_err {
                            let mut fallback_payload = payload_clone.clone();
                            fallback_payload.embed_subtitles = false;
                            fallback_payload.sub_status = Some("failed".to_string());

                            let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                                id: task_id_clone.clone(),
                                percent: 0.0,
                                speed_str: String::new(),
                                eta_str: "--:--".to_string(),
                                downloaded_bytes: 0,
                                total_bytes: 0,
                                status: "downloading".to_string(),
                                status_code: Some("subtitle_fallback".to_string()),
                                error_msg: None,
                                error_code: None,
                                final_path: None,
                                sub_status: Some("failed".to_string()),
                                sub_lang: payload_clone.sub_lang.clone(),
                            });

                            let fallback_id = fallback_payload.id.clone();
                            let fallback_lang = fallback_payload.sub_lang.clone();
                            if let Err(error) = mgr.spawn_download_process(app_clone.clone(), fallback_payload) {
                                emit_download_error(
                                    &app_clone,
                                    fallback_id,
                                    format!("{error}"),
                                    "subtitle_fallback_failed",
                                    Some("failed".to_string()),
                                    fallback_lang,
                                );
                            }
                            return;
                        }

                        let _ = app_clone.emit("download-progress", DownloadProgressPayload {
                            id: task_id_clone.clone(),
                            percent: 0.0,
                            speed_str: "".to_string(),
                            eta_str: "".to_string(),
                            downloaded_bytes: 0,
                            total_bytes: 0,
                            status: "error".to_string(),
                            status_code: Some("error".to_string()),
                            error_msg: Some(err_msg),
                            error_code: Some("download_failed".to_string()),
                            final_path: None,
                            sub_status: None,
                            sub_lang: None,
                        });
                    }
                }
            }

            // Process next in queue
            mgr.process_queue(&app_clone);
        });
        *worker_handle_slot.lock() = Some(worker_handle);
        drop(state);

        Ok(())
    }

    pub fn process_queue(&self, app: &AppHandle) {
        loop {
            let next_payload = {
                let mut state = self.state.lock();
                if state.queue_paused || state.active_tasks.len() >= state.max_concurrent {
                    None
                } else {
                    state.pending_queue.pop_front()
                }
            };

            let Some(payload) = next_payload else {
                break;
            };

            let task_id = payload.id.clone();
            let sub_lang = payload.sub_lang.clone();
            let subtitle_requested = payload.embed_subtitles;
            if let Err(error) = self.spawn_download_process(app.clone(), payload) {
                emit_download_error(
                    app,
                    task_id,
                    format!("{error}"),
                    "queue_start_failed",
                    if subtitle_requested {
                        Some("failed".to_string())
                    } else {
                        None
                    },
                    sub_lang,
                );
                // A failed item no longer occupies a concurrency slot. Keep
                // draining the queue instead of waiting for an unrelated
                // completion event to wake the scheduler.
            }
        }
    }

    pub fn pause_download(&self, app: &AppHandle, task_id: &str) -> AppResult<()> {
        let task_payload = {
            let mut s = self.state.lock();
            if let Some(task) = s.active_tasks.remove(task_id) {
                s.remove_active_id(task_id);
                Some((task.child_id, task.payload, task.captured_paths, task.worker))
            } else {
                None
            }
        };

        if let Some((child_id, p, captured_path_slot, worker_slot)) = task_payload {
            // Terminate the complete process tree; yt-dlp leaves its partial
            // file in place so the task can be resumed later.
            kill_process(child_id);
            let worker = worker_slot.lock().take();
            if let Some(worker) = worker {
                let _ = worker.join();
            }
            let captured_paths = captured_path_slot.lock().clone();
            {
                let mut s = self.state.lock();
                s.insert_paused_task(PausedTask {
                    payload: p.clone(),
                    captured_paths,
                });
            }
            let _ = app.emit("download-progress", DownloadProgressPayload {
                id: p.id.clone(),
                percent: 0.0,
                speed_str: String::new(),
                eta_str: "".to_string(),
                downloaded_bytes: 0,
                total_bytes: 0,
                status: "paused".to_string(),
                status_code: Some("paused".to_string()),
                error_msg: None,
                error_code: None,
                final_path: None,
                sub_status: None,
                sub_lang: None,
            });
            self.process_queue(app);
            Ok(())
        } else {
            Err(crate::error::AppError::Downloader("المهمة غير نشطة".to_string()))
        }
    }

    pub fn resume_download(&self, app: &AppHandle, task_id: &str) -> AppResult<()> {
        let payload = {
            let mut s = self.state.lock();
            s.remove_paused_task(task_id).map(|task| task.payload)
        };

        if let Some(p) = payload {
            self.enqueue_download(app.clone(), p)
        } else {
            Err(crate::error::AppError::Downloader("المهمة غير موجودة في قائمة الإيقاف المؤقت".to_string()))
        }
    }

    pub fn retry_download(&self, app: &AppHandle, payload: StartDownloadPayload) -> AppResult<()> {
        self.cancel_download(&payload.id)?;
        self.enqueue_download(app.clone(), payload)
    }

    pub fn pause_all(&self, app: &AppHandle) {
        let (active_ids, queued_tasks) = {
            let mut s = self.state.lock();
            // Set the gate before removing active tasks. pause_download calls
            // process_queue, but the gate prevents it from starting a waiter.
            s.queue_paused = true;

            let active_ids: Vec<String> = s
                .active_order
                .iter()
                .filter(|task_id| s.active_tasks.contains_key(*task_id))
                .cloned()
                .collect();
            // Reserve active tasks first, then preserve the wait queue's FIFO
            // order. Resume All consumes this ordered list rather than HashMap
            // iteration order.
            for task_id in &active_ids {
                s.track_paused_id(task_id);
            }

            let queued: Vec<StartDownloadPayload> = s.pending_queue.drain(..).collect();
            let mut queued_ids = Vec::with_capacity(queued.len());
            for payload in queued {
                queued_ids.push(payload.id.clone());
                s.insert_paused_task(PausedTask {
                    payload,
                    captured_paths: Vec::new(),
                });
            }

            (active_ids, queued_ids)
        };

        // Waiting tasks are paused as well; notify the frontend so its state
        // matches the backend queue rather than merely changing the UI label.
        for id in queued_tasks {
            let _ = app.emit("download-progress", DownloadProgressPayload {
                id,
                percent: 0.0,
                speed_str: String::new(),
                eta_str: "".to_string(),
                downloaded_bytes: 0,
                total_bytes: 0,
                status: "paused".to_string(),
                status_code: Some("paused".to_string()),
                error_msg: None,
                error_code: None,
                final_path: None,
                sub_status: None,
                sub_lang: None,
            });
        }

        for id in active_ids {
            let _ = self.pause_download(app, &id);
        }
    }

    pub fn resume_all(&self, app: &AppHandle) {
        let paused_ids: Vec<String> = {
            let mut s = self.state.lock();
            s.queue_paused = false;
            let mut ordered_ids = std::mem::take(&mut s.paused_order);
            // Defensive recovery for entries created before ordered tracking.
            for task_id in s.paused_tasks.keys() {
                if !ordered_ids.iter().any(|queued_id| queued_id == task_id) {
                    ordered_ids.push_back(task_id.clone());
                }
            }
            ordered_ids.into_iter().collect()
        };
        for id in paused_ids {
            let _ = self.resume_download(app, &id);
        }
        self.process_queue(app);
    }

    pub fn cancel_all(&self, app: &AppHandle) {
        let (active_ids, paused_paths) = {
            let mut s = self.state.lock();
            s.queue_paused = false;
            s.pending_queue.clear();
            s.paused_order.clear();
            let paused_paths = s
                .paused_tasks
                .drain()
                .flat_map(|(_, task)| task.captured_paths)
                .collect::<Vec<_>>();
            let active_ids = s
                .active_order
                .iter()
                .filter(|task_id| s.active_tasks.contains_key(*task_id))
                .cloned()
                .collect::<Vec<_>>();
            (active_ids, paused_paths)
        };
        cleanup_partial_files(&paused_paths);
        for id in active_ids {
            let _ = self.cancel_download(&id);
        }
        self.process_queue(app);
    }

    pub fn cancel_download(&self, task_id: &str) -> AppResult<()> {
        let (active_task, paused_task) = {
            let mut s = self.state.lock();
            s.pending_queue.retain(|p| p.id != task_id);
            let active_task = s.active_tasks.remove(task_id);
            if active_task.is_some() {
                s.remove_active_id(task_id);
            }
            let paused_task = s.remove_paused_task(task_id);
            (active_task, paused_task)
        };

        if let Some(task) = active_task {
            kill_process(task.child_id);
            let worker = task.worker.lock().take();
            if let Some(worker) = worker {
                let _ = worker.join();
            }
            let captured_paths = task.captured_paths.lock().clone();
            cleanup_partial_files(&captured_paths);
        } else if let Some(task) = paused_task {
            cleanup_partial_files(&task.captured_paths);
        }

        Ok(())
    }
}

fn kill_process(pid: u32) {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        let mut cmd = Command::new("taskkill");
        cmd.args(["/F", "/T", "/PID", &pid.to_string()]);
        cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
        let _ = cmd.output();
    }
    #[cfg(unix)]
    {
        let _ = Command::new("kill")
            .args(["-KILL", &format!("-{pid}")])
            .output();
    }
}

#[cfg(test)]
mod tests {
    use super::{
        cleanup_partial_files, download_error_payload, language_code_matches, parse_final_path_line,
        parse_subtitle_streams, resolve_subtitle_status, task_output_suffix, track_id_once,
        verified_final_file, FINAL_PATH_MARKER,
    };
    use std::collections::VecDeque;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn final_path_parser_accepts_only_the_yt_dlp_marker() {
        let path = parse_final_path_line(&format!("{FINAL_PATH_MARKER}/tmp/video.mkv"))
            .expect("marked path should be parsed");
        assert_eq!(path, std::path::PathBuf::from("/tmp/video.mkv"));
        assert!(parse_final_path_line("/tmp/video.mkv").is_none());
    }

    #[test]
    fn completion_accepts_only_an_existing_regular_file() {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("system clock should be after UNIX_EPOCH")
            .as_nanos();
        let directory = std::env::temp_dir().join(format!("ahs-mediadl-final-path-{nonce}"));
        fs::create_dir_all(&directory).expect("create test directory");
        let output_file = directory.join("video.mp4");
        fs::write(&output_file, b"video data").expect("create output file");

        assert_eq!(verified_final_file(Some(output_file.clone())), Some(output_file));
        assert!(verified_final_file(Some(directory.clone())).is_none());
        assert!(verified_final_file(None).is_none());

        fs::remove_dir_all(directory).expect("remove test directory");
    }

    #[test]
    fn subtitle_probe_matches_requested_language_aliases() {
        let output = br#"{"streams":[{"index":2,"tags":{"language":"ara"}}]}"#;
        assert_eq!(parse_subtitle_streams(output, "ar"), Some(true));
        assert_eq!(parse_subtitle_streams(output, "en"), Some(false));
        assert!(language_code_matches("en-US", "eng"));
    }

    #[test]
    fn subtitle_probe_accepts_any_track_for_best_and_rejects_empty_streams() {
        let output = br#"{"streams":[{"index":2,"tags":{"language":"eng"}}]}"#;
        assert_eq!(parse_subtitle_streams(output, "best"), Some(true));
        assert_eq!(parse_subtitle_streams(br#"{"streams":[]}"#, "best"), Some(false));
    }

    #[test]
    fn subtitle_status_requires_a_positive_probe_result() {
        let verified = resolve_subtitle_status(true, None, Some("ar".to_string()), Some(true));
        assert_eq!(verified, (Some("downloaded".to_string()), Some("ar".to_string())));

        let missing = resolve_subtitle_status(true, None, Some("ar".to_string()), Some(false));
        assert_eq!(missing, (Some("failed".to_string()), Some("ar".to_string())));

        let unavailable_probe =
            resolve_subtitle_status(true, None, Some("ar".to_string()), None);
        assert_eq!(
            unavailable_probe,
            (Some("failed".to_string()), Some("ar".to_string()))
        );

        let no_subtitle_request = resolve_subtitle_status(false, None, None, None);
        assert_eq!(no_subtitle_request, (None, None));
    }

    #[test]
    fn cleanup_does_not_touch_another_download_with_a_similar_title() {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("system clock should be after UNIX_EPOCH")
            .as_nanos();
        let directory = std::env::temp_dir().join(format!("ahs-mediadl-cleanup-{nonce}"));
        fs::create_dir_all(&directory).expect("test directory should be created");

        let owned_video = directory.join("A video title [ahs-task-001].f137.mp4");
        let owned_video_partial = directory.join("A video title [ahs-task-001].f137.mp4.part");
        let owned_video_ytdl = directory.join("A video title [ahs-task-001].f137.mp4.ytdl");
        let owned_audio = directory.join("A video title [ahs-task-001].f140.m4a");
        let owned_audio_partial = directory.join("A video title [ahs-task-001].f140.m4a.part");
        let other_partial = directory.join("A video title [ahs-task-002].f137.mp4.part");

        fs::write(&owned_video, b"owned video").expect("owned video should be created");
        fs::write(&owned_video_partial, b"owned partial")
            .expect("owned video partial should be created");
        fs::write(&owned_video_ytdl, b"owned fragment state")
            .expect("owned video ytdl file should be created");
        fs::write(&owned_audio, b"owned audio").expect("owned audio should be created");
        fs::write(&owned_audio_partial, b"owned partial")
            .expect("owned audio partial should be created");
        fs::write(&other_partial, b"another task").expect("other partial should be created");

        cleanup_partial_files(&[owned_video.clone(), owned_audio.clone()]);

        assert!(!owned_video.exists());
        assert!(!owned_video_partial.exists());
        assert!(!owned_video_ytdl.exists());
        assert!(!owned_audio.exists());
        assert!(!owned_audio_partial.exists());
        assert!(other_partial.exists());

        fs::remove_dir_all(&directory).expect("test directory should be removed");
    }

    #[test]
    fn task_output_suffix_is_safe_and_distinct_for_task_ids() {
        let first = task_output_suffix("task-001_uuid");
        let second = task_output_suffix("task/002 id");
        let sanitized_collision = task_output_suffix("task_002_id");

        assert!(first.starts_with("task-001_uuid-"));
        assert!(second.starts_with("task002id-"));
        assert_ne!(second, sanitized_collision);
        assert_ne!(task_output_suffix("task-001"), task_output_suffix("task-002"));
    }

    #[test]
    fn queued_spawn_failure_is_reported_as_an_error_payload() {
        let payload = download_error_payload(
            "task-001".to_string(),
            "binary not found".to_string(),
            "queue_start_failed",
            Some("failed".to_string()),
            Some("ar".to_string()),
        );

        assert_eq!(payload.id, "task-001");
        assert_eq!(payload.status, "error");
        assert_eq!(payload.status_code.as_deref(), Some("error"));
        assert_eq!(payload.error_code.as_deref(), Some("queue_start_failed"));
        assert_eq!(payload.sub_status.as_deref(), Some("failed"));
        assert_eq!(payload.sub_lang.as_deref(), Some("ar"));
        assert!(payload
            .error_msg
            .as_deref()
            .is_some_and(|message| message.contains("binary not found")));
    }

    #[test]
    fn paused_tasks_keep_fifo_order_without_duplicate_ids() {
        let mut order = VecDeque::new();
        track_id_once(&mut order, "active-first");
        track_id_once(&mut order, "active-second");
        track_id_once(&mut order, "waiting-third");
        track_id_once(&mut order, "active-first");

        assert_eq!(
            order.into_iter().collect::<Vec<_>>(),
            vec![
                "active-first".to_string(),
                "active-second".to_string(),
                "waiting-third".to_string()
            ]
        );
    }

}
