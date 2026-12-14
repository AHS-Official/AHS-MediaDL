use std::fs::{self, OpenOptions};
use std::io::Write;
#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use reqwest::Client;
use sha2::{Digest, Sha256};

use crate::error::{AppError, AppResult};

#[cfg(target_os = "windows")]
const EXT: &str = ".exe";
#[cfg(not(target_os = "windows"))]
const EXT: &str = "";

const YTDLP_RELEASE_BASE: &str =
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download";
const FFMPEG_RELEASE_BASE: &str =
    "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest";
const MAX_CHECKSUM_MANIFEST_BYTES: usize = 512 * 1024;
const MAX_YTDLP_DOWNLOAD_BYTES: u64 = 100 * 1024 * 1024;
const MAX_FFMPEG_ARCHIVE_BYTES: u64 = 300 * 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct YtDlpAsset {
    file_name: &'static str,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct FfmpegAsset {
    file_name: &'static str,
    archive_extension: &'static str,
}

struct TemporaryPath {
    path: PathBuf,
    is_directory: bool,
    armed: bool,
}

impl TemporaryPath {
    fn file(path: PathBuf) -> Self {
        Self { path, is_directory: false, armed: true }
    }

    fn pending_file(path: PathBuf) -> Self {
        Self { path, is_directory: false, armed: false }
    }

    fn directory(path: PathBuf) -> Self {
        Self { path, is_directory: true, armed: true }
    }

    fn arm(&mut self) {
        self.armed = true;
    }

    fn disarm(&mut self) {
        self.armed = false;
    }
}

impl Drop for TemporaryPath {
    fn drop(&mut self) {
        if !self.armed {
            return;
        }
        if self.is_directory {
            let _ = fs::remove_dir_all(&self.path);
        } else {
            let _ = fs::remove_file(&self.path);
        }
    }
}

fn ensure_https_response(response: &reqwest::Response, description: &str) -> AppResult<()> {
    if response.url().scheme() != "https" {
        return Err(AppError::Custom(format!(
            "رفض اتصال غير مشفر أثناء تنزيل {description}"
        )));
    }
    Ok(())
}

/// Returns the app-managed binary directory without falling back to the working directory.
/// A missing per-user data directory is an explicit error, not a reason to trust `./bin`.
fn get_app_bin_dir() -> AppResult<PathBuf> {
    let base = dirs::data_local_dir().ok_or_else(|| {
        AppError::Custom("تعذر تحديد مجلد بيانات المستخدم لتثبيت الأدوات".to_string())
    })?.join("AHS-MediaDL").join("bin");
    fs::create_dir_all(&base)?;
    Ok(base)
}

fn app_bin_dir_if_available() -> Option<PathBuf> {
    dirs::data_local_dir().map(|base| base.join("AHS-MediaDL").join("bin"))
}

fn is_executable_file(path: &Path) -> bool {
    if !path.is_file() {
        return false;
    }

    #[cfg(unix)]
    {
        fs::metadata(path)
            .map(|metadata| metadata.permissions().mode() & 0o111 != 0)
            .unwrap_or(false)
    }

    #[cfg(not(unix))]
    {
        true
    }
}

fn trusted_path_directory(directory: &Path, current_dir: Option<&Path>) -> Option<PathBuf> {
    if !directory.is_absolute() {
        return None;
    }

    let canonical_directory = directory.canonicalize().ok()?;
    if current_dir.is_some_and(|current| canonical_directory.as_path() == current) {
        return None;
    }

    Some(canonical_directory)
}

fn find_binary_in_path(full_name: &str) -> Option<PathBuf> {
    let current_dir = std::env::current_dir().ok().and_then(|path| path.canonicalize().ok());
    let path_var = std::env::var_os("PATH")?;

    for directory in std::env::split_paths(&path_var) {
        // Ignore relative PATH entries and the working directory itself. This
        // prevents a project-local ./bin or a file in the launch directory from
        // being selected ahead of a trusted system installation.
        let Some(canonical_directory) =
            trusted_path_directory(&directory, current_dir.as_deref())
        else {
            continue;
        };

        let candidate = canonical_directory.join(full_name);
        if is_executable_file(&candidate) {
            return Some(candidate);
        }
    }

    None
}

