import os
import json
import time
import shutil
import urllib.request
import urllib.parse
import subprocess
import queue
import threading
import tempfile
from PyQt6.QtCore import QThread, pyqtSignal, QRunnable, QObject, QMutex, QMutexLocker, QThreadPool
from utils.locales import tr
from utils.logger import logger
from utils.helpers import format_bytes, get_video_resolution_label
from services.binary_manager import BinaryManager
from utils.settings_protocol import SettingsProvider


from typing import Any, Callable

def get_ytdlp_cli_args(settings: SettingsProvider) -> list[str]:
    """Generates standard CLI flags for cookies, JS runtimes, and extractor arguments."""
    from core.ffmpeg_handler import get_binary_path

    args = ["--no-colors", "--no-warnings"]
    cookies_type = settings.get("cookies_type", "none")
    if cookies_type in ["chrome", "firefox", "edge", "brave", "opera", "safari", "vivaldi"]:
        args += ["--cookies-from-browser", cookies_type]
    elif cookies_type == "custom":
        custom_path = settings.get("custom_cookies_path", "")
        if custom_path and os.path.exists(custom_path):
            args += ["--cookies", custom_path]

    # Auto-detect available JS runtime (Deno, Node, Bun, QuickJS)
    for rt in ["deno", "node", "bun", "quickjs"]:
        rt_path = get_binary_path(rt) or shutil.which(rt)
        if rt_path:
            args += ["--js-runtimes", f"{rt}:{rt_path}"]

    # YouTube client arguments to prevent 403 Forbidden
    args += ["--extractor-args", "youtube:player_client=default,ios"]
    return args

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

    startupinfo = None
    creationflags = 0
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        creationflags = subprocess.CREATE_NO_WINDOW

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        startupinfo=startupinfo,
        creationflags=creationflags,
        **({"start_new_session": True} if os.name == "posix" else {})
    )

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

    idx_start = stdout.find('{')
    idx_end = stdout.rfind('}')
    if idx_start != -1 and idx_end != -1:
        try:
            return json.loads(stdout[idx_start:idx_end + 1])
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
        raise Exception(tr(
            "error_ytdlp_missing",
        ))

    cmd = [ytdlp_path] + get_ytdlp_cli_args(settings) + extra_args + ["--dump-json"]

    startupinfo = None
    creationflags = 0
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        creationflags = subprocess.CREATE_NO_WINDOW

    output_queue: queue.Queue = queue.Queue(maxsize=32)
    stop_reader = threading.Event()
    end_of_stream = object()

    # Redirect stderr to a temporary file so a full stderr pipe can never block
    # yt-dlp. The file is read only if the process reports an error.
    with tempfile.TemporaryFile(mode="w+b") as stderr_file:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            startupinfo=startupinfo,
            creationflags=creationflags,
            **({"start_new_session": True} if os.name == "posix" else {}),
        )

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
                        elif time.monotonic() - process_exit_time > 2.0 and reader_thread.is_alive():
                            raise Exception("yt-dlp exited but its JSON output stream did not close")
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
                    raise Exception(
                        f"Unexpected yt-dlp JSON value on output line {item_count + 1}"
                    )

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
                raise Exception(
                    stderr_text or f"yt-dlp process returned code {return_code}"
                )

            if reader_error:
                raise Exception(f"Failed to read yt-dlp JSON output: {reader_error[0]}") from reader_error[0]

            return item_count
        except Exception:
            _terminate_ytdlp_stream_process(proc, reader_thread, stop_reader)
            raise
        finally:
            stop_reader.set()
            reader_thread.join(timeout=1.0)
            if not reader_thread.is_alive() and proc.stdout is not None and not proc.stdout.closed:
                proc.stdout.close()


class ThumbnailRunnableSignals(QObject):
    thumb_loaded = pyqtSignal(int, bytes)
    thumb_finished = pyqtSignal(int)

class ThumbnailRunnable(QRunnable):
    def __init__(self, index, thumbnail_url):
        super().__init__()
        self.setAutoDelete(False)
        self.index = index
        self.thumbnail_url = thumbnail_url
        self.signals = ThumbnailRunnableSignals()

    def run(self):
        try:
            if not self.thumbnail_url:
                return
            url = self.thumbnail_url
            if url.startswith("//"):
                url = f"https:{url}"
            elif not url.startswith("http"):
                url = f"https://img.youtube.com/vi/{self.thumbnail_url}/hqdefault.jpg"
            headers = {'User-Agent': 'Mozilla/5.0'}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as response:
                data = response.read()
                self.signals.thumb_loaded.emit(self.index, data)
        except Exception as e:
            logger.warning(f"Thumbnail error for {self.thumbnail_url}: {e}")
        finally:
            self.signals.thumb_finished.emit(self.index)

