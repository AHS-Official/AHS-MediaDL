import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from typing import IO, Any

from utils.locales import tr
from utils.logger import logger
from utils.settings_protocol import SettingsProvider
from utils.subtitles import convert_to_lrc

CREATE_NO_WINDOW = 0x08000000


def get_binary_path(binary_name: str) -> str | None:
    """
    يبحث عن مسار ملف التشغيل للأداة المحددة عبر BinaryManager:
    1. يبحث أولاً في مجلد bin المحلي بجانب التطبيق.
    2. يبحث في مجلد بيانات المستخدم (AppData/bin).
    3. إذا لم يجده، يبحث في متغيرات بيئة النظام (System PATH).
    """
    from services.binary_manager import BinaryManager

    return BinaryManager.get_binary_path(binary_name)


def get_ffmpeg_path() -> str | None:
    """يبحث عن مسار ملف التشغيل لـ ffmpeg."""
    return get_binary_path("ffmpeg")


def get_ffprobe_path() -> str | None:
    """يبحث عن مسار ملف التشغيل لـ ffprobe."""
    return get_binary_path("ffprobe")


def validate_media_output(file_path: str, expected_kind: str) -> None:
    """Validate the final file and, when available, inspect its container and streams."""
    if expected_kind not in {"audio", "video"}:
        raise ValueError(f"Unsupported media kind: {expected_kind!r}")
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(f"Final media output does not exist: {file_path!r}")
    if os.path.getsize(file_path) <= 0:
        raise RuntimeError(f"Final media output is empty: {file_path}")

    ffprobe_path = get_ffprobe_path()
    if not ffprobe_path:
        logger.debug("ffprobe is unavailable; final output validation used file checks only: %s", file_path)
        return

    command = [
        ffprobe_path,
        "-v", "error",
        "-show_entries", "format=format_name:stream=codec_type,codec_name",
        "-of", "json",
        file_path,
    ]
    run_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        run_kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
            **run_kwargs,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"Could not inspect final media output: {error}") from error

    if result.returncode != 0:
        detail = (result.stderr or "").strip()
        raise RuntimeError(
            "ffprobe rejected the final media output"
            + (f": {detail}" if detail else f" (exit code {result.returncode})")
        )

    try:
        metadata = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as error:
        raise RuntimeError("ffprobe returned invalid metadata for the final media output") from error

    streams = metadata.get("streams")
    usable_streams = [
        stream for stream in streams if isinstance(stream, dict)
    ] if isinstance(streams, list) else []
    stream_kinds = {stream.get("codec_type") for stream in usable_streams}
    if expected_kind not in stream_kinds:
        raise RuntimeError(
            f"Final media output does not contain the expected {expected_kind} stream"
        )

    extension = os.path.splitext(file_path)[1].lower()
    if expected_kind == "audio":
        expected_audio_codecs = {
            ".mp3": {"mp3"},
            ".m4a": {"aac", "alac"},
            ".opus": {"opus"},
        }.get(extension)
        actual_audio_codecs = {
            str(stream.get("codec_name", "")).lower()
            for stream in usable_streams
            if stream.get("codec_type") == "audio" and stream.get("codec_name")
        }
        if expected_audio_codecs and not (actual_audio_codecs & expected_audio_codecs):
            actual = ", ".join(sorted(actual_audio_codecs)) or "unknown"
            expected = ", ".join(sorted(expected_audio_codecs))
            raise RuntimeError(
                f"Final audio codec does not match {extension} "
                f"(expected: {expected}; detected: {actual})"
            )

    format_info = metadata.get("format")
    format_names = {
        name.strip().lower()
        for name in str(format_info.get("format_name", "")).split(",")
        if name.strip()
    } if isinstance(format_info, dict) else set()
    expected_formats = {
        ".mp4": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
        ".m4v": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
        ".mov": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
        ".m4a": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"},
        ".mkv": {"matroska", "webm"},
        ".mka": {"matroska", "webm"},
        ".webm": {"matroska", "webm"},
        ".mp3": {"mp3"},
        ".ogg": {"ogg"},
        ".opus": {"ogg"},
        ".wav": {"wav"},
        ".flac": {"flac"},
        ".aac": {"aac", "adts"},
        ".avi": {"avi"},
        ".flv": {"flv"},
    }.get(extension)
    if expected_formats and not (format_names & expected_formats):
        actual = ", ".join(sorted(format_names)) or "unknown"
        raise RuntimeError(
            f"Final media container does not match {extension or 'the requested format'} "
            f"(detected: {actual})"
        )


