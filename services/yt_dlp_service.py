import json
import os
import queue
import re
import shlex
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar, cast

from services.binary_manager import BinaryManager
from utils.locales import tr
from utils.logger import logger
from utils.settings_protocol import SettingsProvider

T = TypeVar("T")

YTDLP_NETWORK_ERROR_MARKERS = (
    "connection broken",
    "connection aborted",
    "connection refused",
    "connection reset",
    "connreset",
    "timeout",
    "timed out",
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
)

YTDLP_MAX_ATTEMPTS = 3
YTDLP_RETRY_WAIT_INTERVAL = 0.1


def get_ytdlp_http_status(error: BaseException | str) -> int | None:
    """Extract an HTTP status code from a yt-dlp error message."""
    match = re.search(
        r"\bhttp(?:\s+error)?\s+(\d{3})\b",
        str(error),
        flags=re.IGNORECASE,
    )
    return int(match.group(1)) if match else None


def is_retryable_ytdlp_error(error: BaseException | str) -> bool:
    """Return whether an error is likely to recover without changing the request."""
    status = get_ytdlp_http_status(error)
    if status is not None:
        return status in {408, 425, 429} or 500 <= status <= 599

    message = str(error).lower()
    return any(marker in message for marker in YTDLP_NETWORK_ERROR_MARKERS)


def get_ytdlp_retry_delay(error: BaseException | str, failed_attempt: int) -> float:
    """Return a bounded delay, using longer exponential backoff for rate limits."""
    status = get_ytdlp_http_status(error)
    message = str(error).lower()
    is_rate_limited = status == 429 or any(
        marker in message for marker in ("too many requests", "rate limit exceeded")
    )
    if is_rate_limited:
        return min(10.0, 5.0 * (2 ** max(0, failed_attempt - 1)))
    return 3.0


def run_ytdlp_with_retries(
    operation: Callable[[], T],
    cancel_check: Callable[[], bool] | None = None,
    *,
    on_retry: Callable[[int, int, Exception], None] | None = None,
    reset_callback: Callable[[], None] | None = None,
    max_attempts: int = YTDLP_MAX_ATTEMPTS,
) -> T:
    """Retry a yt-dlp inspection operation after transient errors, honoring cancellation.

    reset_callback can clear partial metadata collected during a failed streamed attempt.
    """
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        if cancel_check is not None and cancel_check():
            raise Exception("CANCELLED")
        try:
            return operation()
        except Exception as error:
            is_cancelled = str(error).strip().upper() in {"CANCELLED", "DOWNLOAD_CANCELLED"}
            if cancel_check is not None:
                is_cancelled = is_cancelled or cancel_check()
            if (
                is_cancelled
                or not is_retryable_ytdlp_error(error)
                or attempt >= attempts
            ):
                raise

            if on_retry is not None:
                on_retry(attempt, attempts - 1, error)
            else:
                logger.warning(
                    "yt-dlp inspection failed; retrying %s/%s: %s",
                    attempt,
                    attempts - 1,
                    error,
                )

            delay_steps = round(
                get_ytdlp_retry_delay(error, attempt) / YTDLP_RETRY_WAIT_INTERVAL
            )
            for _ in range(delay_steps):
                if cancel_check is not None and cancel_check():
                    raise Exception("CANCELLED") from error
                time.sleep(YTDLP_RETRY_WAIT_INTERVAL)

            if reset_callback is not None:
                reset_callback()

    raise RuntimeError("yt-dlp retry loop exited unexpectedly")


def _get_platform_popen_kwargs() -> dict[str, Any]:
    """Return subprocess options required by the current operating system."""
    if os.name == "nt":
        windows_subprocess = cast(Any, subprocess)
        startupinfo = windows_subprocess.STARTUPINFO()
        startupinfo.dwFlags |= windows_subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = windows_subprocess.SW_HIDE
        return {
            "startupinfo": startupinfo,
            "creationflags": windows_subprocess.CREATE_NO_WINDOW,
        }
    if os.name == "posix":
        return {"start_new_session": True}
    return {}