/// Searches only app-managed, app-bundled, and absolute PATH locations.
/// The current working directory is deliberately not treated as trusted.
pub fn find_binary(binary_name: &str) -> Option<PathBuf> {
    let full_name = format!("{binary_name}{EXT}");

    // 1. App-managed binary directory.
    if let Some(app_bin_dir) = app_bin_dir_if_available() {
        let app_bin = app_bin_dir.join(&full_name);
        if is_executable_file(&app_bin) {
            return Some(app_bin);
        }
    }

    // 2. Bundled binaries beside the application executable.
    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(parent) = exe_path.parent() {
            let bundled_bin = parent.join("bin").join(&full_name);
            if is_executable_file(&bundled_bin) {
                return Some(bundled_bin);
            }

            let bundled_next_to_exe = parent.join(&full_name);
            if is_executable_file(&bundled_next_to_exe) {
                return Some(bundled_next_to_exe);
            }
        }
    }

    // 3. Explicit absolute PATH entries only.
    find_binary_in_path(&full_name)
}

fn ytdlp_asset_for_platform(os: &str, arch: &str) -> Option<YtDlpAsset> {
    let file_name = match (os, arch) {
        ("windows", "x86_64") => "yt-dlp.exe",
        ("windows", "aarch64") => "yt-dlp_arm64.exe",
        ("windows", "x86") => "yt-dlp_x86.exe",
        ("macos", "x86_64" | "aarch64") => "yt-dlp_macos",
        ("linux", "x86_64") => "yt-dlp_linux",
        ("linux", "aarch64") => "yt-dlp_linux_aarch64",
        _ => return None,
    };

    Some(YtDlpAsset { file_name })
}

fn ffmpeg_asset_for_platform(os: &str, arch: &str) -> Option<FfmpegAsset> {
    let (file_name, archive_extension) = match (os, arch) {
        ("windows", "x86_64") => ("ffmpeg-master-latest-win64-gpl.zip", ".zip"),
        ("windows", "aarch64") => ("ffmpeg-master-latest-winarm64-gpl.zip", ".zip"),
        ("linux", "x86_64") => ("ffmpeg-master-latest-linux64-gpl.tar.xz", ".tar.xz"),
        ("linux", "aarch64") => ("ffmpeg-master-latest-linuxarm64-gpl.tar.xz", ".tar.xz"),
        _ => return None,
    };

    Some(FfmpegAsset {
        file_name,
        archive_extension,
    })
}

fn unique_sibling_path(target: &Path, suffix: &str) -> PathBuf {
    let parent = target.parent().unwrap_or_else(|| Path::new("."));
    let file_name = target
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("ahs-media-tool");
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let extension = target
        .extension()
        .and_then(|extension| extension.to_str())
        .map(|extension| format!(".{extension}"))
        .unwrap_or_default();
    let stem = target
        .file_stem()
        .and_then(|stem| stem.to_str())
        .unwrap_or(file_name);

    parent.join(format!(
        "{stem}{suffix}-{}-{nonce}{extension}",
        std::process::id()
    ))
}

fn parse_sha256_manifest(manifest: &str, asset_name: &str) -> AppResult<String> {
    for line in manifest.lines() {
        let mut fields = line.split_whitespace();
        let Some(digest) = fields.next() else {
            continue;
        };
        let Some(file_field) = fields.last() else {
            continue;
        };
        let file_name = file_field
            .trim_start_matches('*')
            .rsplit('/')
            .next()
            .unwrap_or(file_field);

        if file_name == asset_name {
            let digest = digest.to_ascii_lowercase();
            if digest.len() == 64 && digest.bytes().all(|byte| byte.is_ascii_hexdigit()) {
                return Ok(digest);
            }
            return Err(AppError::Custom(format!(
                "قيمة SHA-256 غير صالحة للملف {asset_name}"
            )));
        }
    }

    Err(AppError::Custom(format!(
        "ملف التحقق لا يحتوي على بصمة موثوقة للملف {asset_name}"
    )))
}

