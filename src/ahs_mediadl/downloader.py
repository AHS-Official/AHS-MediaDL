"""yt-dlp & ffmpeg download engine, metadata probing, and queue manager."""

from __future__ import annotations

import importlib.util
import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import yt_dlp

from .config import AppSettings
from .history import HistoryStore
from .lyrics import process_audio_lyrics
from .models import (
    DownloadItem,
    DownloadOptions,
    DownloadStatus,
    FormatOption,
    MediaInfo,
    PlaylistEntry,
    PresetType,
    SubtitleOption,
    format_speed,
    utc_now_iso,
)
from .subtitles import extract_available_subtitles, resolve_subtitles
from .thumbnails import download_thumbnail, find_cached_thumbnail

PROGRESS_PREFIX = "__PROGRESS__"
POSTPROCESS_PREFIX = "__POSTPROCESS__"
FILEPATH_PREFIX = "__FILEPATH__"


def check_dependencies() -> List[str]:
    """Return list of missing external CLI binaries."""
    missing = []
    for binary in ("yt-dlp", "ffmpeg"):
        if shutil.which(binary) is None:
            missing.append(binary)
    return missing


def is_valid_url(url: str) -> bool:
    candidate = (url or "").strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return False
    parsed = urlparse(candidate)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _is_youtube_host(netloc: str) -> bool:
    host = (netloc or "").lower().split(":")[0]
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def is_youtube_mix_url(url: str) -> bool:
    """Return True when URL points to an auto-generated endless YouTube Mix (list=RD...)."""
    parsed = urlparse((url or "").strip())
    if not _is_youtube_host(parsed.netloc):
        return False
    qs = parse_qs(parsed.query)
    for list_id in qs.get("list") or []:
        if list_id.upper().startswith("RD"):
            return True
    return False


def is_video_in_playlist_url(url: str) -> bool:
    """Return True when URL targets a specific video inside a playlist (e.g. watch?v=...&list=...)."""
    parsed = urlparse((url or "").strip())
    qs = parse_qs(parsed.query)
    if not qs.get("list"):
        return False
    path = parsed.path.rstrip("/")
    if path.endswith("/playlist"):
        return False
    if qs.get("v"):
        return True
    if _is_youtube_host(parsed.netloc):
        host = parsed.netloc.lower().split(":")[0]
        if host == "youtu.be" and bool(path.strip("/")):
            return True
        if "/shorts/" in parsed.path or "/live/" in parsed.path:
            return True
    return False


def strip_playlist_from_url(url: str) -> str:
    """Remove playlist query parameters so only the single video URL remains."""
    parsed = urlparse((url or "").strip())
    qs = parse_qs(parsed.query, keep_blank_values=True)
    for key in ("list", "index", "start_radio"):
        qs.pop(key, None)
    new_query = urlencode(qs, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def _safe_int(val: str) -> Optional[int]:
    if not val or val in ("NA", "None", "null"):
        return None
    try:
        return int(float(val))
    except ValueError:
        return None


def _safe_float(val: str) -> Optional[float]:
    if not val or val in ("NA", "None", "null"):
        return None
    try:
        return float(val)
    except ValueError:
        return None


@dataclass
class ParsedProgress:
    kind: str  # "progress" | "postprocess" | "filepath"
    status: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed: str = ""
    eta: str = ""
    postprocessor: str = ""
    filepath: str = ""


def parse_ytdlp_line(line: str) -> Optional[ParsedProgress]:
    """Parse structured yt-dlp stdout lines."""
    clean = line.strip()
    if clean.startswith(PROGRESS_PREFIX):
        payload = clean[len(PROGRESS_PREFIX) :]
        parts = payload.split("|")
        if len(parts) < 6:
            return None
        status, dl_s, total_s, est_s, speed_s, eta_s = parts[:6]
        dl_bytes = _safe_int(dl_s) or 0
        total_bytes = _safe_int(total_s) or _safe_int(est_s) or 0
        speed_bps = _safe_float(speed_s)
        eta_sec = _safe_int(eta_s)
        eta_str = ""
        if eta_sec is not None and eta_sec >= 0:
            m, s = divmod(eta_sec, 60)
            h, m = divmod(m, 60)
            eta_str = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
        return ParsedProgress(
            kind="progress",
            status=status,
            downloaded_bytes=dl_bytes,
            total_bytes=total_bytes,
            speed=format_speed(speed_bps),
            eta=eta_str,
        )

    if clean.startswith(POSTPROCESS_PREFIX):
        payload = clean[len(POSTPROCESS_PREFIX) :]
        parts = payload.split("|")
        return ParsedProgress(
            kind="postprocess",
            status=parts[0] if parts else "",
            postprocessor=parts[1] if len(parts) > 1 else "",
        )

    if clean.startswith(FILEPATH_PREFIX):
        return ParsedProgress(
            kind="filepath",
            filepath=clean[len(FILEPATH_PREFIX) :].strip(),
        )

    return None


def _detect_js_runtime() -> Optional[str]:
    """Return a non-default JS runtime ('node'/'bun'/'quickjs') when deno is unavailable."""
    if shutil.which("deno"):
        return None
    for binary, runtime_name in (("node", "node"), ("bun", "bun"), ("qjs", "quickjs")):
        if shutil.which(binary):
            return runtime_name
    return None


def _needs_remote_ejs(runtime_name: Optional[str]) -> bool:
    """Return True when Node/QuickJS needs remote EJS solver scripts from yt-dlp."""
    if runtime_name not in ("node", "quickjs"):
        return False
    return importlib.util.find_spec("yt_dlp_ejs") is None


def _base_ydl_opts(settings: AppSettings) -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": False,
    }
    runtime = _detect_js_runtime()
    if runtime:
        opts["js_runtimes"] = {runtime: {}}
        if _needs_remote_ejs(runtime):
            opts["remote_components"] = ["ejs:github"]
    if settings.cookies_browser and settings.cookies_browser != "none":
        opts["cookiesfrombrowser"] = (settings.cookies_browser,)
    if settings.proxy.strip():
        opts["proxy"] = settings.proxy.strip()
    return opts


