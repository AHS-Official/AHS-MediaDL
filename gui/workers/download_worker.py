import os
import queue
import re
import subprocess
import threading
import time
import urllib.request

from PySide6.QtCore import QThread, Signal

from core.downloads.state import DownloadState
from core.ffmpeg_handler import (
    get_ffmpeg_path,
    process_download_post_processing,
    validate_media_output,
)
from services.binary_manager import BinaryManager
from services.yt_dlp_service import (
    get_custom_ytdlp_args,
    get_ytdlp_cli_args,
    run_ytdlp_json,
)
from utils.formatting import clean_ansi, parse_eta_seconds, parse_speed_to_bps
from utils.locales import tr
from utils.logger import logger
from utils.settings_protocol import SettingsProvider
from utils.subtitles import get_full_language_name, resolve_best_subtitle


class DownloadWorker(QThread):
    status_signal = Signal(str)
    download_state_changed = Signal(str)
    progress_details_signal = Signal(str, str, str, int)
    progress_signal = Signal(int)
    finished_signal = Signal(str)
    thumb_loaded_signal = Signal(bytes)
    state_changed = Signal()

    NETWORK_ERRORS = [
        "connection broken",
        "connection aborted",
        "connection refused",
        "connection reset",
        "connreset",
        "timeout",
        "getaddrinfo",
        "unreachable",
        "temporary failure",
        "too many requests",
        "rate limit exceeded",
        "handshake",
        "remote end closed",
        "connectionpool",
        "connection pool",
        "max retries",
        "failed to establish",
        "urllib",
        "socket",
        "dns",
        "httpconnection",
        "httpsconnection",
        "ssl error",
        "sslerror",
    ]

    MAX_DOWNLOAD_ATTEMPTS = 3
    RETRY_WAIT_INTERVAL = 0.1
    DEFAULT_NETWORK_RETRY_DELAY = 3.0
    RATE_LIMIT_INITIAL_RETRY_DELAY = 5.0
    RATE_LIMIT_MAX_RETRY_DELAY = 10.0

    @staticmethod
    def _http_error_status(error):
        """Extract an HTTP status code from a yt-dlp error message."""
        match = re.search(
            r"\bhttp(?:\s+error)?\s+(\d{3})\b",
            str(error),
            flags=re.IGNORECASE,
        )
        return int(match.group(1)) if match else None

    @classmethod
    def _is_retryable_network_error(cls, error):
        """Classify transient transport and HTTP failures without retrying permanent errors."""
        message = cls.clean_ansi(str(error)).lower()
        if any(marker in message for marker in cls.NETWORK_ERRORS):
            return True

        status = cls._http_error_status(error)
        return status in {408, 425, 429} or (
            status is not None and 500 <= status <= 599
        )

    @classmethod
    def _retry_delay_seconds(cls, error, failed_attempt):
        """Use a longer bounded backoff for rate limits than for ordinary network errors."""
        status = cls._http_error_status(error)
        message = cls.clean_ansi(str(error)).lower()
        is_rate_limited = status == 429 or any(
            marker in message
            for marker in ("too many requests", "rate limit exceeded")
        )
        if is_rate_limited:
            return min(
                cls.RATE_LIMIT_MAX_RETRY_DELAY,
                cls.RATE_LIMIT_INITIAL_RETRY_DELAY * (2 ** (failed_attempt - 1)),
            )
        return cls.DEFAULT_NETWORK_RETRY_DELAY

    def __init__(
        self,
        url,
        format_code,
        save_path,
        sub_lang=None,
        is_playlist_sub=False,
        thumbnail_url=None,
        *,
        settings: SettingsProvider,
        download_options: dict | None = None,
    ):
        super().__init__()
        self.settings = settings
        self.download_options = (
            dict(download_options) if download_options is not None else None
        )
        self.url = url
        self.format_code = format_code
        self.save_path = save_path
        self.sub_lang = sub_lang
        self.subtitle_kind = "manual" if sub_lang else None
        self.is_playlist_sub = is_playlist_sub
        self.is_paused = False
        self.pause_reason = None
        self.is_cancelled = False
        self.download_state = DownloadState.QUEUED
        self._state_before_pause = None
        self._preserve_partial_files_on_cancel = False
        self.is_connection_error = False
        self.error_message = ""
        self.last_update_time = 0
        self.last_percent = -1
        self.download_phase = 1
        self.last_raw_percent = -1
        self.video_size = 0
        self.audio_size = 0
        self.total_combined_size = 0
        self.finished_files_count = 0
        is_two_parts_init = not str(format_code).startswith("audio:") and (
            "+" in str(format_code)
        )
        self.expected_files_count = 2 if is_two_parts_init else 1
        self.needs_thumbnail = False
        self.thumbnail_url = thumbnail_url
        self.subtitle_status = None
        self.downloaded_sub_lang = ""
        self.proc = None
        self.current_speed_bps = 0.0
        self.current_speed_str = "N/A"

    def pause(self, reason="manual"):
        """Pause the worker and record whether the user or network requested it."""
        if self.is_cancelled:
            return

        if not self.is_paused:
            self._state_before_pause = self.download_state
        self.is_paused = True
        self.pause_reason = reason if reason in {"manual", "network"} else "manual"
        self.set_download_state(DownloadState.PAUSED)
        self.state_changed.emit()

    def resume(self, expected_reason=None):
        """Resume the worker, optionally only for the expected pause owner."""
        if self.is_cancelled:
            return False
        if expected_reason is not None and self.pause_reason != expected_reason:
            return False

        self.is_paused = False
        self.pause_reason = None
        previous_state = self._state_before_pause or DownloadState.DOWNLOADING
        self._state_before_pause = None
        self.set_download_state(previous_state)
        self.state_changed.emit()
        return True

    def cancel(self, preserve_partial_files=False):
        """Cancel the worker, optionally retaining yt-dlp fragments for restart.

        User-initiated cancellation keeps the historical cleanup behavior.
        Graceful application shutdown opts in to preserving .part/.ytdl files.
        """
        self._preserve_partial_files_on_cancel = self._preserve_partial_files_on_cancel or bool(
            preserve_partial_files
        )
        self.is_cancelled = True
        self.is_paused = False
        self.pause_reason = None
        self._state_before_pause = None
        self.set_download_state(DownloadState.CANCELLED)
        self._kill_proc()
        self.state_changed.emit()

    def set_download_state(self, state):
        """Publish a lifecycle change without coupling it to display text."""
        try:
            state = DownloadState(state)
        except (TypeError, ValueError):
            raise ValueError(f"Unsupported download state: {state!r}") from None

        if state == self.download_state:
            return

        self.download_state = state
        self.download_state_changed.emit(state.value)

    def update_rate_limit(self, new_limit):
        self.current_limit = new_limit

    @staticmethod
    def clean_ansi(text):
        return clean_ansi(text)

    @staticmethod
    def _parse_speed_to_bps(speed_str):
        return parse_speed_to_bps(speed_str)

    def cleanup_files(self) -> None:
        """Cleans up incomplete .part and .ytdl download fragments."""
        time.sleep(0.3)
        base_path = os.path.splitext(self.save_path)[0]
        folder, base_name = os.path.split(base_path)
        target_prefix = base_name + "."
        if not os.path.exists(folder):
            return

        try:
            for entry in os.listdir(folder):
                if entry == os.path.basename(self.save_path) or entry.startswith(target_prefix):
                    f = os.path.join(folder, entry)
                    if f.endswith((".part", ".ytdl")) or f == self.save_path:
                        # Retry removal up to 3 times to allow Windows locks to release
                        for _ in range(3):
                            try:
                                if os.path.exists(f):
                                    os.remove(f)
                                break
                            except OSError:
                                time.sleep(0.1)
        except Exception as e:
            logger.warning(f"Error during file cleanup for {self.save_path}: {e}")

    def _suspend_proc(self):
        if not self.proc:
            return

        if os.name == "nt":
            if self.proc.poll() is not None:
                return
            try:
                import ctypes
                from ctypes import wintypes

                kernel32 = ctypes.windll.kernel32
                ntdll = ctypes.windll.ntdll

                kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
                kernel32.OpenProcess.restype = wintypes.HANDLE
                ntdll.NtSuspendProcess.argtypes = [wintypes.HANDLE]
                ntdll.NtSuspendProcess.restype = ctypes.c_ulong
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL

                h = kernel32.OpenProcess(0x1F0FFF, False, self.proc.pid)
                if h:
                    ntdll.NtSuspendProcess(h)
                    kernel32.CloseHandle(h)
            except Exception as e:
                logger.warning(f"Failed to suspend process on Windows: {e}")
        else:
            try:
                import signal

                # The group can outlive yt-dlp if a child process remains.
                os.killpg(self.proc.pid, signal.SIGSTOP)
            except ProcessLookupError:
                return
            except Exception as e:
                logger.warning(f"Failed to suspend process group on POSIX: {e}")

    def _resume_proc(self):
        if not self.proc:
            return

        if os.name == "nt":
            if self.proc.poll() is not None:
                return
            try:
                import ctypes
                from ctypes import wintypes

                kernel32 = ctypes.windll.kernel32
                ntdll = ctypes.windll.ntdll

                kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
                kernel32.OpenProcess.restype = wintypes.HANDLE
                ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
                ntdll.NtResumeProcess.restype = ctypes.c_ulong
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL

                h = kernel32.OpenProcess(0x1F0FFF, False, self.proc.pid)
                if h:
                    ntdll.NtResumeProcess(h)
                    kernel32.CloseHandle(h)
            except Exception as e:
                logger.warning(f"Failed to resume process on Windows: {e}")
        else:
            try:
                import signal

                # Resume the process group even if its original leader exited.
                os.killpg(self.proc.pid, signal.SIGCONT)
            except ProcessLookupError:
                return
            except Exception as e:
                logger.warning(f"Failed to resume process group on POSIX: {e}")

    def _kill_proc(self):
        if not self.proc:
            return

        pid = self.proc.pid
        if os.name == "nt":
            try:
                # Try to stop descendants even when the original yt-dlp process exited.
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
                    check=False,
                    timeout=2,
                )
            except Exception as error:
                logger.warning(f"Failed to stop yt-dlp process tree: {error}")

            if self.proc.poll() is None:
                try:
                    self.proc.terminate()
                    self.proc.wait(timeout=1)
                except Exception:
                    try:
                        self.proc.kill()
                    except Exception:
                        pass
            return

        if os.name == "posix":
            import signal

            group_may_exist = True
            try:
                # The process is started in a new session, so its PID is also
                # the process-group ID. Signal the group even if yt-dlp (the
                # group leader) has exited but a child still holds resources.
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                group_may_exist = False
            except OSError as e:
                logger.warning(f"Failed to terminate yt-dlp process group: {e}")

            deadline = time.monotonic() + 1.0
            while group_may_exist and time.monotonic() < deadline:
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    group_may_exist = False
                    break
                except OSError as e:
                    logger.warning(f"Failed to inspect yt-dlp process group: {e}")
                    break

                remaining = deadline - time.monotonic()
                wait_slice = min(0.05, max(0.0, remaining))
                if self.proc.poll() is None:
                    try:
                        self.proc.wait(timeout=wait_slice)
                    except subprocess.TimeoutExpired:
                        pass
                    except Exception as e:
                        logger.warning(f"Failed while waiting for yt-dlp process: {e}")
                        break
                else:
                    time.sleep(wait_slice)

            # A child can ignore SIGTERM even after the group leader exits.
            # Escalate against the group, not just the original child process.
            if group_may_exist:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except OSError as e:
                    logger.warning(f"Failed to kill yt-dlp process group: {e}")

            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                try:
                    self.proc.kill()
                except Exception:
                    pass
                try:
                    self.proc.wait(timeout=1)
                except Exception as e:
                    logger.warning(f"Failed to reap yt-dlp process: {e}")
            except Exception as e:
                logger.warning(f"Failed to wait for yt-dlp process: {e}")
            return

        # Fallback for an unexpected non-Windows, non-POSIX platform.
        if self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                try:
                    self.proc.kill()
                    self.proc.wait(timeout=1)
                except Exception as e:
                    logger.warning(f"Failed to stop yt-dlp process: {e}")
            except Exception as e:
                logger.warning(f"Failed to stop yt-dlp process: {e}")

    def _resolve_subtitles(self, video_title):
        playlist_policy = (
            self.download_options.get("playlist_subtitle_policy")
            if self.download_options is not None
            else None
        )
        if getattr(self, "is_playlist_sub", False) and playlist_policy is not None:
            if not playlist_policy.get("enabled", True):
                self.download_options["subtitle_tracks"] = []
                self.sub_lang = None
                self.subtitle_kind = None
                self.subtitle_status = None
                return

            self.subtitle_status = "unavailable"
            self.set_download_state(DownloadState.INSPECTING)
            self.status_signal.emit(tr("status_inspecting_subs"))
            subtitles_dict = {}
            try:
                info = run_ytdlp_json(
                    ["--flat-playlist", self.url],
                    cancel_check=lambda: self.is_cancelled,
                    settings=self.settings,
                )
                if info.get("_type") == "playlist":
                    entries = info.get("entries")
                    if entries:
                        info = entries[0]
                for language in (info.get("subtitles") or {}):
                    if "live_chat" not in language.lower() and "chat" not in language.lower():
                        subtitles_dict[language] = {"type": "Manual", "code": language}
                for language in (info.get("automatic_captions") or {}):
                    if (
                        language not in subtitles_dict
                        and "live_chat" not in language.lower()
                        and "chat" not in language.lower()
                    ):
                        subtitles_dict[language] = {"type": "Auto", "code": language}
            except Exception as error:
                if self._is_cancellation_error(error):
                    raise Exception("DOWNLOAD_CANCELLED") from error
                logger.warning("Could not inspect playlist subtitles for %s: %s", self.url, error)

            from utils.subtitles import resolve_preferred_subtitle_tracks

            selected_tracks = resolve_preferred_subtitle_tracks(
                subtitles_dict,
                primary_lang=playlist_policy.get(
                    "primary_language", self.settings.get("primary_sub_lang", "ar")
                ),
                secondary_lang=playlist_policy.get(
                    "secondary_language", self.settings.get("secondary_sub_lang", "en")
                ),
                download_both=playlist_policy.get("download_both", False),
                fallback_enabled=playlist_policy.get(
                    "allow_any_language", self.settings.get("download_any_sub_fallback", False)
                ),
            )
            self.download_options["subtitle_tracks"] = selected_tracks
            selected_languages = [track["language"] for track in selected_tracks]
            self.sub_lang = selected_languages[0] if selected_languages else None
            if selected_languages:
                self.downloaded_sub_lang = ", ".join(
                    get_full_language_name(language) for language in selected_languages
                )
                self.subtitle_status = "pending"
            return

        if self.download_options is not None and "subtitle_tracks" in self.download_options:
            tracks = self.download_options.get("subtitle_tracks") or []
            languages = list(
                dict.fromkeys(
                    str(track.get("language", "")).strip()
                    for track in tracks
                    if isinstance(track, dict) and track.get("language")
                )
            )
            self.sub_lang = languages[0] if languages else None
            self.subtitle_status = "pending" if languages else "unavailable"
            if languages:
                self.downloaded_sub_lang = ", ".join(
                    get_full_language_name(language) for language in languages
                )
            return

        if not getattr(self, "is_playlist_sub", False):
            return

        self.subtitle_status = "unavailable"
        self.set_download_state(DownloadState.INSPECTING)
        self.status_signal.emit(tr("status_inspecting_subs"))
        primary_sub_lang = self.settings.get("primary_sub_lang", "ar")
        secondary_sub_lang = self.settings.get("secondary_sub_lang", "en")
        fallback_enabled = self.settings.get("download_any_sub_fallback", False)
        subtitles_dict = {}

        try:
            info = run_ytdlp_json(
                ["--flat-playlist", self.url],
                cancel_check=lambda: self.is_cancelled,
                settings=self.settings,
            )
            if info.get("_type") == "playlist":
                entries = info.get("entries")
                if entries and len(entries) > 0:
                    info = entries[0]
            subs = info.get("subtitles")
            if isinstance(subs, dict):
                for lang in subs.keys():
                    if "live_chat" not in lang.lower() and "chat" not in lang.lower():
                        subtitles_dict[lang] = {"type": "Manual", "code": lang}
            auto_subs = info.get("automatic_captions")
            if isinstance(auto_subs, dict):
                for lang in auto_subs.keys():
                    if "live_chat" not in lang.lower() and "chat" not in lang.lower():
                        if lang not in subtitles_dict:
                            subtitles_dict[lang] = {"type": "Auto", "code": lang}
        except Exception as error:
            if self._is_cancellation_error(error):
                raise Exception("DOWNLOAD_CANCELLED") from error

        chosen_sub_lang, chosen_sub_type = resolve_best_subtitle(
            subtitles_dict, primary_sub_lang, secondary_sub_lang, fallback_enabled
        )

        if chosen_sub_lang:
            self.sub_lang = chosen_sub_lang
            self.subtitle_kind = (
                "auto" if "auto" in (chosen_sub_type or "") else "manual"
            )
            lang_name = get_full_language_name(chosen_sub_lang)
            self.subtitle_status = "downloaded"
            self.downloaded_sub_lang = lang_name
        else:
            self.sub_lang = None
            self.subtitle_kind = None

    def _build_cli_args(self, base_path, format_override=None, skip_subs=False):
        args = get_ytdlp_cli_args(self.settings)
        filename_template = str(
            self.settings.get("filename_template", "%(title)s.%(ext)s") or ""
        ).strip()
        default_template = "%(title)s.%(ext)s"
        output_directory = os.path.dirname(os.path.abspath(base_path))
        if output_directory:
            os.makedirs(output_directory, exist_ok=True)
        output_template = f"{base_path}.%(ext)s"
        use_custom_template = bool(
            filename_template and filename_template != default_template
        )
        if use_custom_template:
            normalized_template = filename_template.replace("\\", "/")
            is_windows_absolute = (
                len(normalized_template) >= 3
                and normalized_template[1:3] == ":/"
            )
            if (
                normalized_template.startswith("/")
                or is_windows_absolute
                or any(part == ".." for part in normalized_template.split("/"))
            ):
                raise ValueError(tr("filename_template_invalid"))
            filename_prefix = str(
                (self.download_options or {}).get("filename_prefix") or ""
            )
            if filename_prefix:
                template_directory, template_name = os.path.split(normalized_template)
                filename_template = os.path.join(
                    template_directory, filename_prefix + template_name
                )
            output_template = os.path.join(os.path.dirname(base_path), filename_template)

        try:
            concurrent_fragments = int(self.settings.get("concurrent_fragments", 4))
        except (TypeError, ValueError):
            concurrent_fragments = 4
        concurrent_fragments = max(1, min(16, concurrent_fragments))

        args += [
            "-o",
            output_template,
            "-N",
            str(concurrent_fragments),
            "--no-colors",
            "--no-warnings",
            "--newline",
            "-c",
            "-R",
            "5",
            "--fragment-retries",
            "5",
            "--retry-sleep",
            "http:1",
            "--socket-timeout",
            "20",
        ]

        if hasattr(self, "current_limit") and self.current_limit:
            args += ["-r", str(self.current_limit)]

        ffmpeg_path = get_ffmpeg_path()
        if not ffmpeg_path:
            raise Exception(tr("error_ffmpeg_missing"))
        args += ["--ffmpeg-location", os.path.dirname(ffmpeg_path)]

        selected_tracks = (
            self.download_options.get("subtitle_tracks")
            if self.download_options is not None
            else None
        )
        if selected_tracks is not None and not skip_subs:
            manual_languages = []
            automatic_languages = []
            for track in selected_tracks:
                if not isinstance(track, dict):
                    continue
                language = str(track.get("language", "")).strip()
                if not language:
                    continue
                kind = str(track.get("kind", "manual")).lower()
                target = automatic_languages if kind in {"auto", "automatic"} else manual_languages
                if language not in target:
                    target.append(language)

            all_languages = list(dict.fromkeys(manual_languages + automatic_languages))
            if manual_languages:
                args.append("--write-subs")
            if automatic_languages:
                args.append("--write-auto-subs")
            if all_languages:
                args += [
                    "--sub-langs",
                    ",".join(all_languages),
                    "--sub-format",
                    str(self.download_options.get("subtitle_format", "srt")),
                ]
        elif self.sub_lang and not skip_subs:
            subtitle_flag = (
                "--write-auto-sub"
                if self.subtitle_kind == "auto"
                else "--write-sub"
            )
            args += [
                subtitle_flag,
                "--sub-langs",
                self.sub_lang,
                "--sub-format",
                "srt",
            ]

        fmt = format_override or self.format_code
        if fmt.startswith("audio:"):
            parts = fmt.split(":")
            audio_container = (
                self.download_options.get("audio_format")
                if self.download_options is not None
                else None
            ) or self.settings.get("audio_container", "mp3")
            if len(parts) == 4:
                _, format_id, orig_ext, bitrate = parts
            elif len(parts) == 3:
                _, codec, bitrate = parts
                format_id = "bestaudio/best"
            else:
                bitrate = "128"
                format_id = "bestaudio/best"
            extract_codec = audio_container
            if audio_container == "mp4":
                extract_codec = "m4a"
            elif audio_container == "mkv":
                extract_codec = "mka"
            args += [
                "-f",
                format_id,
                "-x",
                "--audio-format",
                extract_codec,
                "--audio-quality",
                str(bitrate),
            ]
        else:
            quality_fallback = self.settings.get("quality_fallback", True)
            if not quality_fallback and "<=" in fmt:
                strict_format = fmt.replace("<=", "=")
                if strict_format.endswith("/best"):
                    strict_format = strict_format[:-5]
                args += ["-f", strict_format]
            else:
                args += ["-f", fmt]

            chosen_ext = os.path.splitext(self.save_path)[1].lower().replace(".", "")
            if chosen_ext in ["mp4", "mkv", "mov", "webm"]:
                merge_ext = "mp4" if chosen_ext == "mov" else chosen_ext
                args += ["--merge-output-format", merge_ext]
                if chosen_ext in ["mp4", "mov"]:
                    args += ["--postprocessor-args", "Merger:-c:a aac"]

        if self.download_options is None:
            args += [
                "--add-metadata",
                "--convert-thumbnails",
                "jpg",
                "--embed-thumbnail",
                "--parse-metadata",
                "%(upload_date>%Y)s:%(meta_date)s",
            ]
        else:
            if self.download_options.get("embed_metadata", True):
                args += [
                    "--add-metadata",
                    "--parse-metadata",
                    "%(upload_date>%Y)s:%(meta_date)s",
                ]
            if self.download_options.get("embed_thumbnail", True):
                args += ["--convert-thumbnails", "jpg", "--embed-thumbnail"]

        args += [
            "--progress-template",
            "download-progress:%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress._downloaded_bytes_str)s|%(progress._total_bytes_str)s|%(progress.status)s|%(progress.filename)s",
        ]
        if use_custom_template:
            args += ["--print", "after_move:__AHS_FILEPATH__%(filepath)s"]

        args.extend(get_custom_ytdlp_args(self.settings))
        args.append(self.url)
        return args

    def _parse_progress_line(self, line_str):
        raw = line_str[len("download-progress:") :].strip()
        parts = raw.split("|")
        if len(parts) < 6:
            return

        percent_str = parts[0]
        speed_clean = self.clean_ansi(parts[1]) if parts[1] != "NA" else "N/A"
        eta_clean = self.clean_ansi(parts[2]) if parts[2] != "NA" else "N/A"
        downloaded_clean = self.clean_ansi(parts[3]) if parts[3] != "NA" else "0B"
        total_clean = self.clean_ansi(parts[4]) if parts[4] != "NA" else "Unknown"
        status_clean = parts[5]

        p_clean = self.clean_ansi(percent_str).replace("%", "")
        try:
            percent_raw = float(p_clean)
        except ValueError:
            percent_raw = 0.0
        percent_raw = max(0.0, min(100.0, percent_raw))

        filename_clean = parts[6] if len(parts) > 6 else ""
        fn_lower = filename_clean.lower()
        is_sub = any(ext in fn_lower for ext in [".srt", ".vtt", ".ass", ".lrc"])

        if is_sub:
            sub_percent = min(1, max(0, int(percent_raw * 0.01)))
            if sub_percent > self.last_percent:
                self.last_percent = sub_percent
                self.progress_signal.emit(sub_percent)
            self.set_download_state(DownloadState.DOWNLOADING)
            self.status_signal.emit(tr("status_downloading_subs"))
            return

        if status_clean == "finished":
            self.current_speed_bps = 0.0  # تصفير السرعة
            expected_files = getattr(self, "expected_files_count", 1)
            if expected_files >= 2:
                self.finished_files_count += 1
                if self.finished_files_count < expected_files:
                    self.download_phase = 2
                    self.last_percent = max(self.last_percent, 85)
                    self.progress_signal.emit(self.last_percent)
                    return
            self.last_percent = 99
            self.progress_signal.emit(99)
            self.set_download_state(DownloadState.PROCESSING)
            self.status_signal.emit(tr("status_processing"))
            return

        format_code_str = str(getattr(self, "format_code", ""))
        is_audio = format_code_str.startswith("audio:")
        is_two_parts = not is_audio and (
            getattr(self, "expected_files_count", 1) >= 2
            or ("+" in format_code_str)
        )

        if is_two_parts:
            if getattr(self, "finished_files_count", 0) >= 1:
                self.download_phase = 2
            elif (
                self.download_phase == 1
                and getattr(self, "last_raw_percent", -1) > 70
                and percent_raw < 30
            ):
                self.download_phase = 2

        if is_audio:
            display_percent = 1 + int((percent_raw / 100.0) * 98.0)
        elif is_two_parts:
            if self.download_phase == 1:
                display_percent = 1 + int((percent_raw / 100.0) * 84.0)
            else:
                display_percent = 86 + int((percent_raw / 100.0) * 13.0)
        else:
            display_percent = 1 + int((percent_raw / 100.0) * 98.0)

        display_percent = max(self.last_percent, display_percent)
        display_percent = min(99, max(1, display_percent))

        current_time = time.time()
        if (current_time - self.last_update_time > 0.5) or (display_percent != self.last_percent):
            self.progress_signal.emit(display_percent)
            self.current_speed_str = speed_clean
            self.current_speed_bps = self._parse_speed_to_bps(speed_clean)
            self.set_download_state(DownloadState.DOWNLOADING)
            self.progress_details_signal.emit(
                f"{downloaded_clean} / {total_clean}",
                speed_clean,
                eta_clean,
                parse_eta_seconds(eta_clean),
            )
            self.last_update_time = current_time
            self.last_percent = display_percent
            self.last_raw_percent = percent_raw

    def _run_download_process(self, cli_args):
        ytdlp_path = BinaryManager.get_binary_path("yt-dlp")
        if not ytdlp_path:
            raise Exception(tr("error_ytdlp_missing"))

        full_cmd = [ytdlp_path] + cli_args

        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE
            creationflags = subprocess.CREATE_NO_WINDOW

        process = subprocess.Popen(
            full_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startupinfo,
            creationflags=creationflags,
            start_new_session=(os.name == "posix"),
        )
        self.proc = process

        line_queue = queue.Queue()

        def _reader_thread():
            try:
                if process.stdout is not None:
                    for line in iter(process.stdout.readline, ""):
                        if line:
                            line_queue.put(line)
                        else:
                            break
            except Exception:
                pass
            finally:
                line_queue.put(None)

        reader = threading.Thread(target=_reader_thread, daemon=True)
        reader.start()

        error_lines = []
        process_finished = False
        process_exit_time = None
        try:
            while True:
                if self.is_cancelled:
                    raise Exception("DOWNLOAD_CANCELLED")

                if self.is_paused:
                    self._suspend_proc()
                    while self.is_paused:
                        if self.is_cancelled:
                            self._resume_proc()
                            raise Exception("DOWNLOAD_CANCELLED")
                        time.sleep(0.2)
                    self._resume_proc()

                try:
                    line = line_queue.get(timeout=0.5)
                except queue.Empty:
                    if process.poll() is not None:
                        if process_exit_time is None:
                            process_exit_time = time.monotonic()
                        elif time.monotonic() - process_exit_time > 2.0:
                            raise RuntimeError(
                                "yt-dlp exited but its output stream did not close"
                            )
                    else:
                        process_exit_time = None
                    continue

                if line is None:
                    break

                line_str = line.strip()
                if not line_str:
                    continue

                if line_str.startswith("__AHS_FILEPATH__"):
                    final_path = line_str[len("__AHS_FILEPATH__"):].strip()
                    if final_path:
                        self.save_path = final_path
                    continue

                if "ERROR:" in line_str or "Error:" in line_str:
                    error_lines.append(line_str)

                if line_str.startswith("download-progress:"):
                    self._parse_progress_line(line_str)

            rc = process.wait()
            process_finished = True
            # Reap descendants that outlived yt-dlp after closing its output stream.
            self._kill_proc()
            if self.is_cancelled:
                raise Exception("DOWNLOAD_CANCELLED")
            if rc != 0:
                err_summary = (
                    "\n".join(error_lines)
                    if error_lines
                    else f"Download failed with exit code {rc}"
                )
                raise Exception(err_summary)
        finally:
            if not process_finished:
                # The process-group leader may have exited while a child still owns stdout.
                self._kill_proc()

            reader.join(timeout=1.0)
            if reader.is_alive() and process.stdout is not None:
                try:
                    process.stdout.close()
                except Exception:
                    pass
                reader.join(timeout=0.5)

            if process.stdout is not None and not process.stdout.closed:
                process.stdout.close()
            if self.proc is process:
                self.proc = None

    def _finalize_download(self):
        """Post-process the downloaded file (subtitles, merging) and emit completion signals."""
        if self.is_cancelled:
            return
        self.save_path = process_download_post_processing(
            self,
            self.save_path,
            self.sub_lang,
            self.format_code,
            settings=self.settings,
            cancel_check=lambda: getattr(self, "is_cancelled", False),
            options=self.download_options,
        )
        if self.is_cancelled:
            return
        self.finished_signal.emit(self.save_path)
        self.emit_done_status()

    def _cleanup_after_cancellation(self):
        """Apply the correct fragment policy after a worker is cancelled."""
        if self._preserve_partial_files_on_cancel:
            logger.info(
                "Preserving partial download files for application restart: %s",
                self.save_path,
            )
            return
        self.cleanup_files()

    def _is_cancellation_error(self, error):
        """Return whether an exception represents this worker's cancellation."""
        return self.is_cancelled or "CANCELLED" in str(error).upper()

    def _raise_if_cancelled(self):
        """Abort the current worker operation as soon as cancellation is requested."""
        if self.is_cancelled:
            raise Exception("DOWNLOAD_CANCELLED")

    def _finish_cancellation(self):
        """Publish cancellation and apply the configured partial-file policy."""
        self.set_download_state(DownloadState.CANCELLED)
        self.status_signal.emit(tr("status_cancelled"))
        self._cleanup_after_cancellation()

    def _load_thumbnail_if_needed(self):
        """Load a card thumbnail from known metadata, extracting it only as a fallback."""
        if not getattr(self, "needs_thumbnail", False):
            return

        try:
            self._raise_if_cancelled()
            thumbnail_url = (self.thumbnail_url or "").strip()
            info = None
            if not thumbnail_url:
                # Older call sites and restored downloads may not have retained metadata.
                info = run_ytdlp_json(
                    ["--flat-playlist", self.url],
                    cancel_check=lambda: self.is_cancelled,
                    settings=self.settings,
                )
                thumbnail_url = (info.get("thumbnail") or "").strip()

            self._raise_if_cancelled()
            if not thumbnail_url:
                return

            if thumbnail_url.startswith("//"):
                thumbnail_url = f"https:{thumbnail_url}"
            elif not thumbnail_url.startswith(("http://", "https://")):
                video_id = (info or {}).get("id")
                if not video_id:
                    return
                thumbnail_url = f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg"

            req = urllib.request.Request(thumbnail_url, headers={"User-Agent": "Mozilla/5.0"})
            image_chunks = []
            with urllib.request.urlopen(req, timeout=5) as response:
                while True:
                    self._raise_if_cancelled()
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    image_chunks.append(chunk)

            self._raise_if_cancelled()
            image_data = b"".join(image_chunks)
            if image_data:
                self.thumb_loaded_signal.emit(image_data)
        except Exception as e:
            if self._is_cancellation_error(e):
                raise Exception("DOWNLOAD_CANCELLED") from e
            logger.warning(f"Lazy thumbnail download failed: {e}")

    def _run_download_with_retries(self, cli_args):
        """Run a download with bounded retries for transient network failures."""
        for attempt in range(1, self.MAX_DOWNLOAD_ATTEMPTS + 1):
            self._raise_if_cancelled()
            try:
                self._run_download_process(cli_args)
                return
            except Exception as error:
                if (
                    self._is_cancellation_error(error)
                    or not self._is_retryable_network_error(error)
                    or attempt >= self.MAX_DOWNLOAD_ATTEMPTS
                ):
                    raise

                self.set_download_state(DownloadState.RETRYING)
                self.status_signal.emit(
                    tr("status_retrying").format(
                        attempt=attempt,
                        max=self.MAX_DOWNLOAD_ATTEMPTS - 1,
                    )
                )
                delay = self._retry_delay_seconds(error, attempt)
                wait_steps = round(delay / self.RETRY_WAIT_INTERVAL)
                for _ in range(wait_steps):
                    self._raise_if_cancelled()
                    time.sleep(self.RETRY_WAIT_INTERVAL)

    def _execute_download(self, cli_args, video_title):
        try:
            self._raise_if_cancelled()
            self._load_thumbnail_if_needed()
            self._raise_if_cancelled()
            self.set_download_state(DownloadState.STARTING)
            self.status_signal.emit(tr("status_starting"))

            self._run_download_with_retries(cli_args)
            self._finalize_download()

        except Exception as e:
            raw_err = str(e)
            err_msg = self.clean_ansi(raw_err)
            if self._is_cancellation_error(e):
                self._finish_cancellation()
            elif self.sub_lang and (
                "subtitle" in err_msg.lower() or "subtitles" in err_msg.lower()
            ):
                logger.warning(
                    f"Subtitle download failed: {err_msg}. Retrying without subtitles..."
                )
                self.subtitle_status = "failed"
                self.sub_lang = None
                self.set_download_state(DownloadState.RETRYING)
                self.status_signal.emit(tr("status_sub_failed_retrying"))

                base_path, _ = os.path.splitext(self.save_path)
                fallback_args = self._build_cli_args(base_path, skip_subs=True)
                try:
                    self._run_download_with_retries(fallback_args)
                    self._finalize_download()
                except Exception as retry_e:
                    retry_raw_err = str(retry_e)
                    retry_err_msg = self.clean_ansi(retry_raw_err)
                    if self._is_cancellation_error(retry_e):
                        self._finish_cancellation()
                    else:
                        self._handle_download_error(retry_raw_err, retry_err_msg)

            elif not getattr(self, "already_tried_fallback", False):
                err_lower = err_msg.lower()
                format_keywords = [
                    "unsupported format",
                    "requested format",
                    "format is not available",
                    "format code",
                    "video format",
                    "audio format",
                ]
                is_network = self._is_retryable_network_error(err_msg)
                is_format_err = any(k in err_lower for k in format_keywords)
                if is_network or not is_format_err:
                    self._handle_download_error(raw_err, err_msg)
                else:
                    self.already_tried_fallback = True
                    logger.warning(
                        f"Download or postprocessing failed: {err_msg}. Retrying with safe fallback format..."
                    )

                    base, _ = os.path.splitext(self.save_path)
                    if self.format_code.startswith("audio:"):
                        new_ext = ".mp3"
                        status_lbl = tr("status_fallback_audio")
                        fallback_fmt = "audio:ba:mp3:192"
                    else:
                        new_ext = ".mp4"
                        status_lbl = tr("status_fallback_video")
                        fallback_fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"

                    self.save_path = base + new_ext
                    self.set_download_state(DownloadState.RETRYING)
                    self.status_signal.emit(status_lbl)

                    try:
                        self.finished_files_count = 0
                        self.last_percent = -1
                        self.last_raw_percent = -1
                        self.progress_signal.emit(0)
                        fallback_args = self._build_cli_args(base, format_override=fallback_fmt)
                        self._run_download_with_retries(fallback_args)
                        self._finalize_download()
                    except Exception as retry_e:
                        retry_raw_err = str(retry_e)
                        retry_err_msg = self.clean_ansi(retry_raw_err)
                        if self._is_cancellation_error(retry_e):
                            self._finish_cancellation()
                        else:
                            self._handle_download_error(retry_raw_err, retry_err_msg)
            else:
                self._handle_download_error(raw_err, err_msg)

    def run(self):
        video_title = os.path.splitext(os.path.basename(self.save_path))[0]
        try:
            self._raise_if_cancelled()
            self._resolve_subtitles(video_title)
            self._raise_if_cancelled()
            base_path, _ = os.path.splitext(self.save_path)
            cli_args = self._build_cli_args(base_path)
        except Exception as e:
            raw_err = str(e)
            err_msg = self.clean_ansi(raw_err)
            if self._is_cancellation_error(e):
                self._finish_cancellation()
            else:
                self._handle_download_error(raw_err, err_msg)
            return
        self._execute_download(cli_args, video_title)

    def emit_done_status(self):
        self.set_download_state(DownloadState.COMPLETED)
        self.current_speed_bps = 0.0
        self.last_percent = 100
        self.progress_signal.emit(100)
        status_str = tr("status_done")
        sub_status = getattr(self, "subtitle_status", None)

        if getattr(self, "sub_lang", None) and sub_status != "failed":
            sub_status = "downloaded"
            from utils.subtitles import get_full_language_name

            selected_tracks = (
                self.download_options.get("subtitle_tracks")
                if self.download_options is not None
                else None
            )
            if selected_tracks and len(selected_tracks) > 1:
                languages = list(
                    dict.fromkeys(
                        str(track.get("language", "")).strip()
                        for track in selected_tracks
                        if isinstance(track, dict) and track.get("language")
                    )
                )
                self.downloaded_sub_lang = ", ".join(
                    get_full_language_name(language) for language in languages
                )
            else:
                self.downloaded_sub_lang = get_full_language_name(self.sub_lang)

        if sub_status == "downloaded":
            lang_lbl = getattr(self, "downloaded_sub_lang", "")
            status_str += f" | {tr('status_sub_downloaded_prefix')}{lang_lbl}"
        elif sub_status == "failed":
            status_str += f" | {tr('status_sub_failed_suffix')}"
        elif sub_status == "unavailable" and getattr(self, "is_playlist_sub", False):
            status_str += f" | {tr('status_sub_unavailable_suffix')}"
        self.status_signal.emit(status_str)

    def _handle_download_error(self, raw_err, err_msg):
        self.error_message = err_msg or raw_err or ""
        err_lower = err_msg.lower()
        try:
            has_nonempty_output = (
                bool(self.save_path)
                and os.path.isfile(self.save_path)
                and os.path.getsize(self.save_path) > 0
            )
        except OSError:
            has_nonempty_output = False
        is_thumbnail_error = any(
            marker in err_lower for marker in ("thumbnail", "cover")
        )
        if has_nonempty_output and is_thumbnail_error:
            try:
                validate_media_output(
                    self.save_path,
                    "audio" if str(self.format_code).startswith("audio:") else "video",
                )
            except Exception as validation_error:
                logger.warning(
                    "Keeping download out of the completed state because output validation failed: %s",
                    validation_error,
                )
                self.error_message = str(validation_error)
                err_msg = self.error_message
                err_lower = err_msg.lower()
                has_nonempty_output = False

        if has_nonempty_output and is_thumbnail_error:
            self.set_download_state(DownloadState.COMPLETED)
            self.status_signal.emit(tr("status_cover_failed"))
        elif self._is_retryable_network_error(err_msg):
            self.set_download_state(DownloadState.FAILED)
            self.is_connection_error = True
            self.status_signal.emit(tr("status_error_conn"))
        else:
            self.set_download_state(DownloadState.FAILED)
            missing_tool_message = str(tr("error_ffmpeg_missing") or "").strip().lower()
            if missing_tool_message and missing_tool_message in err_lower:
                self.status_signal.emit(tr("status_ffmpeg_missing"))
            else:
                clean_err = err_msg.replace("ERROR:", "").replace("Error:", "").strip()
                if "\n" in clean_err:
                    clean_err = clean_err.split("\n")[0]
                if len(clean_err) > 80:
                    clean_err = clean_err[:77] + "..."
                self.status_signal.emit(tr("status_error_prefix") + clean_err)