def _remove_incomplete_output(file_path: str) -> None:
    """Remove a partial output without masking the original processing error."""
    try:
        if os.path.isfile(file_path):
            os.remove(file_path)
    except OSError as error:
        logger.warning("Could not remove incomplete media output %s: %s", file_path, error)


def _replace_validated_output(
    temporary_path: str,
    final_path: str,
    expected_kind: str,
) -> None:
    """Validate a temporary media file before atomically replacing the destination."""
    validate_media_output(temporary_path, expected_kind)
    os.replace(temporary_path, final_path)


def get_media_duration_seconds(file_path: str) -> float:
    """استخراج مدة الملف بالثواني باستخدام ffprobe."""
    ffprobe = get_ffprobe_path()
    if not ffprobe or not file_path or not os.path.exists(file_path):
        return 0.0
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        file_path,
    ]
    try:
        run_kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            run_kwargs["creationflags"] = CREATE_NO_WINDOW
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, **run_kwargs)
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip())
    except Exception:
        pass
    return 0.0


def _cancellation_requested(cancel_check) -> bool:
    """Return whether an optional cancellation callback requests cancellation."""
    return bool(cancel_check is not None and cancel_check())


def _raise_if_cancelled(cancel_check) -> None:
    """Raise the shared worker cancellation marker when cancellation is requested."""
    if _cancellation_requested(cancel_check):
        raise RuntimeError("DOWNLOAD_CANCELLED")


def _is_cancellation_error(error: Exception, cancel_check=None) -> bool:
    """Identify cancellation errors even when a helper wrapped the original exception."""
    return (
        str(error).strip().upper() in {"CANCELLED", "DOWNLOAD_CANCELLED"}
        or _cancellation_requested(cancel_check)
    )


def _process_group_exists(pgid: int) -> bool:
    """Return whether a POSIX process group still has members."""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # The group exists, but the current process cannot signal it.
        return True


def _wait_for_process_group_exit(
    pgid: int,
    timeout: float,
    process: subprocess.Popen | None = None,
) -> bool:
    """Wait briefly for every member of a process group to exit."""
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if process is not None:
            process.poll()  # Reap the group leader when it exits.
        if not _process_group_exists(pgid):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.05, remaining))


def _wait_for_process(process: subprocess.Popen, timeout: float = 1.0) -> None:
    """Reap a process without allowing cleanup to block indefinitely."""
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except Exception as exc:
            logger.warning(f"Failed to force-stop FFmpeg process {process.pid}: {exc}")
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            logger.error(f"FFmpeg process {process.pid} did not exit after SIGKILL")


def _terminate_process_tree(process: subprocess.Popen, grace_period: float = 1.0) -> None:
    """Stop an FFmpeg process and any children it created."""
    if os.name == "nt":
        # taskkill /T includes descendants, unlike Popen.terminate()/kill().
        if process.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=2,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception as exc:
                logger.warning(f"Failed to stop FFmpeg process tree: {exc}")
        _wait_for_process(process)
        return

    import signal

    pgid = process.pid  # start_new_session=True makes the leader PID the PGID.
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except Exception as exc:
        logger.warning(f"Failed to send SIGTERM to FFmpeg process group {pgid}: {exc}")
        if process.poll() is None:
            try:
                process.terminate()
            except Exception:
                pass

    group_exited = _wait_for_process_group_exit(pgid, grace_period, process)
    if not group_exited:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception as exc:
            logger.warning(f"Failed to send SIGKILL to FFmpeg process group {pgid}: {exc}")
        if not _wait_for_process_group_exit(pgid, 1.0, process):
            logger.error(f"FFmpeg process group {pgid} remained after SIGKILL")

    _wait_for_process(process)