_UNAVAILABLE_ENTRY_TITLES = frozenset(
    {
        "[deleted video]",
        "[private video]",
        "[unavailable video]",
        "deleted video",
        "private video",
        "unavailable video",
    }
)


def _is_unavailable_playlist_entry(entry: Dict[str, Any]) -> bool:
    """Return True for deleted, private, or broken flat playlist entries."""
    title = str(entry.get("title") or "").strip()
    if title.lower() in _UNAVAILABLE_ENTRY_TITLES:
        return True
    avail = str(entry.get("availability") or "").lower()
    if avail in ("private", "needs_auth", "unavailable") and not entry.get("duration"):
        return True
    if not title and not entry.get("duration") and not (entry.get("uploader") or entry.get("channel")):
        return True
    return False


def probe_media_info(
    url: str,
    settings: AppSettings,
    flat_playlist: bool = True,
) -> MediaInfo:
    """Fetch video or playlist metadata using yt-dlp Python API."""
    opts = _base_ydl_opts(settings)
    if flat_playlist:
        opts["extract_flat"] = "in_playlist"
        opts["ignoreerrors"] = True
    if is_youtube_mix_url(url):
        opts["playlistend"] = settings.effective_mix_limit()

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("Empty metadata returned by yt-dlp")

    if info.get("_type") == "playlist" or "entries" in info:
        raw_entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
        entries: List[PlaylistEntry] = []
        for entry in raw_entries:
            if _is_unavailable_playlist_entry(entry):
                continue
            entry_url = entry.get("webpage_url") or entry.get("url") or ""
            if entry_url and not entry_url.startswith(("http://", "https://")):
                # Fallback for YouTube flat IDs
                if entry.get("ie_key", "").lower().startswith("youtube") or len(entry_url) == 11:
                    entry_url = f"https://www.youtube.com/watch?v={entry_url}"
            if not entry_url:
                continue
            idx = len(entries) + 1
            thumbs = entry.get("thumbnails") or []
            thumb_url = entry.get("thumbnail") or (thumbs[-1].get("url") if thumbs else "")
            entries.append(
                PlaylistEntry(
                    index=idx,
                    url=entry_url,
                    title=entry.get("title") or f"Item #{idx}",
                    duration=entry.get("duration"),
                    uploader=entry.get("uploader") or entry.get("channel") or "",
                    thumbnail=thumb_url or "",
                    selected=True,
                )
            )
        playlist_thumb = _extract_thumbnail_url(info) or (entries[0].thumbnail if entries else "")
        return MediaInfo(
            url=url,
            title=info.get("title") or "Playlist",
            uploader=info.get("uploader") or info.get("channel") or "",
            thumbnail=playlist_thumb,
            is_playlist=True,
            playlist_title=info.get("title") or "Playlist",
            entries=entries,
        )

    formats: List[FormatOption] = []
    for fmt in info.get("formats") or []:
        fmt_id = str(fmt.get("format_id") or "")
        if not fmt_id:
            continue
        vcodec = fmt.get("vcodec") or "none"
        acodec = fmt.get("acodec") or "none"
        if vcodec == "none" and acodec == "none":
            continue
        formats.append(
            FormatOption(
                format_id=fmt_id,
                ext=str(fmt.get("ext") or ""),
                resolution=str(fmt.get("resolution") or ""),
                fps=fmt.get("fps"),
                vcodec=str(vcodec),
                acodec=str(acodec),
                filesize=fmt.get("filesize") or fmt.get("filesize_approx"),
                tbr=fmt.get("tbr"),
                format_note=str(fmt.get("format_note") or ""),
                width=fmt.get("width"),
                height=fmt.get("height"),
            )
        )

    formats.sort(
        key=lambda f: (
            1 if f.has_video else 0,
            f.height or 0,
            f.fps or 0,
            f.tbr or 0,
        ),
        reverse=True,
    )

    subtitles = extract_available_subtitles(info)

    return MediaInfo(
        url=info.get("webpage_url") or url,
        title=info.get("title") or url,
        uploader=info.get("uploader") or info.get("channel") or "",
        duration=info.get("duration"),
        thumbnail=_extract_thumbnail_url(info),
        is_playlist=False,
        formats=formats,
        subtitles=subtitles,
    )