fn sha256_hex(hasher: Sha256) -> String {
    let digest = hasher.finalize();
    let mut encoded = String::with_capacity(64);
    for byte in digest {
        use std::fmt::Write as _;
        let _ = write!(encoded, "{byte:02x}");
    }
    encoded
}

async fn fetch_checksum(
    client: &Client,
    checksum_url: &str,
    asset_name: &str,
) -> AppResult<String> {
    let mut response = client.get(checksum_url).send().await?;
    ensure_https_response(&response, "ملف التحقق")?;
    if !response.status().is_success() {
        return Err(AppError::Custom(format!(
            "فشل تنزيل ملف التحقق: رمز الحالة {}",
            response.status()
        )));
    }

    if response
        .content_length()
        .is_some_and(|length| length > MAX_CHECKSUM_MANIFEST_BYTES as u64)
    {
        return Err(AppError::Custom(
            "حجم ملف التحقق أكبر من الحد المسموح به".to_string(),
        ));
    }

    let mut manifest = Vec::new();
    while let Some(chunk) = response.chunk().await? {
        if manifest.len().saturating_add(chunk.len()) > MAX_CHECKSUM_MANIFEST_BYTES {
            return Err(AppError::Custom(
                "حجم ملف التحقق أكبر من الحد المسموح به".to_string(),
            ));
        }
        manifest.extend_from_slice(&chunk);
    }

    let manifest = std::str::from_utf8(&manifest)
        .map_err(|error| AppError::Custom(format!("ملف التحقق ليس UTF-8 صالحًا: {error}")))?;
    parse_sha256_manifest(manifest, asset_name)
}

/// Streams an official release asset to a new temporary file and verifies the
/// downloaded bytes against that release's published SHA-256 manifest.
async fn download_verified_asset(
    client: &Client,
    download_url: &str,
    checksum_url: &str,
    asset_name: &str,
    temporary_file: &Path,
    maximum_bytes: u64,
) -> AppResult<()> {
    let expected_digest = fetch_checksum(client, checksum_url, asset_name).await?;
    let mut response = client.get(download_url).send().await?;
    ensure_https_response(&response, asset_name)?;
    if !response.status().is_success() {
        return Err(AppError::Custom(format!(
            "فشل تنزيل {asset_name}: رمز الحالة {}",
            response.status()
        )));
    }

    if response
        .content_length()
        .is_some_and(|length| length > maximum_bytes)
    {
        return Err(AppError::Custom(format!(
            "حجم {asset_name} يتجاوز الحد المسموح به"
        )));
    }

    // Declare the guard before the file so Rust drops/closes the file first,
    // then removes it. This also works on Windows where open files cannot be
    // deleted until their handles are closed.
    let mut temporary_guard = TemporaryPath::pending_file(temporary_file.to_path_buf());
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(temporary_file)?;
    temporary_guard.arm();
    let mut hasher = Sha256::new();
    let mut downloaded_bytes = 0_u64;

    while let Some(chunk) = response.chunk().await? {
        downloaded_bytes = downloaded_bytes.saturating_add(chunk.len() as u64);
        if downloaded_bytes > maximum_bytes {
            return Err(AppError::Custom(format!(
                "تجاوز حجم {asset_name} الحد المسموح به"
            )));
        }

        hasher.update(&chunk);
        file.write_all(&chunk)?;
    }

    file.sync_all()?;
    drop(file);

    let actual_digest = sha256_hex(hasher);
    if actual_digest != expected_digest {
        return Err(AppError::Custom(format!(
            "فشل التحقق من SHA-256 للملف {asset_name}؛ لم يتم استبدال النسخة الحالية"
        )));
    }

    temporary_guard.disarm();
    Ok(())
}

fn set_executable_permissions(path: &Path) -> AppResult<()> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mut permissions = fs::metadata(path)?.permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(path, permissions)?;
    }

    Ok(())
}