def run_with_cancellation(
    cmd: list[str],
    cancel_check=None,
    worker=None,
    status_prefix: str | None = None,
    total_duration: float = 0.0,
    **kwargs,
) -> subprocess.Popen:
    """
    Runs a subprocess command in a non-blocking way, checking for cancellation and tracking FFmpeg progress.
    """
    _raise_if_cancelled(cancel_check)

    if "stdout" not in kwargs:
        kwargs["stdout"] = subprocess.DEVNULL

    # Keep the FFmpeg stderr reader off the GUI/worker thread.
    if worker is not None and total_duration > 0:
        if "stderr" not in kwargs:
            kwargs["stderr"] = subprocess.PIPE
    else:
        kwargs["stderr"] = subprocess.DEVNULL

    if "text" not in kwargs and "universal_newlines" not in kwargs:
        kwargs["text"] = True
    if sys.platform == "win32" and "creationflags" not in kwargs:
        kwargs["creationflags"] = CREATE_NO_WINDOW
    elif os.name != "nt":
        # Isolate each invocation so cancellation can also stop child processes.
        kwargs["start_new_session"] = True

    if cmd and "ffmpeg" in os.path.basename(cmd[0]).lower() and "-stats_period" not in cmd:
        cmd = [cmd[0], "-stats_period", "0.5"] + cmd[1:]

    process = subprocess.Popen(cmd, **kwargs)
    time_pattern = re.compile(r"time=(\d+):(\d+):(\d+\.\d+|\d+)")
    last_pct = -1
    stderr_queue: queue.Queue[str] | None = (
        queue.Queue() if worker is not None and total_duration > 0 else None
    )
    stderr_thread: threading.Thread | None = None

    def _read_stderr(stream: IO[Any], output_queue: queue.Queue[str]) -> None:
        try:
            while True:
                line = stream.readline()
                if line in ("", b""):
                    break
                if isinstance(line, bytes):
                    line = line.decode("utf-8", errors="ignore")
                output_queue.put(line)
        except Exception:
            pass

    if stderr_queue is not None and process.stderr is not None:
        stderr_thread = threading.Thread(
            target=_read_stderr, args=(process.stderr, stderr_queue), daemon=True
        )
        stderr_thread.start()

    cancellation_requested = False
    try:
        while process.poll() is None:
            if cancel_check and cancel_check():
                cancellation_requested = True
                raise Exception("DOWNLOAD_CANCELLED")

            if stderr_queue is not None:
                try:
                    while True:
                        line = stderr_queue.get_nowait()
                        match = time_pattern.search(line)
                        if match:
                            h, m, s = (
                                float(match.group(1)),
                                float(match.group(2)),
                                float(match.group(3)),
                            )
                            curr_sec = h * 3600 + m * 60 + s
                            pct = min(99, int((curr_sec / total_duration) * 100))
                            if pct != last_pct and pct >= 0:
                                last_pct = pct
                                if status_prefix:
                                    worker.status_signal.emit(f"{status_prefix} ({pct}%)")
                except queue.Empty:
                    pass

            time.sleep(0.05)

        try:
            _raise_if_cancelled(cancel_check)
        except Exception:
            cancellation_requested = True
            raise
    finally:
        # Also clean up on unexpected exceptions (for example, a failing
        # cancellation callback or a deleted Qt signal receiver).
        try:
            if cancellation_requested or process.poll() is None:
                _terminate_process_tree(process)
        except Exception as exc:
            logger.error(f"FFmpeg process-tree cleanup failed: {exc}")
            try:
                if process.poll() is None:
                    process.kill()
            except Exception:
                pass
        finally:
            try:
                if process.stdout:
                    process.stdout.close()
            except Exception:
                pass
            try:
                if process.stderr:
                    process.stderr.close()
            except Exception:
                pass
            if stderr_thread is not None:
                stderr_thread.join(timeout=0.5)
            _wait_for_process(process)

    return process


def is_ffmpeg_available():
    """
    ترجع True إذا كان كل من ffmpeg و ffprobe متوفرين.
    """
    return get_ffmpeg_path() is not None and get_ffprobe_path() is not None


def _handle_subtitles_rename(base_path, target_sub_path, ffmpeg_path, cancel_check=None):
    _raise_if_cancelled(cancel_check)
    found_sub = None
    folder, base_name = os.path.split(base_path)
    target_prefix = base_name + "."
    if os.path.exists(folder):
        try:
            for entry in os.listdir(folder):
                full_path = os.path.join(folder, entry)
                if full_path == target_sub_path:
                    continue
                if entry.startswith(target_prefix):
                    ext = os.path.splitext(entry)[1].lower()
                    if ext in [".srt", ".vtt", ".ass"]:
                        found_sub = full_path
                        break
        except Exception as e:
            logger.error(f"Error listing directory for subtitles: {e}")

    if found_sub:
        _raise_if_cancelled(cancel_check)
        try:
            if found_sub != target_sub_path:
                if os.path.exists(target_sub_path):
                    os.remove(target_sub_path)
                if found_sub.endswith(".srt"):
                    os.rename(found_sub, target_sub_path)
                else:
                    cmd = [ffmpeg_path, "-y", "-i", found_sub, target_sub_path]
                    res = run_with_cancellation(cmd, cancel_check=cancel_check)
                    if res.returncode == 0 and os.path.exists(target_sub_path):
                        os.remove(found_sub)
        except Exception as e:
            if _is_cancellation_error(e, cancel_check):
                _remove_incomplete_output(target_sub_path)
                raise
            logger.error(f"Subtitle renaming/converting failed: {e}")