def _extract_thumbnail_url(info: Dict[str, Any]) -> str:
    thumb = info.get("thumbnail")
    if thumb:
        return str(thumb)
    thumbs = info.get("thumbnails") or []
    for entry in reversed(thumbs):
        if isinstance(entry, dict) and entry.get("url"):
            return str(entry["url"])
    return ""


_VIDEO_HEIGHT_PRESETS: Dict[PresetType, int] = {
    PresetType.VIDEO_1080P: 1080,
    PresetType.VIDEO_720P: 720,
    PresetType.VIDEO_480P: 480,
    PresetType.VIDEO_360P: 360,
    PresetType.VIDEO_240P: 240,
    PresetType.VIDEO_144P: 144,
}


def is_audio_download(opts: DownloadOptions, settings: AppSettings) -> bool:
    """Return True when the download targets an audio-only output."""
    container = opts.container or settings.default_container or "mp4"
    return (
        opts.preset.is_audio
        or opts.audio_only
        or (opts.preset == PresetType.CUSTOM and container in ("mp3", "m4a", "opus"))
    )


def should_embed_audio_lyrics(opts: DownloadOptions, settings: AppSettings) -> bool:
    """Return True when audio downloads should embed lyrics directly into the audio file."""
    if opts.embed_audio_lyrics is not None:
        return opts.embed_audio_lyrics
    return settings.embed_audio_lyrics