async fn validate_executable(path: &Path, argument: &str, label: &str) -> AppResult<String> {
    let mut command = tokio::process::Command::new(path);
    command.arg(argument);

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        command.as_std_mut().creation_flags(0x08000000);
    }

    let operation = format!("اختبار تشغيل {label}");
    let output = crate::process::run_with_limits(
        command,
        &operation,
        Duration::from_secs(20),
        64 * 1024,
        256 * 1024,
    )
    .await?;

    if !output.status.success() {
        let details = String::from_utf8_lossy(&output.stderr).trim().to_string();
        return Err(AppError::Custom(if details.is_empty() {
            format!("فشل اختبار تشغيل نسخة {label} التي تم تنزيلها")
        } else {
            format!("فشل اختبار تشغيل نسخة {label}: {details}")
        }));
    }

    let stdout = String::from_utf8_lossy(&output.stdout);
    let first_line = stdout.lines().next().unwrap_or_default().trim();
    if first_line.is_empty() {
        return Err(AppError::Custom(format!(
            "لم تُرجع نسخة {label} رقم إصدار صالحًا"
        )));
    }

    Ok(first_line.to_string())
}

/// Replaces one file while retaining the old file until the new file has been
/// fully downloaded, verified, and validated.
fn replace_file_with_backup(staged_file: &Path, target_file: &Path) -> AppResult<()> {
    let backup_file = unique_sibling_path(target_file, ".backup");
    let had_previous = target_file.exists();

    if had_previous {
        fs::rename(target_file, &backup_file)?;
    }

    if let Err(error) = fs::rename(staged_file, target_file) {
        if had_previous {
            let _ = fs::rename(&backup_file, target_file);
        }
        return Err(AppError::Custom(format!(
            "تعذر تثبيت الملف الجديد؛ تم الاحتفاظ بالنسخة السابقة: {error}"
        )));
    }

    if had_previous {
        let _ = fs::remove_file(backup_file);
    }
    Ok(())
}

fn replace_ffmpeg_pair(
    staged_ffmpeg: &Path,
    staged_ffprobe: &Path,
    target_ffmpeg: &Path,
    target_ffprobe: &Path,
) -> AppResult<()> {
    let backup_ffmpeg = unique_sibling_path(target_ffmpeg, ".backup");
    let backup_ffprobe = unique_sibling_path(target_ffprobe, ".backup");
    let had_ffmpeg = target_ffmpeg.exists();
    let had_ffprobe = target_ffprobe.exists();

    if had_ffmpeg {
        fs::rename(target_ffmpeg, &backup_ffmpeg)?;
    }
    if had_ffprobe {
        if let Err(error) = fs::rename(target_ffprobe, &backup_ffprobe) {
            if had_ffmpeg {
                let _ = fs::rename(&backup_ffmpeg, target_ffmpeg);
            }
            return Err(AppError::Custom(format!(
                "تعذر تجهيز النسخة السابقة من FFprobe: {error}"
            )));
        }
    }

    if let Err(error) = fs::rename(staged_ffmpeg, target_ffmpeg) {
        restore_previous_pair(
            target_ffmpeg,
            target_ffprobe,
            &backup_ffmpeg,
            &backup_ffprobe,
            had_ffmpeg,
            had_ffprobe,
        );
        return Err(AppError::Custom(format!(
            "تعذر تثبيت FFmpeg؛ تم استرجاع النسخة السابقة: {error}"
        )));
    }

    if let Err(error) = fs::rename(staged_ffprobe, target_ffprobe) {
        let _ = fs::remove_file(target_ffmpeg);
        restore_previous_pair(
            target_ffmpeg,
            target_ffprobe,
            &backup_ffmpeg,
            &backup_ffprobe,
            had_ffmpeg,
            had_ffprobe,
        );
        return Err(AppError::Custom(format!(
            "تعذر تثبيت FFprobe؛ تم استرجاع النسخة السابقة: {error}"
        )));
    }

    if had_ffmpeg {
        let _ = fs::remove_file(backup_ffmpeg);
    }
    if had_ffprobe {
        let _ = fs::remove_file(backup_ffprobe);
    }
    Ok(())
}

fn restore_previous_pair(
    target_ffmpeg: &Path,
    target_ffprobe: &Path,
    backup_ffmpeg: &Path,
    backup_ffprobe: &Path,
    had_ffmpeg: bool,
    had_ffprobe: bool,
) {
    let _ = fs::remove_file(target_ffmpeg);
    let _ = fs::remove_file(target_ffprobe);
    if had_ffmpeg {
        let _ = fs::rename(backup_ffmpeg, target_ffmpeg);
    }
    if had_ffprobe {
        let _ = fs::rename(backup_ffprobe, target_ffprobe);
    }
}