def _convert_and_extract_audio(
    worker, base_path, save_path, audio_container, ffmpeg_path, cancel_check=None
):
    _raise_if_cancelled(cancel_check)
    candidate_extensions = (".m4a", ".mp3", ".mka", ".aac", ".webm", ".ogg", ".wav", ".opus")
    actual_downloaded_file = next(
        (
            base_path + ext + ext
            for ext in candidate_extensions
            if os.path.isfile(base_path + ext + ext)
        ),
        None,
    )

    if actual_downloaded_file is None:
        if os.path.isfile(save_path):
            actual_downloaded_file = save_path
        else:
            actual_downloaded_file = next(
                (
                    base_path + ext
                    for ext in candidate_extensions
                    if os.path.isfile(base_path + ext)
                ),
                None,
            )

    if actual_downloaded_file is None:
        raise FileNotFoundError(f"No downloaded audio file was found for {save_path}")

    target_ext = f".{audio_container}"
    final_audio_path = base_path + target_ext
    actual_ext = os.path.splitext(actual_downloaded_file)[1].lower()
    is_same_format = actual_ext == target_ext or actual_downloaded_file.lower().endswith(
        target_ext.lower() + target_ext.lower()
    )

    if actual_downloaded_file == final_audio_path:
        validate_media_output(actual_downloaded_file, "audio")
        return final_audio_path

    if is_same_format:
        validate_media_output(actual_downloaded_file, "audio")
        _raise_if_cancelled(cancel_check)
        os.replace(actual_downloaded_file, final_audio_path)
        return final_audio_path

    temporary_audio_path = f"{base_path}.ahs-tmp{target_ext}"
    _remove_incomplete_output(temporary_audio_path)

    if worker:
        worker.status_signal.emit(tr("status_processing"))

    if audio_container == "mp3":
        primary_command = [
            ffmpeg_path, "-y", "-i", actual_downloaded_file,
            "-c:a", "libmp3lame", "-q:a", "2", temporary_audio_path,
        ]
    elif audio_container == "m4a":
        primary_command = [
            ffmpeg_path, "-y", "-i", actual_downloaded_file,
            "-c:a", "aac", temporary_audio_path,
        ]
    elif audio_container == "opus":
        primary_command = [
            ffmpeg_path, "-y", "-i", actual_downloaded_file,
            "-c:a", "libopus", "-b:a", "128k", temporary_audio_path,
        ]
    else:
        primary_command = [
            ffmpeg_path, "-y", "-i", actual_downloaded_file,
            "-c:a", "copy", temporary_audio_path,
        ]

    total_duration = get_media_duration_seconds(actual_downloaded_file)
    status_prefix = tr("status_processing")

    def run_conversion(command: list[str]) -> bool:
        _remove_incomplete_output(temporary_audio_path)
        result = run_with_cancellation(
            command,
            cancel_check=cancel_check,
            worker=worker,
            status_prefix=status_prefix,
            total_duration=total_duration,
        )
        if (
            result.returncode != 0
            or not os.path.isfile(temporary_audio_path)
            or os.path.getsize(temporary_audio_path) <= 0
        ):
            _remove_incomplete_output(temporary_audio_path)
            return False

        _raise_if_cancelled(cancel_check)
        try:
            _replace_validated_output(temporary_audio_path, final_audio_path, "audio")
        except Exception:
            _remove_incomplete_output(temporary_audio_path)
            raise

        try:
            if os.path.isfile(actual_downloaded_file):
                os.remove(actual_downloaded_file)
        except OSError as error:
            logger.warning(
                "Converted audio successfully, but could not remove its source %s: %s",
                actual_downloaded_file,
                error,
            )
        return True

    try:
        if run_conversion(primary_command):
            return final_audio_path

        fallback_command = [
            ffmpeg_path, "-y", "-i", actual_downloaded_file,
            "-c:a", "copy", temporary_audio_path,
        ]
        if run_conversion(fallback_command):
            return final_audio_path
    except Exception:
        _remove_incomplete_output(temporary_audio_path)
        raise

    raise RuntimeError(
        f"FFmpeg could not create a valid {audio_container} output; "
        f"the original audio was retained at {actual_downloaded_file}"
    )