def build_ytdlp_command(item: DownloadItem, settings: AppSettings) -> List[str]:
    """Construct yt-dlp CLI arguments for an item."""
    opts = item.options
    preset = opts.preset
    container = opts.container or settings.default_container or "mp4"
    is_audio = is_audio_download(opts, settings)
    out_dir = opts.output_dir.strip() or str(settings.effective_output_dir(is_audio=is_audio))
    os.makedirs(out_dir, exist_ok=True)
    output_template = settings.filename_template
    if opts.playlist_index is not None and opts.playlist_index > 0:
        width = max(2, opts.playlist_index_width)
        output_template = f"{opts.playlist_index:0{width}d} - {output_template}"

    cmd: List[str] = [
        "yt-dlp",
        "--no-simulate",
        "--newline",
        "--progress",
        "--continue",
        "--no-playlist",
        "--progress-template",
        f"download:{PROGRESS_PREFIX}%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s",
        "--progress-template",
        f"postprocess:{POSTPROCESS_PREFIX}%(progress.status)s|%(progress.postprocessor)s",
        "--print",
        f"after_move:{FILEPATH_PREFIX}%(filepath)s",
        "-P",
        out_dir,
        "-o",
        output_template,
        "-N",
        str(settings.concurrent_fragments),
        "--socket-timeout",
        "30",
        "--retries",
        "3",
        "--fragment-retries",
        "5",
    ]

    runtime = _detect_js_runtime()
    custom_args_text = settings.custom_ytdlp_args or ""
    if runtime and "--js-runtimes" not in custom_args_text and "--no-js-runtimes" not in custom_args_text:
        cmd.extend(["--js-runtimes", runtime])
        if _needs_remote_ejs(runtime) and "--remote-components" not in custom_args_text:
            cmd.extend(["--remote-components", "ejs:github"])

    audio_fmt_selector = "ba/b[height<=480]/b"
    if preset == PresetType.BEST_VIDEO:
        cmd.extend(["-f", "bv*+ba/b"])
        if container in ("mp4", "mkv"):
            cmd.extend(["--merge-output-format", container])
    elif preset in _VIDEO_HEIGHT_PRESETS:
        h = _VIDEO_HEIGHT_PRESETS[preset]
        cmd.extend(["-f", f"bv*[height<={h}]+ba/b[height<={h}]/b"])
        if container in ("mp4", "mkv"):
            cmd.extend(["--merge-output-format", container])
    elif preset == PresetType.BEST_AUDIO:
        if container == "auto":
            cmd.extend(["-f", audio_fmt_selector])
        else:
            audio_fmt = (
                container
                if container in ("mp3", "m4a", "opus")
                else (
                    settings.default_audio_format
                    if settings.default_audio_format in ("mp3", "m4a", "opus")
                    else "mp3"
                )
            )
            cmd.extend(["-f", audio_fmt_selector, "-x", "--audio-format", audio_fmt])
            if audio_fmt == "mp3":
                cmd.extend(["--audio-quality", "0"])
    elif preset == PresetType.AUDIO_MP3:
        cmd.extend(["-f", audio_fmt_selector, "-x", "--audio-format", "mp3", "--audio-quality", "4"])
    elif preset == PresetType.AUDIO_M4A:
        cmd.extend(["-f", audio_fmt_selector, "-x", "--audio-format", "m4a"])
    elif preset == PresetType.AUDIO_OPUS:
        cmd.extend(["-f", audio_fmt_selector, "-x", "--audio-format", "opus"])
    elif preset == PresetType.CUSTOM:
        fmt = opts.custom_format.strip() or "bv*+ba/b"
        if container in ("mp3", "m4a", "opus"):
            cmd.extend(["-f", fmt, "-x", "--audio-format", container])
            if container == "mp3":
                cmd.extend(["--audio-quality", "0"])
        else:
            cmd.extend(["-f", fmt])
            if container in ("mp4", "mkv"):
                cmd.extend(["--merge-output-format", container])

    if opts.embed_thumbnail:
        cmd.extend(["--embed-thumbnail", "--convert-thumbnails", "jpg"])
    if opts.embed_metadata:
        cmd.append("--embed-metadata")
    if opts.subtitles:
        manual_subs = opts.resolved_manual_subs
        auto_subs = opts.resolved_auto_subs

        if manual_subs is None and auto_subs is None:
            if opts.selected_subtitles is not None:
                manual_subs = [s.lang_code for s in opts.selected_subtitles if not s.is_auto]
                auto_subs = [s.lang_code for s in opts.selected_subtitles if s.is_auto]
            else:
                # Safe un-probed fallback: manual only (never blind --write-auto-subs)
                primary = (opts.primary_subtitle_lang or settings.primary_subtitle_lang or "ar").strip()
                secondary = (
                    opts.secondary_subtitle_lang
                    if opts.secondary_subtitle_lang is not None
                    else settings.secondary_subtitle_lang
                )
                langs_list = [primary]
                if secondary and secondary != "none" and secondary != primary:
                    langs_list.append(secondary)
                manual_subs = langs_list
                auto_subs = []

        manual_list = manual_subs or []
        auto_list = auto_subs or []
        selected_codes = [*manual_list, *auto_list]

        if selected_codes:
            if manual_list:
                cmd.append("--write-subs")
            if auto_list:
                cmd.append("--write-auto-subs")
            exact_langs = ",".join(f"^{re.escape(code)}$" for code in selected_codes)
            cmd.extend(["--sub-langs", exact_langs])

            override_fmt = opts.subtitle_format if opts.subtitle_format in ("srt", "vtt", "ass", "lrc") else ""
            if is_audio:
                if should_embed_audio_lyrics(opts, settings):
                    cmd.extend(["--convert-subs", "lrc"])
                else:
                    sub_fmt = override_fmt or (
                        settings.audio_subtitle_format
                        if settings.audio_subtitle_format in ("lrc", "srt", "vtt", "ass")
                        else "lrc"
                    )
                    cmd.extend(["--convert-subs", sub_fmt])
            else:
                should_embed = (
                    opts.embed_subtitles
                    if opts.embed_subtitles is not None
                    else settings.embed_subtitles
                )
                if should_embed:
                    cmd.append("--embed-subs")
                else:
                    sub_fmt = override_fmt or (
                        settings.video_subtitle_format
                        if settings.video_subtitle_format in ("srt", "vtt", "ass", "lrc")
                        else "srt"
                    )
                    cmd.extend(["--convert-subs", sub_fmt])

    if settings.cookies_browser and settings.cookies_browser != "none":
        cmd.extend(["--cookies-from-browser", settings.cookies_browser])
    if settings.speed_limit.strip():
        cmd.extend(["--limit-rate", settings.speed_limit.strip()])
    if settings.proxy.strip():
        cmd.extend(["--proxy", settings.proxy.strip()])
    if settings.custom_ytdlp_args.strip():
        try:
            cmd.extend(shlex.split(settings.custom_ytdlp_args))
        except ValueError:
            pass

    cmd.extend(["--", item.url])
    return cmd


