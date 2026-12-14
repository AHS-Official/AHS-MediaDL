use std::io;
use std::process::{Output, Stdio};
use std::time::Duration;

use tokio::io::{AsyncRead, AsyncReadExt};
use tokio::process::Command;
use tokio::task::JoinHandle;

use crate::error::{AppError, AppResult};

const READ_BUFFER_SIZE: usize = 8 * 1024;

/// Removes Python runtime overrides injected by the generated AppImage AppRun.
/// AHS-MediaDL does not bundle Python, and these paths can break system
/// Python-based tools such as a distro-provided yt-dlp executable.
pub fn sanitize_tokio_command(_command: &mut Command) {
    #[cfg(target_os = "linux")]
    {
        _command.env_remove("PYTHONHOME");
        _command.env_remove("PYTHONPATH");
    }
}

/// std::process::Command counterpart of [`sanitize_tokio_command`].
pub fn sanitize_std_command(_command: &mut std::process::Command) {
    #[cfg(target_os = "linux")]
    {
        _command.env_remove("PYTHONHOME");
        _command.env_remove("PYTHONPATH");
    }
}

struct BoundedOutput {
    bytes: Vec<u8>,
    exceeded_limit: bool,
}

async fn read_bounded<R>(mut reader: R, limit: usize) -> io::Result<BoundedOutput>
where
    R: AsyncRead + Unpin,
{
    let mut bytes = Vec::with_capacity(limit.min(READ_BUFFER_SIZE));
    let mut buffer = [0_u8; READ_BUFFER_SIZE];

    loop {
        // Read at most one byte beyond the limit so the caller can distinguish
        // an exactly-full stream from a truncated one.
        let remaining = limit.saturating_add(1).saturating_sub(bytes.len());
        if remaining == 0 {
            return Ok(BoundedOutput {
                bytes,
                exceeded_limit: true,
            });
        }

        let read_len = remaining.min(buffer.len());
        let read = reader.read(&mut buffer[..read_len]).await?;
        if read == 0 {
            return Ok(BoundedOutput {
                bytes,
                exceeded_limit: false,
            });
        }

        bytes.extend_from_slice(&buffer[..read]);
        if bytes.len() > limit {
            bytes.truncate(limit);
            return Ok(BoundedOutput {
                bytes,
                exceeded_limit: true,
            });
        }
    }
}

fn join_error(error: tokio::task::JoinError) -> AppError {
    AppError::Custom(format!("تعذر قراءة مخرجات العملية: {error}"))
}