def _process_audio_subtitles(
    worker, base_path, save_path, target_sub_path, audio_sub_format, ffmpeg_path, cancel_check=None
):
    _raise_if_cancelled(cancel_check)
    total_dur = get_media_duration_seconds(save_path)
    status_prefix = tr("status_processing")

    if os.path.exists(target_sub_path):
        if audio_sub_format == "lrc":
            if worker:
                worker.status_signal.emit(status_prefix)
            lrc_path = base_path + ".lrc"
            if convert_to_lrc(target_sub_path, lrc_path):
                _raise_if_cancelled(cancel_check)
                if os.path.exists(target_sub_path):
                    os.remove(target_sub_path)
        elif audio_sub_format in ["vtt", "ass"]:
            if worker:
                worker.status_signal.emit(status_prefix)
            preferred_sub_path = base_path + f".{audio_sub_format}"
            cmd = [ffmpeg_path, "-y", "-i", target_sub_path, preferred_sub_path]
            try:
                res = run_with_cancellation(
                    cmd,
                    cancel_check=cancel_check,
                    worker=worker,
                    status_prefix=status_prefix,
                    total_duration=total_dur,
                )
                if res.returncode == 0 and os.path.exists(preferred_sub_path):
                    _raise_if_cancelled(cancel_check)
                    if os.path.exists(target_sub_path):
                        os.remove(target_sub_path)
            except Exception as e:
                if _is_cancellation_error(e, cancel_check):
                    _remove_incomplete_output(preferred_sub_path)
                    raise
                logger.error(f"Audio subtitle conversion failed: {e}")
    return save_path


def _convert_video_container(worker, base_path, save_path, ffmpeg_path, cancel_check=None):
    _raise_if_cancelled(cancel_check)
    if os.path.isfile(save_path) and os.path.getsize(save_path) > 0:
        return save_path

    if os.path.exists(save_path) and os.path.isfile(save_path):
        os.remove(save_path)

    alt_path = next(
        (
            base_path + ext
            for ext in [".mp4", ".mkv", ".webm", ".flv"]
            if os.path.isfile(base_path + ext)
        ),
        None,
    )
    if alt_path is None:
        raise FileNotFoundError(f"No downloaded video file was found for {save_path}")

    total_dur = get_media_duration_seconds(alt_path)
    status_prefix = tr("status_processing")
    command = [ffmpeg_path, "-y", "-i", alt_path, "-c", "copy", save_path]
    try:
        result = run_with_cancellation(
            command,
            cancel_check=cancel_check,
            worker=worker,
            status_prefix=status_prefix,
            total_duration=total_dur,
        )
    except Exception as error:
        if os.path.isfile(save_path):
            try:
                os.remove(save_path)
            except OSError:
                logger.warning("Could not remove incomplete FFmpeg output: %s", save_path)
        if _is_cancellation_error(error, cancel_check):
            raise
        raise RuntimeError(f"Video container conversion failed: {error}") from error

    _raise_if_cancelled(cancel_check)
    if result.returncode != 0 or not os.path.isfile(save_path) or os.path.getsize(save_path) <= 0:
        _remove_incomplete_output(save_path)
        raise RuntimeError(
            f"FFmpeg did not produce a valid converted video (exit code {result.returncode}); "
            f"the original file was retained at {alt_path}"
        )

    try:
        validate_media_output(save_path, "video")
    except Exception as error:
        _remove_incomplete_output(save_path)
        raise RuntimeError(
            f"Converted video failed validation; the original file was retained at {alt_path}: {error}"
        ) from error

    try:
        os.remove(alt_path)
    except OSError as error:
        logger.warning("Converted video, but could not remove its source %s: %s", alt_path, error)
    return save_path