fn make_updater_client(timeout: Duration) -> AppResult<Client> {
    Ok(Client::builder()
        .user_agent("AHS-MediaDL-Updater")
        .connect_timeout(Duration::from_secs(20))
        .timeout(timeout)
        .build()?)
}

pub fn get_ytdlp_path() -> AppResult<PathBuf> {
    find_binary("yt-dlp").ok_or_else(|| {
        AppError::ToolMissing(
            "لم يتم العثور على أداة yt-dlp. يرجى تثبيتها أو تحميلها من الإعدادات.".to_string(),
        )
    })
}

pub fn get_ffmpeg_path() -> Option<PathBuf> {
    find_binary("ffmpeg")
}

#[allow(dead_code)]
pub fn get_ffprobe_path() -> Option<PathBuf> {
    find_binary("ffprobe")
}

pub fn get_ytdlp_version() -> AppResult<String> {
    let path = get_ytdlp_path()?;
    let mut command = Command::new(&path);
    crate::process::sanitize_std_command(&mut command);
    command.arg("--version");

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }

    let output = command.output()?;
    if output.status.success() {
        let version = String::from_utf8_lossy(&output.stdout).trim().to_string();
        if !version.is_empty() {
            return Ok(version);
        }
    }

    let details = String::from_utf8_lossy(&output.stderr).trim().to_string();
    Err(AppError::Custom(if details.is_empty() {
        "تعذر قراءة إصدار yt-dlp".to_string()
    } else {
        details
    }))
}

pub async fn update_or_download_ytdlp() -> AppResult<String> {
    let asset = ytdlp_asset_for_platform(std::env::consts::OS, std::env::consts::ARCH)
        .ok_or_else(|| {
            AppError::Custom(format!(
                "التنزيل التلقائي لـ yt-dlp غير مدعوم على {} / {}؛ ثبّت نسخة متوافقة وأضفها إلى PATH",
                std::env::consts::OS,
                std::env::consts::ARCH
            ))
        })?;

    let client = make_updater_client(Duration::from_secs(180))?;
    let target_dir = get_app_bin_dir()?;
    let target_file = target_dir.join(format!("yt-dlp{EXT}"));
    let staged_file = unique_sibling_path(&target_file, ".download");
    let download_url = format!("{YTDLP_RELEASE_BASE}/{}", asset.file_name);
    let checksum_url = format!("{YTDLP_RELEASE_BASE}/SHA2-256SUMS");

    let result = async {
        download_verified_asset(
            &client,
            &download_url,
            &checksum_url,
            asset.file_name,
            &staged_file,
            MAX_YTDLP_DOWNLOAD_BYTES,
        )
        .await?;
        let _staged_file_guard = TemporaryPath::file(staged_file.clone());

        set_executable_permissions(&staged_file)?;
        let version = validate_executable(&staged_file, "--version", "yt-dlp").await?;
        replace_file_with_backup(&staged_file, &target_file)?;
        Ok::<String, AppError>(format!(
            "تم تنزيل وتثبيت yt-dlp والتحقق منه بنجاح ({version})"
        ))
    }
    .await;

    result
}

pub fn get_ffmpeg_version() -> Option<String> {
    let path = get_ffmpeg_path()?;
    let mut command = Command::new(path);
    crate::process::sanitize_std_command(&mut command);
    command.arg("-version");

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }

    let output = command.output().ok()?;
    if !output.status.success() {
        return None;
    }

    output
        .stdout
        .split(|byte| *byte == b'\n')
        .next()
        .map(|line| String::from_utf8_lossy(line).trim().to_string())
        .filter(|line| !line.is_empty())
}

fn find_extracted_binary(directory: &Path, expected_name: &str) -> Option<PathBuf> {
    let entries = fs::read_dir(directory).ok()?;
    for entry in entries.flatten() {
        let path = entry.path();
        let Ok(file_type) = entry.file_type() else {
            continue;
        };
        if file_type.is_dir() {
            if let Some(found) = find_extracted_binary(&path, expected_name) {
                return Some(found);
            }
        } else if file_type.is_file()
            && path
                .file_name()
                .and_then(|name| name.to_str())
                .is_some_and(|name| name.eq_ignore_ascii_case(expected_name))
        {
            return Some(path);
        }
    }
    None
}

