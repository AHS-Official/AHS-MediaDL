#![cfg(unix)]

use std::path::PathBuf;
use std::time::Duration;

use ahs_mediadl_lib::process::run_with_limits;
use serde_json::Value;
use tokio::process::Command;

fn fixture(name: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(name)
}

fn shell_fixture(name: &str) -> Command {
    let mut command = Command::new("sh");
    command.arg(fixture(name));
    command
}

#[tokio::test]
async fn fake_ytdlp_returns_parseable_media_metadata() {
    let mut command = shell_fixture("fake_ytdlp.sh");
    command.arg("--dump-single-json");

    let output = run_with_limits(
        command,
        "اختبار yt-dlp الوهمي",
        Duration::from_secs(2),
        16 * 1024,
        4 * 1024,
    )
    .await
    .expect("fake yt-dlp should finish successfully");

    assert!(output.status.success());
    let metadata: Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(metadata["id"], "fixture-video-001");
    assert_eq!(metadata["extractor"], "fixture");
}

#[tokio::test]
async fn fake_ffmpeg_version_output_is_captured() {
    let mut command = shell_fixture("fake_ffmpeg.sh");
    command.arg("-version");

    let output = run_with_limits(
        command,
        "اختبار FFmpeg الوهمي",
        Duration::from_secs(2),
        4 * 1024,
        4 * 1024,
    )
    .await
    .expect("fake FFmpeg should finish successfully");

    assert!(output.status.success());
    assert!(String::from_utf8_lossy(&output.stdout).contains("ffmpeg version fixture-1.0"));
}

#[tokio::test]
async fn nonzero_tool_exit_is_preserved_for_callers() {
    let output = run_with_limits(
        shell_fixture("fake_failure.sh"),
        "اختبار أداة فاشلة",
        Duration::from_secs(2),
        4 * 1024,
        4 * 1024,
    )
    .await
    .expect("the runner returns the process status even when it is nonzero");

    assert_eq!(output.status.code(), Some(7));
    assert!(String::from_utf8_lossy(&output.stderr).contains("failed as expected"));
}

#[tokio::test]
async fn excessive_mock_tool_output_is_rejected() {
    let result = run_with_limits(
        shell_fixture("fake_large_output.sh"),
        "اختبار حدود المخرجات",
        Duration::from_secs(2),
        8,
        1024,
    )
    .await;

    assert!(result.is_err());
    assert!(result.unwrap_err().to_string().contains("تجاوزت مخرجات"));
}

#[tokio::test]
async fn slow_mock_tool_is_terminated_at_the_timeout() {
    let result = run_with_limits(
        shell_fixture("fake_slow_tool.sh"),
        "اختبار مهلة الأداة",
        Duration::from_millis(100),
        1024,
        1024,
    )
    .await;

    assert!(result.is_err());
    assert!(result.unwrap_err().to_string().contains("انتهت المهلة"));
}