class SearchWorker(QThread):
    results_signal = pyqtSignal(list)
    error_signal = pyqtSignal(str)

    def __init__(self, query, video_offset=1, playlist_offset=1, *, settings: SettingsProvider):
        super().__init__()
        self.settings = settings
        self.query = query
        self.video_offset = video_offset
        self.playlist_offset = playlist_offset
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        if self._is_cancelled:
            return
        try:
            # 1. Fetch videos
            video_query = f"ytsearch500:{self.query}"
            v_items = f"{self.video_offset}:{self.video_offset + 9}"
            v_args = ["--flat-playlist", "--playlist-items", v_items, video_query]
            info = run_ytdlp_json(v_args, cancel_check=lambda: self._is_cancelled, settings=self.settings)
            if self._is_cancelled:
                return
            videos = []
            for entry in info.get('entries', []):
                if entry:
                    title = entry.get('title', '')
                    bad_titles = ['[private video]', '[deleted video]', '[unavailable video]']
                    if not title or title.lower() in bad_titles:
                        continue
                    is_live = entry.get('is_live') is True
                    live_status = str(entry.get('live_status', '')).lower()
                    dur = entry.get('duration')
                    if is_live or live_status in ('is_live', 'is_upcoming') or dur is None or dur <= 0:
                        continue
                    thumb = entry.get('thumbnail')
                    if not thumb and entry.get('thumbnails'):
                        thumb = entry.get('thumbnails')[0].get('url')
                    videos.append({
                        'id': entry.get('id'),
                        'title': title,
                        'url': entry.get('url') or f"https://www.youtube.com/watch?v={entry.get('id')}",
                        'thumbnail': thumb,
                        'uploader': entry.get('uploader') or entry.get('channel', 'Unknown Channel'),
                        'duration': entry.get('duration'),
                        'view_count': entry.get('view_count'),
                        'is_playlist': False
                    })

            if self._is_cancelled:
                return

            # 2. Fetch playlists
            encoded_query = urllib.parse.quote_plus(self.query)
            playlist_query = f"https://www.youtube.com/results?search_query={encoded_query}&sp=EgIQAw%253D%253D"
            p_items = f"{self.playlist_offset}:{self.playlist_offset + 4}"
            p_args = ["--flat-playlist", "--playlist-items", p_items, playlist_query]
            info_p = run_ytdlp_json(p_args, cancel_check=lambda: self._is_cancelled, settings=self.settings)
            if self._is_cancelled:
                return
            playlists = []
            for entry in info_p.get('entries', []):
                if entry:
                    title = entry.get('title', '')
                    if not title:
                        continue
                    thumb = entry.get('thumbnail')
                    if not thumb and entry.get('thumbnails'):
                        thumb = entry.get('thumbnails')[0].get('url')
                    playlists.append({
                        'id': entry.get('id'),
                        'title': title,
                        'url': entry.get('url') or f"https://www.youtube.com/playlist?list={entry.get('id')}",
                        'thumbnail': thumb,
                        'uploader': entry.get('uploader') or entry.get('channel', 'Unknown Channel'),
                        'duration': None,
                        'view_count': entry.get('video_count') or entry.get('playlist_count'),
                        'is_playlist': True
                    })

            # 3. Interleave and merge results (e.g. 2 videos, 1 playlist)
            merged = []
            v_idx = 0
            p_idx = 0
            while v_idx < len(videos) or p_idx < len(playlists):
                for _ in range(2):
                    if v_idx < len(videos):
                        merged.append(videos[v_idx])
                        v_idx += 1
                if p_idx < len(playlists):
                    merged.append(playlists[p_idx])
                    p_idx += 1

            if self._is_cancelled:
                return
            self.results_signal.emit(merged)
        except Exception as e:
            if not self._is_cancelled:
                self.error_signal.emit(str(e))