def _embed_subtitles_to_video(
    worker,
    base_path,
    save_path,
    target_sub_path,
    embed_subtitles,
    autoplay_subtitles,
    external_sub_format,
    ffmpeg_path,
    cancel_check=None,
):
    _raise_if_cancelled(cancel_check)
    total_dur = get_media_duration_seconds(save_path)
    status_prefix = tr("status_processing")
    if embed_subtitles:
        if worker:
            worker.status_signal.emit(status_prefix)
        ext = os.path.splitext(save_path)[1].lower().replace(".", "")
        temp_output = save_path + ".temp" + os.path.splitext(save_path)[1]
        cmd = [
            ffmpeg_path,
            "-y",
            "-i",
            save_path,
            "-i",
            target_sub_path,
            "-map",
            "0",
            "-map",
            "1:s?",
            "-c",
            "copy",
        ]
        if ext in ["mp4", "mov"]:
            cmd += ["-c:s", "mov_text"]
        elif ext == "webm":
            cmd += ["-c:s", "webvtt"]
        else:
            cmd += ["-c:s", "srt"]
        if autoplay_subtitles:
            cmd += ["-disposition:s:0", "default"]
        cmd.append(temp_output)
        try:
            res = run_with_cancellation(
                cmd,
                cancel_check=cancel_check,
                worker=worker,
                status_prefix=status_prefix,
                total_duration=total_dur,
            )
            if res.returncode == 0 and os.path.isfile(temp_output) and os.path.getsize(temp_output) > 0:
                _raise_if_cancelled(cancel_check)
                _replace_validated_output(temp_output, save_path, "video")
                if os.path.exists(target_sub_path):
                    os.remove(target_sub_path)
            else:
                if os.path.exists(temp_output):
                    os.remove(temp_output)
                logger.error(f"Video subtitle embedding failed with exit code {res.returncode}")
        except Exception as e:
            _remove_incomplete_output(temp_output)
            if _is_cancellation_error(e, cancel_check):
                raise
            logger.error(f"Video subtitle embedding exception: {e}")
    else:
        if external_sub_format in ["vtt", "ass"]:
            if worker:
                worker.status_signal.emit(status_prefix)
            preferred_sub_path = base_path + f".{external_sub_format}"
            cmd = [ffmpeg_path, "-y", "-i", target_sub_path, preferred_sub_path]
            try:
                res = run_with_cancellation(
                    cmd,
                    cancel_check=cancel_check,
                    worker=worker,
                    status_prefix=status_prefix,
                    total_duration=total_dur,
                )
                if res.returncode == 0 and os.path.exists(preferred_sub_path):
                    _raise_if_cancelled(cancel_check)
                    if os.path.exists(target_sub_path):
                        os.remove(target_sub_path)
            except Exception as e:
                if _is_cancellation_error(e, cancel_check):
                    _remove_incomplete_output(preferred_sub_path)
                    raise
                logger.error(f"Video subtitle conversion failed: {e}")
    return save_path


def _find_selected_subtitle_files(base_path, selected_tracks):
    """Find yt-dlp subtitle files that correspond to the selected language tracks."""
    folder, base_name = os.path.split(base_path)
    if not folder:
        folder = "."
    languages = [
        str(track.get("language", "")).lower()
        for track in selected_tracks
        if isinstance(track, dict) and track.get("language")
    ]
    candidates = []
    try:
        for entry in sorted(os.listdir(folder)):
            if not entry.startswith(base_name + "."):
                continue
            extension = os.path.splitext(entry)[1].lower()
            if extension not in {".srt", ".vtt", ".ass"}:
                continue
            lower_name = entry.lower()
            if not languages or any(f".{language}." in lower_name for language in languages):
                candidates.append(os.path.join(folder, entry))
    except OSError as error:
        logger.warning("Could not inspect downloaded subtitle files: %s", error)
    return candidates


def _convert_subtitle_files(paths, target_format, ffmpeg_path, worker=None, cancel_check=None):
    """Convert selected external subtitle files while preserving language suffixes."""
    target_format = str(target_format or "srt").lower()
    if target_format not in {"srt", "vtt", "ass"}:
        target_format = "srt"
    for source_path in paths:
        _raise_if_cancelled(cancel_check)
        source_ext = os.path.splitext(source_path)[1].lower().lstrip(".")
        if source_ext == target_format:
            continue
        target_path = os.path.splitext(source_path)[0] + f".{target_format}"
        if worker:
            worker.status_signal.emit(tr("status_processing"))
        try:
            result = run_with_cancellation(
                [ffmpeg_path, "-y", "-i", source_path, target_path],
                cancel_check=cancel_check,
            )
            if result.returncode == 0 and os.path.exists(target_path):
                _raise_if_cancelled(cancel_check)
                os.remove(source_path)
        except Exception as error:
            _remove_incomplete_output(target_path)
            if _is_cancellation_error(error, cancel_check):
                raise
            logger.warning("Subtitle conversion failed for %s: %s", source_path, error)