async fn extract_ffmpeg_archive(archive: &Path, destination: &Path) -> AppResult<()> {
    let tar_path = find_binary_in_path(&format!("tar{EXT}")).ok_or_else(|| {
        AppError::ToolMissing("تعذر العثور على أداة tar لفك أرشيف FFmpeg".to_string())
    })?;
    let mut command = tokio::process::Command::new(tar_path);
    command.arg("-xf").arg(archive).arg("-C").arg(destination);

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        command.as_std_mut().creation_flags(0x08000000);
    }

    let output = crate::process::run_with_limits(
        command,
        "فك أرشيف FFmpeg",
        Duration::from_secs(10 * 60),
        64 * 1024,
        512 * 1024,
    )
    .await?;
    if !output.status.success() {
        let details = String::from_utf8_lossy(&output.stderr).trim().to_string();
        return Err(AppError::Custom(if details.is_empty() {
            "فشل فك أرشيف FFmpeg".to_string()
        } else {
            format!("فشل فك أرشيف FFmpeg: {details}")
        }));
    }
    Ok(())
}

async fn download_and_install_ffmpeg() -> AppResult<String> {
    let asset = ffmpeg_asset_for_platform(std::env::consts::OS, std::env::consts::ARCH)
        .ok_or_else(|| {
            AppError::Custom(format!(
                "التنزيل التلقائي لـ FFmpeg غير مدعوم على {} / {}؛ ثبّت ffmpeg وffprobe من مدير الحزم وأضفهما إلى PATH",
                std::env::consts::OS,
                std::env::consts::ARCH
            ))
        })?;

    let client = make_updater_client(Duration::from_secs(20 * 60))?;
    let app_bin_dir = get_app_bin_dir()?;

    let target_ffmpeg = app_bin_dir.join(format!("ffmpeg{EXT}"));
    let target_ffprobe = app_bin_dir.join(format!("ffprobe{EXT}"));
    let archive_file = unique_sibling_path(
        &app_bin_dir.join(format!("ffmpeg-archive{}", asset.archive_extension)),
        ".download",
    );
    let extract_dir = unique_sibling_path(&app_bin_dir.join("ffmpeg-extracted"), ".stage");
    fs::create_dir(&extract_dir)?;
    let _extract_dir_guard = TemporaryPath::directory(extract_dir.clone());

    let staged_ffmpeg = unique_sibling_path(&target_ffmpeg, ".stage");
    let staged_ffprobe = unique_sibling_path(&target_ffprobe, ".stage");
    let download_url = format!("{FFMPEG_RELEASE_BASE}/{}", asset.file_name);
    let checksum_url = format!("{FFMPEG_RELEASE_BASE}/checksums.sha256");

    let result = async {
        download_verified_asset(
            &client,
            &download_url,
            &checksum_url,
            asset.file_name,
            &archive_file,
            MAX_FFMPEG_ARCHIVE_BYTES,
        )
        .await?;
        let _archive_guard = TemporaryPath::file(archive_file.clone());

        extract_ffmpeg_archive(&archive_file, &extract_dir).await?;

        let extracted_ffmpeg = find_extracted_binary(&extract_dir, &format!("ffmpeg{EXT}"))
            .ok_or_else(|| AppError::Custom("لم يتم العثور على ملف FFmpeg داخل الأرشيف".to_string()))?;
        let extracted_ffprobe = find_extracted_binary(&extract_dir, &format!("ffprobe{EXT}"))
            .ok_or_else(|| AppError::Custom("لم يتم العثور على ملف FFprobe داخل الأرشيف".to_string()))?;

        if let Err(error) = fs::copy(&extracted_ffmpeg, &staged_ffmpeg) {
            let _ = fs::remove_file(&staged_ffmpeg);
            return Err(error.into());
        }
        let _staged_ffmpeg_guard = TemporaryPath::file(staged_ffmpeg.clone());
        if let Err(error) = fs::copy(&extracted_ffprobe, &staged_ffprobe) {
            let _ = fs::remove_file(&staged_ffprobe);
            return Err(error.into());
        }
        let _staged_ffprobe_guard = TemporaryPath::file(staged_ffprobe.clone());
        set_executable_permissions(&staged_ffmpeg)?;
        set_executable_permissions(&staged_ffprobe)?;

        let ffmpeg_version = validate_executable(&staged_ffmpeg, "-version", "FFmpeg").await?;
        let _ffprobe_version =
            validate_executable(&staged_ffprobe, "-version", "FFprobe").await?;

        replace_ffmpeg_pair(
            &staged_ffmpeg,
            &staged_ffprobe,
            &target_ffmpeg,
            &target_ffprobe,
        )?;

        Ok::<String, AppError>(format!(
            "تم تنزيل FFmpeg وFFprobe والتحقق منهما بنجاح ({ffmpeg_version})"
        ))
    }
    .await;

    result
}

