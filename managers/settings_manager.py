import copy
import json
import os
import shutil
import threading
import time

from PySide6.QtCore import QObject, Signal

from utils.logger import logger
from utils.paths import get_data_path


class SettingsManager(QObject):
    setting_changed = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._lock = threading.RLock()
        home_dir = os.path.expanduser("~")
        downloads_dir = os.path.join(home_dir, "Downloads")
        music_dir = os.path.join(home_dir, "Music")
        default_download_dir = (
            os.path.join(downloads_dir, "AHS-MediaDL")
            if os.path.exists(downloads_dir)
            else os.path.join(home_dir, "AHS-MediaDL")
        )
        default_audio_dir = (
            os.path.join(music_dir, "AHS-MediaDL")
            if os.path.exists(music_dir)
            else os.path.join(default_download_dir, "Audio")
        )
        self.settings_file = get_data_path(os.path.join("data", "settings.json"))
        self.defaults = {
            "last_save_dir": os.path.join(os.path.expanduser("~"), "Downloads"),
            "language": "system",
            "notifications": True,
            "show_thumbnails": True,
            "theme": "auto",
            "accent_theme": "orange",
            "font_family": "System Default",
            "scaling": "auto",
            "font_size": 12,
            "download_path_type": "downloads",
            "custom_path": "",
            "separate_audio_dir": False,
            "audio_dir": default_audio_dir,
            "filename_template": "%(title)s.%(ext)s",
            "concurrent_fragments": 4,
            "default_preset": "best_video",
            "create_playlist_folder": True,
            "number_playlist_items": True,
            "speed_limit_type": "unlimited",
            "custom_speed_value": 100,
            "custom_speed_unit": "KB",
            "concurrent_type": "3",
            "custom_concurrent_value": 3,
            "mix_playlist_limit": 50,
            "primary_sub_lang": "ar",
            "secondary_sub_lang": "en",
            "download_any_sub_fallback": True,
            "video_container": "mp4",
            "embed_subtitles": True,
            "autoplay_subtitles": True,
            "external_sub_format": "srt",
            "audio_sub_format": "lrc",
            "embed_audio_sub": True,
            "audio_container": "mp3",
            "quality_fallback": True,
            "first_launch": True,
            "run_in_background": True,
            "clipboard_monitor": True,
            "cookies_type": "none",
            "custom_cookies_path": "",
            "proxy": "",
            "custom_ytdlp_args": "",
            "yt_dlp_preference": "auto",
            "ffmpeg_preference": "auto",
            "yt_dlp_remote_ejs": False,
            "remember_format_choice": False,
            "saved_format_choice": "",
            "all_time_rx": 0,
        }
        self.data = {}
        self._last_mtime = 0.0
        self._last_sync_check = 0.0
        self.load()

    def _sync_if_modified_externally(self):
        with self._lock:
            now = time.time()
            if now - self._last_sync_check < 1.0:
                return
            self._last_sync_check = now

            try:
                if os.path.exists(self.settings_file):
                    mtime = os.path.getmtime(self.settings_file)
                    if mtime > self._last_mtime:
                        self.load()
            except OSError:
                pass

    def load(self):
        with self._lock:
            os.makedirs(os.path.dirname(self.settings_file), exist_ok=True)
            if not os.path.exists(self.settings_file):
                self.data = copy.deepcopy(self.defaults)
                self.save_data(self.data)
                return

            max_retries = 3
            for attempt in range(max_retries):
                try:
                    with open(self.settings_file, encoding="utf-8") as f:
                        loaded_data = json.load(f)
                    self.data = copy.deepcopy(self.defaults)
                    if isinstance(loaded_data, dict):
                        self.data.update(loaded_data)
                    self._last_mtime = os.path.getmtime(self.settings_file)
                    return
                except json.JSONDecodeError as e:
                    logger.error(f"Settings file corrupted, backing up: {e}")
                    bak_file = self.settings_file + ".bak"
                    try:
                        shutil.copy2(self.settings_file, bak_file)
                    except Exception:
                        pass
                    try:
                        self._last_mtime = os.path.getmtime(self.settings_file)
                    except OSError:
                        pass
                    self.data = copy.deepcopy(self.defaults)
                    return
                except PermissionError as e:
                    if attempt < max_retries - 1:
                        time.sleep(0.2)
                    else:
                        logger.error(f"Permission denied reading settings after retries: {e}")
                        if not self.data:
                            self.data = copy.deepcopy(self.defaults)
                        return
                except Exception as e:
                    logger.error(f"Error loading settings: {e}")
                    if not self.data:
                        self.data = copy.deepcopy(self.defaults)
                    return

    def get(self, key, default=None):
        with self._lock:
            self._sync_if_modified_externally()
            if default is None:
                default = self.defaults.get(key)
            return self.data.get(key, default)

    def set(self, key, value, save_immediately=True):
        with self._lock:
            old_val = self.data.get(key)
            self.data[key] = value
            if save_immediately:
                self.save()
        if old_val != value:
            self.setting_changed.emit(key, value)

    def set_many(self, updates_dict):
        with self._lock:
            changed_items = []
            for key, value in updates_dict.items():
                old_val = self.data.get(key)
                self.data[key] = value
                if old_val != value:
                    changed_items.append((key, value))
            self.save()
        for key, value in changed_items:
            self.setting_changed.emit(key, value)

    def get_all(self):
        with self._lock:
            self._sync_if_modified_externally()
            return dict(self.data)

    def get_current_download_dir(self) -> str:
        with self._lock:
            self._sync_if_modified_externally()
            dl_type = self.get("download_path_type", "downloads")
            if dl_type == "custom" and self.get("custom_path"):
                return self.get("custom_path")
            return self.get("last_save_dir") or os.path.join(os.path.expanduser("~"), "Downloads")

    def save_data(self, data_to_save):
        with self._lock:
            snapshot = dict(data_to_save)

        try:
            tmp_file = self.settings_file + ".tmp"
            max_retries = 3

            for attempt in range(max_retries):
                try:
                    with open(tmp_file, "w", encoding="utf-8") as f:
                        json.dump(snapshot, f, ensure_ascii=False, indent=4)
                        f.flush()
                        os.fsync(f.fileno())
                    break
                except PermissionError:
                    if attempt < max_retries - 1:
                        time.sleep(0.2)
                    else:
                        raise

            for attempt in range(max_retries):
                try:
                    os.replace(tmp_file, self.settings_file)
                    with self._lock:
                        self._last_mtime = os.path.getmtime(self.settings_file)
                    return True
                except PermissionError:
                    if attempt < max_retries - 1:
                        time.sleep(0.2)
                    else:
                        raise
        except Exception as e:
            logger.error(f"Error saving settings: {e}")

        return False

    def save(self):
        with self._lock:
            return self.save_data(self.data)

    def reset_to_defaults(self):
        with self._lock:
            self.data = copy.deepcopy(self.defaults)
            self.save()