def _embed_selected_subtitles(
    worker, save_path, subtitle_paths, ffmpeg_path, autoplay_subtitles=False, cancel_check=None
):
    """Embed all selected subtitle files into one video container."""
    _raise_if_cancelled(cancel_check)
    if not subtitle_paths or not os.path.exists(save_path):
        return save_path

    extension = os.path.splitext(save_path)[1].lower().lstrip(".")
    subtitle_codec = "mov_text" if extension in {"mp4", "mov"} else (
        "webvtt" if extension == "webm" else "srt"
    )
    temporary_path = save_path + ".temp" + os.path.splitext(save_path)[1]
    command = [ffmpeg_path, "-y", "-i", save_path]
    for subtitle_path in subtitle_paths:
        command.extend(["-i", subtitle_path])
    command += ["-map", "0"]
    for stream_index in range(1, len(subtitle_paths) + 1):
        command += ["-map", f"{stream_index}:s:0"]
    command += ["-c", "copy", "-c:s", subtitle_codec]
    if autoplay_subtitles:
        command += ["-disposition:s:0", "default"]
    command.append(temporary_path)

    if worker:
        worker.status_signal.emit(tr("status_processing"))
    try:
        duration = get_media_duration_seconds(save_path)
        result = run_with_cancellation(
            command,
            cancel_check=cancel_check,
            worker=worker,
            status_prefix=tr("status_processing"),
            total_duration=duration,
        )
        if (
            result.returncode == 0
            and os.path.isfile(temporary_path)
            and os.path.getsize(temporary_path) > 0
        ):
            _raise_if_cancelled(cancel_check)
            _replace_validated_output(temporary_path, save_path, "video")
            _raise_if_cancelled(cancel_check)
            for subtitle_path in subtitle_paths:
                if os.path.exists(subtitle_path):
                    os.remove(subtitle_path)
        elif os.path.exists(temporary_path):
            os.remove(temporary_path)
    except Exception as error:
        _remove_incomplete_output(temporary_path)
        if _is_cancellation_error(error, cancel_check):
            raise
        logger.warning("Could not embed selected subtitles: %s", error)
    return save_path


def _process_selected_audio_subtitles(
    subtitle_paths, base_path, target_format, ffmpeg_path, worker=None, cancel_check=None
):
    """Export selected audio captions as LRC or as the chosen external text format."""
    target_format = str(target_format or "lrc").lower()
    if target_format == "lrc":
        for source_path in subtitle_paths:
            _raise_if_cancelled(cancel_check)
            language_suffix = os.path.basename(source_path)[len(os.path.basename(base_path)):]
            target_path = base_path + language_suffix.rsplit(".", 1)[0] + ".lrc"
            if convert_to_lrc(source_path, target_path) and os.path.exists(source_path):
                _raise_if_cancelled(cancel_check)
                os.remove(source_path)
        return
    _convert_subtitle_files(
        subtitle_paths, target_format, ffmpeg_path, worker=worker, cancel_check=cancel_check
    )