def get_ytdlp_cli_args(settings: SettingsProvider) -> list[str]:
    """Generates standard CLI flags for cookies, JS runtimes, and extractor arguments."""

    args = ["--no-colors", "--no-warnings"]
    cookies_type = settings.get("cookies_type", "none")
    if cookies_type in ["chrome", "firefox", "edge", "brave", "opera", "safari", "vivaldi"]:
        args += ["--cookies-from-browser", cookies_type]
    elif cookies_type == "custom":
        custom_path = settings.get("custom_cookies_path", "")
        if custom_path and os.path.exists(custom_path):
            args += ["--cookies", custom_path]

    # Register available JavaScript runtimes. Deno remains yt-dlp's default.
    runtime_aliases = {
        "deno": ("deno",),
        "node": ("node",),
        "quickjs": ("qjs", "quickjs"),
        "bun": ("bun",),
    }
    for runtime, binary_names in runtime_aliases.items():
        runtime_path = next(
            (
                path for name in binary_names
                if (path := BinaryManager.get_binary_path(name))
            ),
            None,
        )
        if runtime_path:
            args += ["--js-runtimes", f"{runtime}:{runtime_path}"]

    # Remote EJS downloads are opt-in. Deno supports the npm remote component.
    if settings.get("yt_dlp_remote_ejs", False) and BinaryManager.get_binary_path("deno"):
        args += ["--remote-components", "ejs:npm"]

    proxy = str(settings.get("proxy", "") or "").strip()
    if proxy:
        args += ["--proxy", proxy]

    # YouTube client arguments to prevent 403 Forbidden
    args += ["--extractor-args", "youtube:player_client=default,ios"]
    return args


def get_custom_ytdlp_args(settings: SettingsProvider) -> list[str]:
    """Parse optional user-supplied yt-dlp flags without shell execution."""
    raw_args = str(settings.get("custom_ytdlp_args", "") or "").strip()
    if not raw_args:
        return []
    try:
        return shlex.split(raw_args)
    except ValueError as error:
        logger.warning("Ignoring malformed custom yt-dlp arguments: %s", error)
        return []


def _terminate_ytdlp_process(proc: subprocess.Popen, timeout: float = 1.0) -> None:
    """Stop yt-dlp and reap it, including child processes used by extractors.

    POSIX processes are started in a dedicated session, so signalling the
    process group also reaches child processes such as JavaScript runtimes.
    On Windows, taskkill's /T option is used for the process tree.
    """
    if os.name == "posix":
        import signal

        try:
            # Signal the group even when the original yt-dlp process has exited;
            # a child process may still be holding the captured output pipes.
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except OSError as err:
            logger.warning(f"Failed to terminate yt-dlp process group: {err}")
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
    else:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=timeout,
                check=False,
            )
        except Exception as err:
            logger.warning(f"Failed to terminate yt-dlp process tree: {err}")
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    try:
        proc.communicate(timeout=timeout)
        return
    except subprocess.TimeoutExpired:
        pass

    if os.name == "posix":
        import signal

        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        try:
            proc.kill()
        except OSError:
            pass

    try:
        proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Last-resort cleanup for the direct child and its Popen resources.
        try:
            proc.kill()
        except OSError:
            pass
        proc.communicate()


def run_ytdlp_json(
    extra_args: list[str],
    cancel_check: Callable[[], bool] | None = None,
    *,
    settings: SettingsProvider,
) -> dict[str, Any]:
    """
    Executes yt-dlp.exe with --dump-single-json and parses the stdout JSON dict.
    Supports cancellation polling and hides console window on Windows.
    """
    ytdlp_path = BinaryManager.get_binary_path("yt-dlp")
    if not ytdlp_path:
        raise Exception(tr("error_ytdlp_missing"))

    cmd = [ytdlp_path] + get_ytdlp_cli_args(settings) + extra_args + ["--dump-single-json"]

    popen_kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    popen_kwargs.update(_get_platform_popen_kwargs())
    proc = subprocess.Popen(cmd, **popen_kwargs)

    try:
        if cancel_check:
            while True:
                if cancel_check():
                    raise Exception("CANCELLED")
                try:
                    stdout, stderr = proc.communicate(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    continue
        else:
            stdout, stderr = proc.communicate()
    except Exception:
        try:
            _terminate_ytdlp_process(proc)
        except Exception as cleanup_error:
            logger.warning(f"Failed to fully clean up yt-dlp process: {cleanup_error}")
        raise

    if proc.returncode != 0:
        err_msg = stderr.strip() if stderr else f"yt-dlp process returned code {proc.returncode}"
        raise Exception(err_msg)

    idx_start = stdout.find("{")
    idx_end = stdout.rfind("}")
    if idx_start != -1 and idx_end != -1:
        try:
            return json.loads(stdout[idx_start : idx_end + 1])
        except json.JSONDecodeError as err:
            logger.error(f"Failed to parse extracted JSON block from yt-dlp: {err}")
            raise Exception(f"Failed to parse yt-dlp JSON response: {err}") from err

    try:
        return json.loads(stdout)
    except json.JSONDecodeError as err:
        logger.error(f"Failed to parse stdout JSON from yt-dlp: {err}")
        raise Exception(f"Failed to parse yt-dlp output: {err}") from err


def _terminate_ytdlp_stream_process(
    proc: subprocess.Popen,
    reader_thread: threading.Thread,
    stop_reader: threading.Event,
    timeout: float = 1.0,
) -> None:
    """Stop a streaming yt-dlp process tree and release its stdout reader."""
    stop_reader.set()

    if os.name == "posix":
        import signal

        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except OSError as err:
            logger.warning(f"Failed to terminate yt-dlp stream process group: {err}")
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

        # Reap the direct child, then kill any remaining members of its group.
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            pass

        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError as err:
            logger.warning(f"Failed to kill yt-dlp stream process group: {err}")
            if proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
    else:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=timeout,
                check=False,
            )
        except Exception as err:
            logger.warning(f"Failed to terminate yt-dlp stream process tree: {err}")
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            logger.error("yt-dlp stream process did not exit after forced termination")

    reader_thread.join(timeout=timeout)
    if reader_thread.is_alive():
        logger.warning("yt-dlp stdout reader did not stop after process cleanup")
    elif proc.stdout is not None:
        proc.stdout.close()