/// Runs an external command with a wall-clock timeout and bounded output pipes.
/// `kill_on_drop` ensures that dropping this future (for example, when the
/// invoking Tauri command is cancelled) also terminates the child process.
pub async fn run_with_limits(
    mut command: Command,
    operation: &str,
    timeout: Duration,
    stdout_limit: usize,
    stderr_limit: usize,
) -> AppResult<Output> {
    sanitize_tokio_command(&mut command);
    command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true);

    let mut child = command.spawn().map_err(|error| {
        AppError::Custom(format!("تعذر تشغيل {operation}: {error}"))
    })?;

    let stdout = child.stdout.take().ok_or_else(|| {
        AppError::Custom(format!("تعذر قراءة مخرجات {operation}"))
    })?;
    let stderr = child.stderr.take().ok_or_else(|| {
        AppError::Custom(format!("تعذر قراءة أخطاء {operation}"))
    })?;

    let mut stdout_task: JoinHandle<io::Result<BoundedOutput>> =
        tokio::spawn(read_bounded(stdout, stdout_limit));
    let mut stderr_task: JoinHandle<io::Result<BoundedOutput>> =
        tokio::spawn(read_bounded(stderr, stderr_limit));

    let execution = async {
        let status = child.wait().await.map_err(|error| {
            AppError::Custom(format!("تعذر انتظار {operation}: {error}"))
        })?;

        let stdout = (&mut stdout_task)
            .await
            .map_err(join_error)?
            .map_err(|error| AppError::Custom(format!("تعذرت قراءة مخرجات {operation}: {error}")))?;
        let stderr = (&mut stderr_task)
            .await
            .map_err(join_error)?
            .map_err(|error| AppError::Custom(format!("تعذرت قراءة أخطاء {operation}: {error}")))?;

        if stdout.exceeded_limit {
            return Err(AppError::Custom(format!(
                "تجاوزت مخرجات {operation} الحد المسموح به ({stdout_limit} بايت)"
            )));
        }
        if stderr.exceeded_limit {
            return Err(AppError::Custom(format!(
                "تجاوزت رسائل أخطاء {operation} الحد المسموح به ({stderr_limit} بايت)"
            )));
        }

        Ok(Output {
            status,
            stdout: stdout.bytes,
            stderr: stderr.bytes,
        })
    };

    match tokio::time::timeout(timeout, execution).await {
        Ok(result) => result,
        Err(_) => {
            // The timeout drops the wait/read future but leaves the Child
            // available here, allowing us to request termination and reap it.
            let _ = child.kill().await;
            let _ = child.wait().await;
            stdout_task.abort();
            stderr_task.abort();
            let timeout_description = if timeout.as_secs() == 0 {
                format!("{} مللي ثانية", timeout.as_millis())
            } else {
                format!("{} ثانية", timeout.as_secs())
            };
            Err(AppError::Custom(format!(
                "انتهت المهلة المسموح بها لتنفيذ {operation} بعد {timeout_description}"
            )))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn bounded_reader_reports_truncated_output() {
        let (mut writer, reader) = tokio::io::duplex(32);
        let writer_task = tokio::spawn(async move {
            use tokio::io::AsyncWriteExt;
            writer.write_all(b"0123456789abcdef").await.unwrap();
        });

        let output = read_bounded(reader, 8).await.unwrap();
        writer_task.await.unwrap();

        assert_eq!(output.bytes, b"01234567");
        assert!(output.exceeded_limit);
    }

    #[tokio::test]
    async fn command_output_is_captured() {
        #[cfg(unix)]
        let command = {
            let mut command = Command::new("sh");
            command.args(["-c", "printf 'ok'; printf 'warning' >&2"]);
            command
        };

        #[cfg(windows)]
        let command = {
            let mut command = Command::new("cmd");
            command.args(["/C", "echo ok"]);
            command
        };

        let output = run_with_limits(
            command,
            "اختبار العملية",
            Duration::from_secs(5),
            1024,
            1024,
        )
        .await
        .unwrap();

        assert!(output.status.success());
        assert!(String::from_utf8_lossy(&output.stdout).contains("ok"));
        #[cfg(unix)]
        assert!(String::from_utf8_lossy(&output.stderr).contains("warning"));
    }

    #[cfg(target_os = "linux")]
    #[tokio::test]
    async fn appimage_python_environment_is_not_inherited_by_child_commands() {
        let mut command = Command::new("sh");
        command.args([
            "-c",
            "printf '%s|%s' \"${PYTHONHOME-unset}\" \"${PYTHONPATH-unset}\"",
        ]);
        command.env("PYTHONHOME", "/tmp/.mount_AHS-test/usr/");
        command.env(
            "PYTHONPATH",
            "/tmp/.mount_AHS-test/usr/share/pyshared/",
        );

        let output = run_with_limits(
            command,
            "اختبار عزل بيئة AppImage",
            Duration::from_secs(5),
            1024,
            1024,
        )
        .await
        .unwrap();

        assert!(output.status.success());
        assert_eq!(String::from_utf8_lossy(&output.stdout), "unset|unset");
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn command_timeout_terminates_child() {
        let mut command = Command::new("sh");
        command.args(["-c", "exec sleep 5"]);

        let result = run_with_limits(
            command,
            "اختبار المهلة",
            Duration::from_millis(50),
            1024,
            1024,
        )
        .await;

        assert!(result.is_err());
        assert!(result.unwrap_err().to_string().contains("انتهت المهلة"));
    }
}