class DownloadManager:
    """Concurrent download queue controller using yt-dlp subprocesses + ffmpeg."""

    def __init__(
        self,
        get_settings: Callable[[], AppSettings],
        history: HistoryStore,
        on_item_updated: Optional[Callable[[DownloadItem], None]] = None,
        on_item_finished: Optional[Callable[[DownloadItem], None]] = None,
        on_queue_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        self._get_settings = get_settings
        self._history = history
        self._on_item_updated = on_item_updated
        self._on_item_finished = on_item_finished
        self._on_queue_changed = on_queue_changed

        self._lock = threading.Lock()
        self._items: List[DownloadItem] = []
        self._items_by_id: Dict[str, DownloadItem] = {}
        self._processes: Dict[str, subprocess.Popen[str]] = {}
        self._intended_action: Dict[str, str] = {}  # "pause" | "cancel"
        self._probe_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="probe")
        self._shutting_down = False

    def list_items(self) -> List[DownloadItem]:
        with self._lock:
            return list(self._items)

    def get_item(self, item_id: str) -> Optional[DownloadItem]:
        with self._lock:
            return self._items_by_id.get(item_id)

    def stats(self) -> tuple[int, int, int]:
        with self._lock:
            active = sum(1 for i in self._items if i.status.is_active)
            queued = sum(1 for i in self._items if i.status == DownloadStatus.QUEUED)
            completed = sum(1 for i in self._items if i.status == DownloadStatus.COMPLETED)
            return active, queued, completed

    def _build_download_item(
        self,
        url: str,
        options: Optional[DownloadOptions],
        title: str,
        uploader: str,
        thumbnail_url: str,
        thumbnail_path: str,
        settings: AppSettings,
    ) -> DownloadItem:
        if options is None:
            options = DownloadOptions(
                preset=PresetType(settings.default_preset),
                container=settings.default_container,
                subtitles=settings.default_subtitles,
                subtitle_langs=settings.subtitle_langs,
                embed_thumbnail=settings.embed_thumbnail,
                embed_metadata=settings.embed_metadata,
            )
        clean_thumb_url = thumbnail_url.strip()
        resolved_thumb_path = thumbnail_path.strip()
        if resolved_thumb_path and not os.path.isfile(resolved_thumb_path):
            resolved_thumb_path = ""
        if not resolved_thumb_path and clean_thumb_url:
            resolved_thumb_path = find_cached_thumbnail(clean_thumb_url)

        return DownloadItem(
            url=url.strip(),
            options=options,
            title=title.strip() or url.strip(),
            uploader=uploader.strip(),
            thumbnail_url=clean_thumb_url,
            thumbnail_path=resolved_thumb_path,
            status=DownloadStatus.QUEUED,
        )

    def enqueue(
        self,
        url: str,
        options: Optional[DownloadOptions] = None,
        title: str = "",
        uploader: str = "",
        thumbnail_url: str = "",
        thumbnail_path: str = "",
        fetch_title: bool = True,
    ) -> DownloadItem:
        settings = self._get_settings()
        item = self._build_download_item(
            url=url,
            options=options,
            title=title,
            uploader=uploader,
            thumbnail_url=thumbnail_url,
            thumbnail_path=thumbnail_path,
            settings=settings,
        )
        with self._lock:
            self._items.append(item)
            self._items_by_id[item.id] = item
        self._notify_queue_changed()
        if fetch_title and not title.strip():
            self._probe_pool.submit(self._enrich_title_bg, item.id)
        elif item.thumbnail_url and not item.thumbnail_path:
            self._probe_pool.submit(self._fetch_thumbnail_bg, item.id)
        self._schedule()
        return item

    def enqueue_batch(self, entries: Sequence[dict[str, Any]]) -> List[DownloadItem]:
        """Enqueue multiple items at once with a single UI rebuild and schedule pass."""
        settings = self._get_settings()
        created: List[DownloadItem] = []
        for entry in entries:
            item = self._build_download_item(
                url=str(entry.get("url") or ""),
                options=entry.get("options"),
                title=str(entry.get("title") or ""),
                uploader=str(entry.get("uploader") or ""),
                thumbnail_url=str(entry.get("thumbnail_url") or ""),
                thumbnail_path=str(entry.get("thumbnail_path") or ""),
                settings=settings,
            )
            created.append(item)
        if not created:
            return []
        with self._lock:
            for item in created:
                self._items.append(item)
                self._items_by_id[item.id] = item
        self._notify_queue_changed()
        for item in created:
            if item.thumbnail_url and not item.thumbnail_path:
                self._probe_pool.submit(self._fetch_thumbnail_bg, item.id)
        self._schedule()
        return created

    def _save_thumbnail_for_item(self, item_id: str, thumb_url: str, proxy: str) -> None:
        local_path = download_thumbnail(thumb_url, proxy=proxy)
        if not local_path:
            return
        item = self.get_item(item_id)
        if not item:
            return
        should_update_history = False
        with self._lock:
            item.thumbnail_path = local_path
            should_update_history = item.status.is_terminal
        if should_update_history:
            self._history.record_item(item)
        self._notify_item_updated(item)

    def _fetch_thumbnail_bg(self, item_id: str) -> None:
        item = self.get_item(item_id)
        if not item or not item.thumbnail_url:
            return
        self._save_thumbnail_for_item(item_id, item.thumbnail_url, self._get_settings().proxy)

    def _enrich_title_bg(self, item_id: str) -> None:
        item = self.get_item(item_id)
        if not item:
            return
        try:
            settings = self._get_settings()
            opts = _base_ydl_opts(settings)
            opts["noplaylist"] = True
            opts["extract_flat"] = True
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(item.url, download=False)
            if not info:
                return
            thumb_url = _extract_thumbnail_url(info)
            changed = False
            with self._lock:
                if info.get("title") and item.title == item.url:
                    item.title = str(info["title"])
                    changed = True
                if not item.uploader:
                    uploader = str(info.get("uploader") or info.get("channel") or "")
                    if uploader:
                        item.uploader = uploader
                        changed = True
                if thumb_url and not item.thumbnail_url:
                    item.thumbnail_url = thumb_url
                    cached = find_cached_thumbnail(thumb_url)
                    if cached:
                        item.thumbnail_path = cached
                    changed = True
            if changed:
                self._notify_item_updated(item)
            if item.thumbnail_url and not item.thumbnail_path:
                self._save_thumbnail_for_item(item_id, item.thumbnail_url, settings.proxy)
        except Exception:
            pass

    def pause_item(self, item_id: str) -> None:
        proc: Optional[subprocess.Popen[str]] = None
        item = self.get_item(item_id)
        if not item:
            return
        with self._lock:
            if item.status == DownloadStatus.QUEUED:
                item.status = DownloadStatus.PAUSED
                item.speed = ""
                item.eta = ""
                self._notify_item_updated(item)
                self._notify_queue_changed()
                return
            if item.status.is_active:
                self._intended_action[item_id] = "pause"
                proc = self._processes.get(item_id)
        if proc is not None:
            self._terminate_process_group(proc)

    def resume_item(self, item_id: str) -> None:
        item = self.get_item(item_id)
        if not item:
            return
        with self._lock:
            if item.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED, DownloadStatus.CANCELLED):
                item.status = DownloadStatus.QUEUED
                item.error_message = ""
                item.speed = ""
                item.eta = ""
                self._intended_action.pop(item_id, None)
        self._notify_item_updated(item)
        self._notify_queue_changed()
        self._schedule()

    def cancel_item(self, item_id: str) -> None:
        proc: Optional[subprocess.Popen[str]] = None
        item = self.get_item(item_id)
        if not item:
            return
        with self._lock:
            if item.status in (DownloadStatus.QUEUED, DownloadStatus.PAUSED):
                item.status = DownloadStatus.CANCELLED
                item.completed_at = utc_now_iso()
                item.speed = ""
                item.eta = ""
                self._history.record_item(item)
                self._notify_item_updated(item)
                self._notify_queue_changed()
                return
            if item.status.is_active:
                self._intended_action[item_id] = "cancel"
                proc = self._processes.get(item_id)
        if proc is not None:
            self._terminate_process_group(proc)

    def remove_item(self, item_id: str) -> None:
        with self._lock:
            item = self._items_by_id.get(item_id)
            if not item or item.status.is_active:
                return
            self._items = [i for i in self._items if i.id != item_id]
            self._items_by_id.pop(item_id, None)
        self._notify_queue_changed()

    def clear_completed(self) -> None:
        with self._lock:
            keep = [i for i in self._items if not i.status.is_terminal]
            self._items = keep
            self._items_by_id = {i.id: i for i in keep}
        self._notify_queue_changed()

    def pause_all(self) -> None:
        for item in self.list_items():
            if item.status == DownloadStatus.QUEUED or item.status.is_active:
                self.pause_item(item.id)

    def resume_all(self) -> None:
        for item in self.list_items():
            if item.status == DownloadStatus.PAUSED:
                self.resume_item(item.id)

    def shutdown(self) -> None:
        self._shutting_down = True
        with self._lock:
            procs = list(self._processes.values())
            for item_id in list(self._processes.keys()):
                self._intended_action[item_id] = "pause"
        for proc in procs:
            self._terminate_process_group(proc)
        self._probe_pool.shutdown(wait=False)

    def _terminate_process_group(self, proc: subprocess.Popen[str]) -> None:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            return
        except Exception:
            try:
                proc.terminate()
            except Exception:
                return

    def _schedule(self) -> None:
        if self._shutting_down:
            return
        settings = self._get_settings()
        to_start: List[DownloadItem] = []
        with self._lock:
            active_count = sum(1 for i in self._items if i.status.is_active)
            slots = max(0, settings.max_concurrent_downloads - active_count)
            if slots > 0:
                # Start oldest queued items first (top-to-bottom queue order)
                queued = [i for i in self._items if i.status == DownloadStatus.QUEUED]
                for item in queued[:slots]:
                    item.status = DownloadStatus.FETCHING
                    if item.downloaded_bytes == 0:
                        item.progress = 0.0
                        item.total_bytes = 0
                    item.speed = ""
                    item.eta = ""
                    item.error_message = ""
                    to_start.append(item)
        for item in to_start:
            self._notify_item_updated(item)
            t = threading.Thread(target=self._run_download, args=(item.id,), daemon=True)
            t.start()
        if to_start:
            self._notify_queue_changed()

    def _prepare_subtitles_for_item(self, item: DownloadItem, settings: AppSettings) -> None:
        opts = item.options
        if not opts.subtitles:
            return
        if opts.resolved_manual_subs is not None or opts.resolved_auto_subs is not None:
            return
        if opts.selected_subtitles is not None:
            opts.resolved_manual_subs = [s.lang_code for s in opts.selected_subtitles if not s.is_auto]
            opts.resolved_auto_subs = [s.lang_code for s in opts.selected_subtitles if s.is_auto]
            return

        primary = opts.primary_subtitle_lang or settings.primary_subtitle_lang
        secondary = (
            opts.secondary_subtitle_lang
            if opts.secondary_subtitle_lang is not None
            else settings.secondary_subtitle_lang
        )
        download_both = (
            opts.subtitle_download_both
            if opts.subtitle_download_both is not None
            else settings.subtitle_download_both
        )
        allow_any = (
            opts.subtitle_allow_any
            if opts.subtitle_allow_any is not None
            else settings.subtitle_allow_any
        )

        try:
            ydl_opts = _base_ydl_opts(settings)
            ydl_opts["noplaylist"] = True
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(item.url, download=False)
            if info:
                available = extract_available_subtitles(info)
                resolved = resolve_subtitles(
                    available,
                    primary=primary,
                    secondary=secondary,
                    download_both=download_both,
                    allow_any=allow_any,
                )
                opts.resolved_manual_subs = resolved.manual_langs
                opts.resolved_auto_subs = resolved.auto_langs

                # Opportunistically populate title/thumbnail if still missing
                thumb_url = _extract_thumbnail_url(info)
                changed = False
                with self._lock:
                    if info.get("title") and item.title == item.url:
                        item.title = str(info["title"])
                        changed = True
                    if not item.uploader:
                        uploader = str(info.get("uploader") or info.get("channel") or "")
                        if uploader:
                            item.uploader = uploader
                            changed = True
                    if thumb_url and not item.thumbnail_url:
                        item.thumbnail_url = thumb_url
                        cached = find_cached_thumbnail(thumb_url)
                        if cached:
                            item.thumbnail_path = cached
                        changed = True
                if changed:
                    self._notify_item_updated(item)
                if item.thumbnail_url and not item.thumbnail_path:
                    self._probe_pool.submit(self._fetch_thumbnail_bg, item.id)
                return
        except Exception:
            pass

        # Safe fallback if probing failed: manual primary/secondary only
        fallback = [primary]
        if secondary and secondary != "none" and secondary != primary:
            fallback.append(secondary)
        opts.resolved_manual_subs = fallback
        opts.resolved_auto_subs = []

    def _run_download(self, item_id: str) -> None:
        item = self.get_item(item_id)
        if not item:
            return
        settings = self._get_settings()
        self._prepare_subtitles_for_item(item, settings)
        cmd = build_ytdlp_command(item, settings)
        last_error_lines: List[str] = []
        recent_lines: deque[str] = deque(maxlen=5)
        detected_filepath = ""
        stream_finished = False

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
        except Exception as exc:
            with self._lock:
                item.status = DownloadStatus.FAILED
                item.error_message = str(exc)
                item.completed_at = utc_now_iso()
            self._history.record_item(item)
            self._notify_item_updated(item)
            self._notify_item_finished(item)
            self._notify_queue_changed()
            self._schedule()
            return

        with self._lock:
            self._processes[item_id] = proc

        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                parsed = parse_ytdlp_line(raw_line)
                if parsed is None:
                    stripped = raw_line.strip()
                    if stripped:
                        recent_lines.append(stripped)
                        if "ERROR:" in stripped or "error:" in stripped.lower():
                            last_error_lines.append(stripped)
                    continue

                if parsed.kind == "progress":
                    with self._lock:
                        item.status = DownloadStatus.DOWNLOADING
                        item.status_detail = ""
                        if parsed.status == "finished":
                            stream_finished = True
                            if parsed.downloaded_bytes > 0:
                                item.downloaded_bytes = parsed.downloaded_bytes
                            if parsed.total_bytes > 0:
                                item.total_bytes = parsed.total_bytes
                            elif parsed.downloaded_bytes > 0:
                                item.total_bytes = parsed.downloaded_bytes
                            if item.total_bytes > 0:
                                item.progress = min(1.0, max(0.0, item.downloaded_bytes / item.total_bytes))
                            item.speed = ""
                            item.eta = ""
                        else:
                            if stream_finished:
                                stream_finished = False
                                item.downloaded_bytes = parsed.downloaded_bytes
                                item.total_bytes = parsed.total_bytes
                                item.progress = 0.0
                            else:
                                if parsed.downloaded_bytes > 0:
                                    item.downloaded_bytes = parsed.downloaded_bytes
                                if parsed.total_bytes > 0:
                                    item.total_bytes = parsed.total_bytes
                            if item.total_bytes > 0:
                                item.progress = min(1.0, max(0.0, item.downloaded_bytes / item.total_bytes))
                            item.speed = parsed.speed
                            item.eta = parsed.eta
                    self._notify_item_updated(item)
                elif parsed.kind == "postprocess":
                    with self._lock:
                        # Pre-download thumbnail/sub conversion runs before media bytes start;
                        # keep FETCHING pulsing until actual downloading has begun.
                        if item.status != DownloadStatus.FETCHING:
                            item.status = DownloadStatus.PROCESSING
                            item.progress = 1.0
                            item.speed = ""
                            item.eta = ""
                            item.status_detail = parsed.postprocessor
                    self._notify_item_updated(item)
                elif parsed.kind == "filepath" and parsed.filepath:
                    detected_filepath = parsed.filepath

            returncode = proc.wait()
        finally:
            with self._lock:
                self._processes.pop(item_id, None)
                action = self._intended_action.pop(item_id, None)

        if (
            action is None
            and returncode == 0
            and detected_filepath
            and item.options.subtitles
            and is_audio_download(item.options, settings)
            and should_embed_audio_lyrics(item.options, settings)
        ):
            with self._lock:
                item.status = DownloadStatus.PROCESSING
                item.progress = 1.0
                item.speed = ""
                item.eta = ""
                item.status_detail = "EmbedLyrics"
            self._notify_item_updated(item)
            preferred_langs = [
                *(item.options.resolved_manual_subs or []),
                *(item.options.resolved_auto_subs or []),
            ]
            process_audio_lyrics(Path(detected_filepath), preferred_langs=preferred_langs)

        with self._lock:
            item.speed = ""
            item.eta = ""
            if action == "pause":
                item.status = DownloadStatus.PAUSED
            elif action == "cancel":
                item.status = DownloadStatus.CANCELLED
                item.completed_at = utc_now_iso()
            elif returncode == 0:
                item.status = DownloadStatus.COMPLETED
                item.progress = 1.0
                if detected_filepath:
                    item.output_path = detected_filepath
                    if os.path.isfile(detected_filepath):
                        try:
                            item.total_bytes = os.path.getsize(detected_filepath)
                            item.downloaded_bytes = item.total_bytes
                        except OSError:
                            pass
                item.completed_at = utc_now_iso()
            else:
                item.status = DownloadStatus.FAILED
                err_source = last_error_lines or list(recent_lines)
                item.error_message = (
                    err_source[-1] if err_source else f"yt-dlp exited with code {returncode}"
                )
                item.completed_at = utc_now_iso()

        if item.status.is_terminal:
            self._history.record_item(item)
            self._notify_item_finished(item)
        self._notify_item_updated(item)
        self._notify_queue_changed()
        self._schedule()

    def _notify_item_updated(self, item: DownloadItem) -> None:
        if self._on_item_updated:
            self._on_item_updated(item)

    def _notify_item_finished(self, item: DownloadItem) -> None:
        if self._on_item_finished:
            self._on_item_finished(item)

    def _notify_queue_changed(self) -> None:
        if self._on_queue_changed:
            self._on_queue_changed()