def run_ytdlp_json_stream(
    extra_args: list[str],
    on_item: Callable[[dict[str, Any]], None],
    cancel_check: Callable[[], bool] | None = None,
    *,
    settings: SettingsProvider,
) -> int:
    """Stream one yt-dlp JSON object per video without buffering the playlist.

    Unlike ``--dump-single-json``, ``--dump-json`` writes one compact JSON
    record per video. A bounded queue prevents the stdout reader from building
    an unbounded in-memory backlog if parsing or callbacks fall behind.
    """
    ytdlp_path = BinaryManager.get_binary_path("yt-dlp")
    if not ytdlp_path:
        raise Exception(
            tr(
                "error_ytdlp_missing",
            )
        )

    cmd = [ytdlp_path] + get_ytdlp_cli_args(settings) + extra_args + ["--dump-json"]

    output_queue: queue.Queue = queue.Queue(maxsize=32)
    stop_reader = threading.Event()
    end_of_stream = object()

    # Redirect stderr to a temporary file so a full stderr pipe can never block
    # yt-dlp. The file is read only if the process reports an error.
    with tempfile.TemporaryFile(mode="w+b") as stderr_file:
        popen_kwargs: dict[str, Any] = {
            "stdout": subprocess.PIPE,
            "stderr": stderr_file,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
        }
        popen_kwargs.update(_get_platform_popen_kwargs())
        proc = subprocess.Popen(cmd, **popen_kwargs)

        reader_error: list[Exception] = []

        def read_stdout() -> None:
            try:
                if proc.stdout is None:
                    return
                for line in proc.stdout:
                    while not stop_reader.is_set():
                        try:
                            output_queue.put(line, timeout=0.1)
                            break
                        except queue.Full:
                            continue
                    if stop_reader.is_set():
                        break
            except Exception as err:
                reader_error.append(err)
            finally:
                while not stop_reader.is_set():
                    try:
                        output_queue.put(end_of_stream, timeout=0.1)
                        break
                    except queue.Full:
                        continue

        reader_thread = threading.Thread(
            target=read_stdout,
            name="YtDlpJsonStreamReader",
            daemon=True,
        )
        reader_thread.start()

        item_count = 0
        process_exit_time = None
        try:
            while True:
                if cancel_check and cancel_check():
                    raise Exception("CANCELLED")

                try:
                    line = output_queue.get(timeout=0.1)
                except queue.Empty:
                    if proc.poll() is not None:
                        if process_exit_time is None:
                            process_exit_time = time.monotonic()
                        elif (
                            time.monotonic() - process_exit_time > 2.0 and reader_thread.is_alive()
                        ):
                            raise Exception(
                                "yt-dlp exited but its JSON output stream did not close"
                            )
                    continue

                if line is end_of_stream:
                    break

                if not line.strip():
                    continue

                try:
                    item = json.loads(line)
                except json.JSONDecodeError as err:
                    raise Exception(
                        f"Failed to parse yt-dlp JSON output line {item_count + 1}: {err}"
                    ) from err

                if not isinstance(item, dict):
                    raise Exception(f"Unexpected yt-dlp JSON value on output line {item_count + 1}")

                on_item(item)
                item_count += 1

            wait_deadline = time.monotonic() + 5.0
            while proc.poll() is None:
                if cancel_check and cancel_check():
                    raise Exception("CANCELLED")
                if time.monotonic() >= wait_deadline:
                    raise Exception("yt-dlp did not exit after closing its JSON output")
                time.sleep(0.1)
            return_code = proc.returncode

            if return_code != 0:
                stderr_file.seek(0)
                stderr_text = stderr_file.read().decode("utf-8", errors="replace").strip()
                raise Exception(stderr_text or f"yt-dlp process returned code {return_code}")

            if reader_error:
                raise Exception(
                    f"Failed to read yt-dlp JSON output: {reader_error[0]}"
                ) from reader_error[0]

            return item_count
        except Exception:
            _terminate_ytdlp_stream_process(proc, reader_thread, stop_reader)
            raise
        finally:
            stop_reader.set()
            reader_thread.join(timeout=1.0)
            if not reader_thread.is_alive() and proc.stdout is not None and not proc.stdout.closed:
                proc.stdout.close()