def process_download_post_processing(
    worker,
    save_path,
    sub_lang,
    format_code,
    *,
    settings: SettingsProvider,
    cancel_check=None,
    options: dict | None = None,
):
    """
    يقوم بمعالجة ودمج ملفات الترجمة وتحويل الصيغ للصوت والفيديو باستخدام FFmpeg بعد اكتمال التنزيل.
    يقوم بتحديث واجهة المستخدم عبر إرسال إشارات الحالة من خلال الـ worker الممرر.
    """
    _raise_if_cancelled(cancel_check)
    if worker:
        if hasattr(worker, "set_download_state"):
            worker.set_download_state("processing")
        worker.status_signal.emit(tr("status_processing"))

    base_path, original_ext = os.path.splitext(save_path)
    target_sub_path = f"{base_path}.srt"
    ffmpeg_path = get_ffmpeg_path() or "ffmpeg"

    if sub_lang:
        _handle_subtitles_rename(base_path, target_sub_path, ffmpeg_path, cancel_check)
        _raise_if_cancelled(cancel_check)
        if worker:
            if os.path.exists(target_sub_path):
                worker.subtitle_status = "downloaded"
                if not hasattr(worker, "downloaded_sub_lang"):
                    from utils.subtitles import get_full_language_name

                    worker.downloaded_sub_lang = get_full_language_name(sub_lang)
            else:
                worker.subtitle_status = "failed"

    options = options or {}
    embed_subtitles = options.get("embed_subtitles", settings.get("embed_subtitles", False))
    autoplay_subtitles = options.get("autoplay_subtitles", settings.get("autoplay_subtitles", False))
    external_sub_format = options.get(
        "external_subtitle_format", settings.get("external_sub_format", "srt")
    )
    audio_sub_format = options.get(
        "audio_subtitle_format", settings.get("audio_sub_format", "lrc")
    )
    audio_container = options.get("audio_format", settings.get("audio_container", "mp3"))
    embed_audio_lyrics = bool(
        options.get("embed_audio_lyrics", settings.get("embed_audio_sub", True))
    )
    selected_tracks = options.get("subtitle_tracks")
    has_explicit_track_selection = selected_tracks is not None

    if has_explicit_track_selection:
        selected_subtitle_paths = (
            _find_selected_subtitle_files(base_path, selected_tracks) if selected_tracks else []
        )
        if worker and selected_tracks:
            worker.subtitle_status = "downloaded" if selected_subtitle_paths else "failed"
        if format_code.startswith("audio:"):
            save_path = _convert_and_extract_audio(
                worker, base_path, save_path, audio_container, ffmpeg_path, cancel_check
            )
            if selected_subtitle_paths:
                _process_selected_audio_subtitles(
                    selected_subtitle_paths,
                    base_path,
                    audio_sub_format,
                    ffmpeg_path,
                    worker=worker,
                    cancel_check=cancel_check,
                )
        else:
            save_path = _convert_video_container(
                worker, base_path, save_path, ffmpeg_path, cancel_check
            )
            if selected_subtitle_paths:
                if embed_subtitles:
                    save_path = _embed_selected_subtitles(
                        worker,
                        save_path,
                        selected_subtitle_paths,
                        ffmpeg_path,
                        autoplay_subtitles,
                        cancel_check,
                    )
                else:
                    _convert_subtitle_files(
                        selected_subtitle_paths,
                        external_sub_format,
                        ffmpeg_path,
                        worker=worker,
                        cancel_check=cancel_check,
                    )
    elif format_code.startswith("audio:"):
        save_path = _convert_and_extract_audio(
            worker, base_path, save_path, audio_container, ffmpeg_path, cancel_check
        )
        if sub_lang and os.path.exists(target_sub_path):
            save_path = _process_audio_subtitles(
                worker,
                base_path,
                save_path,
                target_sub_path,
                audio_sub_format,
                ffmpeg_path,
                cancel_check,
            )
    else:
        save_path = _convert_video_container(
            worker, base_path, save_path, ffmpeg_path, cancel_check
        )
        if sub_lang and os.path.exists(target_sub_path):
            save_path = _embed_subtitles_to_video(
                worker,
                base_path,
                save_path,
                target_sub_path,
                embed_subtitles,
                autoplay_subtitles,
                external_sub_format,
                ffmpeg_path,
                cancel_check,
            )

    _raise_if_cancelled(cancel_check)
    if format_code.startswith("audio:") and embed_audio_lyrics:
        from pathlib import Path

        from core.audio_lyrics import find_companion_subtitles, process_audio_lyrics

        preferred_languages: list[str] = []
        if isinstance(selected_tracks, list):
            preferred_languages.extend(
                str(track.get("language") or "").strip()
                for track in selected_tracks
                if isinstance(track, dict) and track.get("language")
            )
        if sub_lang:
            preferred_languages.insert(0, str(sub_lang))
        preferred_languages.extend(
            str(settings.get(key, "") or "").strip()
            for key in ("primary_sub_lang", "secondary_sub_lang")
        )
        preferred_languages = list(dict.fromkeys(
            language for language in preferred_languages if language and language != "none"
        ))

        audio_path = Path(save_path)
        companion_subtitles = find_companion_subtitles(
            audio_path,
            preferred_langs=preferred_languages,
        )
        if companion_subtitles:
            if worker and hasattr(worker, "status_signal"):
                worker.status_signal.emit(tr("status_embed_audio_lyrics"))
            try:
                if process_audio_lyrics(
                    audio_path,
                    preferred_langs=preferred_languages,
                ):
                    logger.info("Embedded subtitle lyrics into audio file: %s", save_path)
            except Exception:
                logger.exception("Failed to embed subtitle lyrics into audio file: %s", save_path)

    _raise_if_cancelled(cancel_check)
    validate_media_output(
        save_path,
        "audio" if str(format_code).startswith("audio:") else "video",
    )
    return save_path
