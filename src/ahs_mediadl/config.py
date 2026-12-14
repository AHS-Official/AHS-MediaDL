"""XDG configuration persistence for AHS-MediaDL."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def get_config_dir() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    path = base / "ahs-mediadl"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_data_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    path = base / "ahs-mediadl"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_download_dir() -> str:
    downloads = Path.home() / "Downloads"
    if downloads.exists():
        return str(downloads / "AHS-MediaDL")
    return str(Path.home() / "AHS-MediaDL")


def default_audio_dir() -> str:
    music = Path.home() / "Music"
    if music.exists():
        return str(music / "AHS-MediaDL")
    return str(Path(default_download_dir()) / "Audio")


@dataclass
class AppSettings:
    language: str = "ar"
    theme: str = "system"
    download_dir: str = ""
    separate_audio_dir: bool = False
    audio_dir: str = ""
    create_playlist_folder: bool = True
    number_playlist_items: bool = True
    filename_template: str = "%(title)s.%(ext)s"
    default_preset: str = "best_video"
    default_audio_format: str = "mp3"
    default_container: str = "mp4"
    max_concurrent_downloads: int = 2
    concurrent_fragments: int = 4
    mix_limit_preset: str = "50"
    mix_playlist_limit: int = 50
    clipboard_monitoring: bool = True
    desktop_notifications: bool = True
    cookies_browser: str = "none"
    speed_limit: str = ""
    proxy: str = ""
    embed_thumbnail: bool = True
    embed_metadata: bool = True
    default_subtitles: bool = False
    subtitle_langs: str = "ar,en"
    primary_subtitle_lang: str = "ar"
    secondary_subtitle_lang: str = "en"
    subtitle_download_both: bool = False
    subtitle_allow_any: bool = False
    embed_subtitles: bool = True
    embed_audio_lyrics: bool = True
    video_subtitle_format: str = "srt"
    audio_subtitle_format: str = "lrc"
    custom_ytdlp_args: str = ""

    def __post_init__(self) -> None:
        if not self.download_dir:
            self.download_dir = default_download_dir()
        if not self.audio_dir:
            self.audio_dir = default_audio_dir()
        if self.language not in ("ar", "en"):
            self.language = "ar"
        if self.theme not in ("system", "light", "dark"):
            self.theme = "system"
        if self.default_audio_format not in ("mp3", "m4a", "opus"):
            self.default_audio_format = "mp3"
        if self.default_container not in ("mp4", "mkv"):
            self.default_container = "mp4"
        if self.video_subtitle_format not in ("srt", "vtt", "ass", "lrc"):
            self.video_subtitle_format = "srt"
        if self.audio_subtitle_format not in ("lrc", "srt", "vtt", "ass"):
            self.audio_subtitle_format = "lrc"
        if not self.primary_subtitle_lang:
            self.primary_subtitle_lang = "ar"
        if not self.secondary_subtitle_lang:
            self.secondary_subtitle_lang = "none"
        if self.secondary_subtitle_lang == self.primary_subtitle_lang:
            self.secondary_subtitle_lang = "none"
        if self.default_preset in ("mp3", "m4a", "opus"):
            self.default_preset = "best_audio"
        self.max_concurrent_downloads = max(1, min(6, int(self.max_concurrent_downloads)))
        self.concurrent_fragments = max(1, min(16, int(self.concurrent_fragments)))
        if self.mix_limit_preset not in ("25", "50", "100", "200", "400", "custom"):
            self.mix_limit_preset = "50"
        self.mix_playlist_limit = max(1, min(500, int(self.mix_playlist_limit)))
        self.create_playlist_folder = bool(self.create_playlist_folder)
        self.number_playlist_items = bool(self.number_playlist_items)
        self.embed_audio_lyrics = bool(self.embed_audio_lyrics)
        if not self.filename_template.strip():
            self.filename_template = "%(title)s.%(ext)s"

    def effective_mix_limit(self) -> int:
        if self.mix_limit_preset != "custom":
            return int(self.mix_limit_preset)
        return max(1, min(500, int(self.mix_playlist_limit)))

    def effective_output_dir(self, is_audio: bool = False) -> Path:
        target = Path(self.audio_dir if (is_audio and self.separate_audio_dir) else self.download_dir)
        target.mkdir(parents=True, exist_ok=True)
        return target


class ConfigManager:
    """Loads and saves AppSettings to XDG JSON file."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.path = config_path or (get_config_dir() / "settings.json")
        self.settings = self.load()

    def load(self) -> AppSettings:
        if not self.path.exists():
            settings = AppSettings()
            self.save(settings)
            return settings
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppSettings()
            valid_fields = {f.name for f in AppSettings.__dataclass_fields__.values()}
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            return AppSettings(**filtered)
        except Exception:
            return AppSettings()

    def save(self, settings: AppSettings | None = None) -> None:
        if settings is not None:
            self.settings = settings
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(asdict(self.settings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self.path)