pub async fn download_or_update_ffmpeg() -> AppResult<String> {
    download_and_install_ffmpeg().await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn binary_search_rejects_relative_and_working_directory_path_entries() {
        let current_dir = std::env::current_dir().unwrap().canonicalize().unwrap();
        assert!(trusted_path_directory(Path::new("."), Some(current_dir.as_path())).is_none());
        assert!(trusted_path_directory(&current_dir, Some(current_dir.as_path())).is_none());

        let system_dir = std::env::temp_dir().canonicalize().unwrap();
        if system_dir != current_dir {
            assert!(trusted_path_directory(&system_dir, Some(&current_dir)).is_some());
        }
    }

    #[test]
    fn parses_gnu_sha256_manifest_for_exact_asset_name() {
        let manifest = format!("{}  yt-dlp\n{} *other-file", "a".repeat(64), "b".repeat(64));
        assert_eq!(parse_sha256_manifest(&manifest, "yt-dlp").unwrap(), "a".repeat(64));
    }

    #[test]
    fn rejects_missing_or_invalid_checksums() {
        let missing = format!("{}  different-file", "a".repeat(64));
        assert!(parse_sha256_manifest(&missing, "yt-dlp").is_err());
        assert!(parse_sha256_manifest("not-a-hash  yt-dlp", "yt-dlp").is_err());
    }

    #[test]
    fn yt_dlp_asset_selection_matches_supported_platform_architectures() {
        assert_eq!(
            ytdlp_asset_for_platform("linux", "x86_64").unwrap().file_name,
            "yt-dlp_linux"
        );
        assert_eq!(
            ytdlp_asset_for_platform("linux", "aarch64").unwrap().file_name,
            "yt-dlp_linux_aarch64"
        );
        assert_eq!(
            ytdlp_asset_for_platform("windows", "aarch64").unwrap().file_name,
            "yt-dlp_arm64.exe"
        );
        assert_eq!(
            ytdlp_asset_for_platform("macos", "aarch64").unwrap().file_name,
            "yt-dlp_macos"
        );
        assert!(ytdlp_asset_for_platform("freebsd", "x86_64").is_none());
    }

    #[test]
    fn ffmpeg_asset_selection_matches_supported_platform_architectures() {
        assert_eq!(
            ffmpeg_asset_for_platform("linux", "x86_64")
                .unwrap()
                .file_name,
            "ffmpeg-master-latest-linux64-gpl.tar.xz"
        );
        assert_eq!(
            ffmpeg_asset_for_platform("linux", "aarch64")
                .unwrap()
                .file_name,
            "ffmpeg-master-latest-linuxarm64-gpl.tar.xz"
        );
        assert_eq!(
            ffmpeg_asset_for_platform("windows", "x86_64")
                .unwrap()
                .file_name,
            "ffmpeg-master-latest-win64-gpl.zip"
        );
        assert_eq!(
            ffmpeg_asset_for_platform("windows", "aarch64")
                .unwrap()
                .file_name,
            "ffmpeg-master-latest-winarm64-gpl.zip"
        );
        assert!(ffmpeg_asset_for_platform("macos", "aarch64").is_none());
    }
}
