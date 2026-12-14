"""Data models and formatting helpers for AHS-MediaDL."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import List, Optional


class DownloadStatus(str, Enum):
    QUEUED = "queued"
    FETCHING = "fetching"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"

    @property
    def is_active(self) -> bool:
        return self in (
            DownloadStatus.FETCHING,
            DownloadStatus.DOWNLOADING,
            DownloadStatus.PROCESSING,
        )

    @property
    def is_terminal(self) -> bool:
        return self in (
            DownloadStatus.COMPLETED,
            DownloadStatus.CANCELLED,
            DownloadStatus.FAILED,
        )


class PresetType(str, Enum):
    BEST_VIDEO = "best_video"
    VIDEO_1080P = "1080p"
    VIDEO_720P = "720p"
    VIDEO_480P = "480p"
    VIDEO_360P = "360p"
    VIDEO_240P = "240p"
    VIDEO_144P = "144p"
    BEST_AUDIO = "best_audio"
    AUDIO_MP3 = "mp3"
    AUDIO_M4A = "m4a"
    AUDIO_OPUS = "opus"
    CUSTOM = "custom"

    @property
    def is_audio(self) -> bool:
        return self in (
            PresetType.BEST_AUDIO,
            PresetType.AUDIO_MP3,
            PresetType.AUDIO_M4A,
            PresetType.AUDIO_OPUS,
        )


@dataclass
class FormatOption:
    format_id: str
    ext: str
    resolution: str = ""
    fps: Optional[float] = None
    vcodec: str = "none"
    acodec: str = "none"
    filesize: Optional[int] = None
    tbr: Optional[float] = None
    format_note: str = ""
    width: Optional[int] = None
    height: Optional[int] = None

    @property
    def has_video(self) -> bool:
        return bool(self.vcodec and self.vcodec != "none")

    @property
    def has_audio(self) -> bool:
        return bool(self.acodec and self.acodec != "none")

    @property
    def is_video_only(self) -> bool:
        return self.has_video and not self.has_audio

    @property
    def is_audio_only(self) -> bool:
        return self.has_audio and not self.has_video

    def display_label(self) -> str:
        parts: List[str] = []
        if self.has_video:
            res = f"{self.height}p" if self.height else (self.resolution or "video")
            if self.fps and self.fps > 30:
                res += f"{int(self.fps)}"
            parts.append(res)
        elif self.has_audio:
            parts.append("Audio")
        parts.append(self.ext.upper())
        if self.vcodec and self.vcodec != "none":
            parts.append(self.vcodec.split(".")[0])
        if self.acodec and self.acodec != "none":
            parts.append(self.acodec.split(".")[0])
        if self.tbr:
            parts.append(f"{int(self.tbr)}k")
        if self.filesize:
            parts.append(format_bytes(self.filesize))
        if self.format_note:
            parts.append(self.format_note)
        return " · ".join(parts) + f"  [{self.format_id}]"


@dataclass
class SubtitleOption:
    lang_code: str
    name: str
    is_auto: bool = False


@dataclass
class PlaylistEntry:
    index: int
    url: str
    title: str
    duration: Optional[float] = None
    uploader: str = ""
    thumbnail: str = ""
    selected: bool = True


@dataclass
class MediaInfo:
    url: str
    title: str
    uploader: str = ""
    duration: Optional[float] = None
    thumbnail: str = ""
    is_playlist: bool = False
    playlist_title: str = ""
    entries: List[PlaylistEntry] = field(default_factory=list)
    formats: List[FormatOption] = field(default_factory=list)
    subtitles: List[SubtitleOption] = field(default_factory=list)


@dataclass
class DownloadOptions:
    preset: PresetType = PresetType.BEST_VIDEO
    custom_format: str = ""
    container: str = "mp4"
    subtitles: bool = False
    subtitle_langs: str = "ar,en"
    primary_subtitle_lang: Optional[str] = None
    secondary_subtitle_lang: Optional[str] = None
    subtitle_download_both: Optional[bool] = None
    subtitle_allow_any: Optional[bool] = None
    selected_subtitles: Optional[List[SubtitleOption]] = None
    resolved_manual_subs: Optional[List[str]] = None
    resolved_auto_subs: Optional[List[str]] = None
    subtitle_format: Optional[str] = None
    embed_subtitles: Optional[bool] = None
    embed_audio_lyrics: Optional[bool] = None
    audio_only: bool = False
    embed_thumbnail: bool = True
    embed_metadata: bool = True
    output_dir: str = ""
    number_playlist_items: bool = False
    playlist_index: Optional[int] = None
    playlist_index_width: int = 2


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class DownloadItem:
    url: str
    options: DownloadOptions = field(default_factory=DownloadOptions)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = ""
    uploader: str = ""
    thumbnail_url: str = ""
    thumbnail_path: str = ""
    status: DownloadStatus = DownloadStatus.QUEUED
    progress: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed: str = ""
    eta: str = ""
    status_detail: str = ""
    output_path: str = ""
    error_message: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    completed_at: str = ""

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.url


@dataclass
class HistoryEntry:
    id: str
    url: str
    title: str
    uploader: str
    preset: str
    status: str
    output_path: str
    filesize: int
    error_message: str
    created_at: str
    completed_at: str
    thumbnail_path: str = ""


def format_bytes(num_bytes: Optional[float]) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    idx = 0
    while size >= 1024.0 and idx < len(units) - 1:
        size /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(size)} {units[idx]}"
    return f"{size:.1f} {units[idx]}"


def format_speed(bps: Optional[float]) -> str:
    if not bps or bps <= 0:
        return ""
    return f"{format_bytes(bps)}/s"


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds < 0:
        return ""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


_UNSAFE_FOLDER_CHARS_RE = re.compile(r'[/\\:*?"<>|\x00-\x1f]+')


def sanitize_folder_name(name: str, fallback: str = "Playlist") -> str:
    """Sanitize a playlist title into a safe single-level directory name."""
    cleaned = _UNSAFE_FOLDER_CHARS_RE.sub("_", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > 120:
        cleaned = cleaned[:120].rstrip(" .")
    if not cleaned or cleaned in (".", ".."):
        return fallback
    return cleaned


def resolve_playlist_output_dir(
    base_dir: str,
    playlist_name: str,
    create_subfolder: bool = True,
) -> str:
    """Resolve destination directory for playlist items, optionally inside a playlist subfolder."""
    if not create_subfolder:
        return base_dir
    return str(Path(base_dir) / sanitize_folder_name(playlist_name))