class SingleInspectRunnable(QRunnable):
    def __init__(self, index, url, callback, cancel_check: Callable[[], bool] | None = None, *, settings: SettingsProvider):
        super().__init__()
        self.settings = settings
        self.index = index
        self.url = url
        self.callback = callback
        self.cancel_check = cancel_check

    def _is_cancelled(self) -> bool:
        return bool(self.cancel_check and self.cancel_check())

    def run(self):
        if self._is_cancelled():
            return

        clean_url = self.url.strip()
        if clean_url.lower().startswith("dl:"):
            clean_url = clean_url[3:].strip()
        try:
            info = run_ytdlp_json(
                ["--flat-playlist", clean_url],
                cancel_check=self.cancel_check,
                settings=self.settings,
            )
            if self._is_cancelled():
                return

            video_title = info.get('title', clean_url)
            video_id = info.get('id')
            duration = info.get('duration')
            self.callback(self.index, video_id, video_title, clean_url, duration)
        except Exception as e:
            # Cancellation is expected during batch inspection. Do not report it
            # as a failed URL or invoke a callback after the parent was cancelled.
            if self._is_cancelled():
                return
            logger.warning(f"Error inspecting url {clean_url}: {e}")
            self.callback(self.index, None, clean_url, clean_url, None)

class InspectWorker(QThread):
    result_signal = pyqtSignal(str, int, bytes, list, dict, dict)
    playlist_signal = pyqtSignal(str, bytes, list)
    thumbnail_signal = pyqtSignal(bytes)
    error_signal = pyqtSignal(str)

    def __init__(self, url, *, settings: SettingsProvider):
        super().__init__()
        self.settings = settings
        self.url = url
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    @staticmethod
    def format_size(bytes_size):
        if not bytes_size:
            return "(Size Unknown)"
        return format_bytes(bytes_size)

    @staticmethod
    def get_video_label(h):
        return get_video_resolution_label(h)

    def calc_audio_size(self, bitrate_kbps, duration_sec):
        if not duration_sec:
            return "(Size Unknown)"
        mb = (bitrate_kbps * duration_sec) / 8000
        return f"{mb:.1f} MB"

    def run(self):
        if self._is_cancelled:
            return

        show_thumbnails = self.settings.get("show_thumbnails", True)

        if isinstance(self.url, list):
            title = tr("packages_title")
            total = len(self.url)
            if total == 0:
                self.playlist_signal.emit(title, b'', [])
                return
            results = [None] * total
            completed = 0
            mutex = QMutex()

            def on_inspect_complete(index, video_id, video_title, clean_url, duration=None):
                nonlocal completed
                if self._is_cancelled:
                    return
                with QMutexLocker(mutex):
                    if self._is_cancelled:
                        return
                    results[index] = {
                        'id': video_id,
                        'title': video_title,
                        'url': clean_url,
                        'duration': duration
                    }
                    completed += 1
                    should_emit = completed == total
                if should_emit and not self._is_cancelled:
                    self.playlist_signal.emit(title, b'', [r for r in results if r is not None])

            pool = QThreadPool()
            pool.setMaxThreadCount(8)
            cancel_check = lambda: self._is_cancelled
            for i, item_url in enumerate(self.url):
                runnable = SingleInspectRunnable(
                    i, item_url, on_inspect_complete, cancel_check=cancel_check,
                    settings=self.settings,
                )
                pool.start(runnable)
            pool.waitForDone()
            return

        limit = self.settings.get("mix_playlist_limit", 50)
        is_auto_playlist = False
        if isinstance(self.url, str):
            url_upper = self.url.upper()
            if "LIST=RD" in url_upper or "LIST=UL" in url_upper or "LIST=LL" in url_upper or "LIST=LM" in url_upper or "LIST=WL" in url_upper:
                is_auto_playlist = True

        extra_args = ["--flat-playlist", "--lazy-playlist"]
        if is_auto_playlist and limit > 0:
            extra_args += ["--playlist-end", str(limit)]
        extra_args.append(self.url)

        if self._is_cancelled:
            return

        subtitles_dict = {}
        try:
            stream_state = {
                "first_info": None,
                "is_playlist": False,
                "title": None,
                "playlist_id": None,
                "uploader": "",
                "thumbnail_url": None,
                "entries": [],
            }
            bad_titles = {"[private video]", "[deleted video]", "[unavailable video]"}

            def update_playlist_metadata(item):
                if not stream_state["title"]:
                    stream_state["title"] = (
                        item.get("playlist_title")
                        or item.get("playlist")
                        or item.get("playlist_id")
                    )
                if not stream_state["playlist_id"]:
                    stream_state["playlist_id"] = item.get("playlist_id")
                if not stream_state["uploader"]:
                    stream_state["uploader"] = (
                        item.get("playlist_uploader")
                        or item.get("playlist_channel")
                        or item.get("uploader")
                        or item.get("channel")
                        or ""
                    )
                if not stream_state["thumbnail_url"]:
                    # Flat per-video JSON does not guarantee a playlist cover.
                    # Prefer it when supplied, otherwise use the first video thumb.
                    stream_state["thumbnail_url"] = (
                        item.get("playlist_thumbnail") or item.get("thumbnail")
                    )

            def append_playlist_entry(item):
                video_title = item.get("title") or ""
                if not isinstance(video_title, str) or not video_title:
                    return
                if video_title.lower() in bad_titles:
                    return
                if item.get("is_live") is True or str(item.get("live_status", "")).lower() in (
                    "is_live", "is_upcoming"
                ):
                    return

                stream_state["entries"].append({
                    "id": item.get("id"),
                    "title": video_title,
                    "url": item.get("url") or f"https://www.youtube.com/watch?v={item.get('id')}",
                    "thumbnail": item.get("thumbnail"),
                    "duration": item.get("duration"),
                    "view_count": item.get("view_count"),
                    "upload_date": item.get("upload_date") or item.get("release_date"),
                    "uploader": item.get("uploader") or item.get("channel") or stream_state["uploader"],
                })

            def looks_like_playlist_entry(item):
                return bool(
                    item.get("playlist_title")
                    or item.get("playlist")
                    or item.get("playlist_id")
                    or item.get("playlist_index") is not None
                )

            def collect_json_item(item):
                if stream_state["is_playlist"]:
                    update_playlist_metadata(item)
                    append_playlist_entry(item)
                    return

                first_info = stream_state["first_info"]
                if first_info is None:
                    if looks_like_playlist_entry(item):
                        stream_state["is_playlist"] = True
                        update_playlist_metadata(item)
                        append_playlist_entry(item)
                    else:
                        # Keep only one full record until we know whether this
                        # URL resolves to a single video or a multi-entry list.
                        stream_state["first_info"] = item
                    return

                # A second JSON record means yt-dlp resolved a playlist even if
                # this extractor omitted the optional playlist context fields.
                stream_state["is_playlist"] = True
                stream_state["first_info"] = None
                update_playlist_metadata(first_info)
                append_playlist_entry(first_info)
                update_playlist_metadata(item)
                append_playlist_entry(item)

            run_ytdlp_json_stream(
                extra_args,
                collect_json_item,
                cancel_check=lambda: self._is_cancelled,
                settings=self.settings,
            )
            if self._is_cancelled:
                return

            def emit_playlist(title, thumbnail_url, entries):
                self.playlist_signal.emit(title, b"", entries)
                if thumbnail_url and show_thumbnails and not self._is_cancelled:
                    try:
                        req = urllib.request.Request(
                            thumbnail_url,
                            headers={"User-Agent": "Mozilla/5.0"},
                        )
                        image_data = urllib.request.urlopen(req, timeout=5).read()
                        if image_data:
                            self.thumbnail_signal.emit(image_data)
                    except Exception as err:
                        logger.error(f"Failed to download playlist thumbnail: {err}")

            if stream_state["is_playlist"]:
                title = (
                    stream_state["title"]
                    or stream_state["playlist_id"]
                    or "Unknown Playlist"
                )
                emit_playlist(title, stream_state["thumbnail_url"], stream_state["entries"])
                return

            info = stream_state["first_info"]
            if info is None:
                # Empty playlists produce no --dump-json records. Preserve the
                # previous empty-playlist behavior with a small single-JSON fallback.
                info = run_ytdlp_json(
                    extra_args,
                    cancel_check=lambda: self._is_cancelled,
                    settings=self.settings,
                )
                if self._is_cancelled:
                    return
                if "entries" in info:
                    title = info.get("title", "Unknown Playlist")
                    playlist_uploader = info.get("uploader") or info.get("channel") or ""
                    entries = []
                    for entry in info.get("entries", []):
                        if not entry:
                            continue
                        video_title = entry.get("title", "")
                        if not isinstance(video_title, str) or not video_title:
                            continue
                        if video_title.lower() in bad_titles:
                            continue
                        if entry.get("is_live") is True or str(entry.get("live_status", "")).lower() in (
                            "is_live", "is_upcoming"
                        ):
                            continue
                        entries.append({
                            "id": entry.get("id"),
                            "title": video_title,
                            "url": entry.get("url") or f"https://www.youtube.com/watch?v={entry.get('id')}",
                            "thumbnail": entry.get("thumbnail"),
                            "duration": entry.get("duration"),
                            "view_count": entry.get("view_count"),
                            "upload_date": entry.get("upload_date") or entry.get("release_date"),
                            "uploader": entry.get("uploader") or entry.get("channel") or playlist_uploader,
                        })
                    emit_playlist(title, info.get("thumbnail"), entries)
                    return

            if info.get('is_live') or str(info.get('live_status', '')).lower() in ('is_live', 'is_upcoming'):
                raise Exception(tr("err_live_stream_not_supported"))

            thumbnail_url = info.get('thumbnail')
            title = info.get('title', 'Unknown Title')
            duration = info.get('duration', 0)
            formats = info.get('formats', [])
            video_formats = {}
            for f in formats:
                size = f.get('filesize') or f.get('filesize_approx') or 0
                h = f.get('height')
                if f.get('vcodec') != 'none' and h and h >= 144:
                    if h not in video_formats or size > video_formats[h]:
                        video_formats[h] = size
            format_list = []
            for h in sorted(video_formats.keys(), reverse=True):
                size_str = self.format_size(video_formats[h])
                label = self.get_video_label(h)
                display_text = f"{h}p - {label} - {size_str}"
                format_code = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
                format_list.append({'type': 'video', 'label': display_text, 'format_code': format_code})
            if video_formats:
                format_list.append({'type': 'separator'})

            audio_formats = {}
            for f in formats:
                if f.get('vcodec') == 'none' and f.get('acodec') != 'none':
                    abr = f.get('abr') or 0
                    ext = f.get('ext') or ''
                    abr_int = int(round(abr)) if abr > 0 else 0
                    if abr_int > 0:
                        key = (ext, abr_int)
                        size = f.get('filesize') or f.get('filesize_approx') or 0
                        if key not in audio_formats or size > audio_formats[key]['size']:
                            audio_formats[key] = {
                                'format_id': f.get('format_id'),
                                'ext': ext,
                                'abr': abr_int,
                                'size': size
                            }
            sorted_audio = sorted(audio_formats.values(), key=lambda x: x['abr'], reverse=True)
            for f_info in sorted_audio:
                abr = f_info['abr']
                ext = f_info['ext'].upper()
                size_str = self.format_size(f_info['size'])
                display_text = f"{ext} ({abr}kbps) - {size_str}"
                format_code = f"audio:{f_info['format_id']}:{f_info['ext']}:{abr}"
                format_list.append({'type': 'audio', 'label': display_text, 'format_code': format_code})

            subs = info.get('subtitles')
            if isinstance(subs, dict):
                for lang in subs.keys():
                    subtitles_dict[lang] = {'type': 'Manual', 'code': lang}
            auto_subs = info.get('automatic_captions')
            if isinstance(auto_subs, dict):
                for lang in auto_subs.keys():
                    if lang not in subtitles_dict:
                        subtitles_dict[lang] = {'type': 'Auto', 'code': lang}

            extra_info = {
                'uploader': info.get('uploader') or info.get('channel') or '',
                'view_count': info.get('view_count'),
                'upload_date': info.get('upload_date') or info.get('release_date') or '',
                'thumbnail_url': thumbnail_url
            }
            self.result_signal.emit(title, duration, b'', format_list, subtitles_dict, extra_info)
            if thumbnail_url and show_thumbnails and not self._is_cancelled:
                try:
                    req = urllib.request.Request(thumbnail_url, headers={'User-Agent': 'Mozilla/5.0'})
                    image_data = urllib.request.urlopen(req, timeout=5).read()
                    if image_data:
                        self.thumbnail_signal.emit(image_data)
                except Exception as e:
                    logger.error(f"Failed to download video thumbnail: {e}")
        except Exception as e:
            if self._is_cancelled:
                return
            import traceback
            traceback.print_exc()
            self.error_signal.emit(tr("status_error_prefix") + str(e))