import json
import ntpath
import os
import sys
import tempfile

from utils.helpers import get_app_dir


DEFAULT_DOWNLOAD_PATH = os.path.join(os.path.expanduser("~"), "Downloads")


def get_config_dir(platform_name=None, environ=None, home=None):
    """Return the per-user configuration directory for the current platform."""
    platform_name = platform_name or sys.platform
    environ = os.environ if environ is None else environ
    home = os.path.expanduser("~") if home is None else home
    path_module = ntpath if platform_name == "win32" else os.path

    if platform_name == "win32":
        base_dir = environ.get("APPDATA") or path_module.join(
            home,
            "AppData",
            "Roaming",
        )
    elif platform_name == "darwin":
        base_dir = path_module.join(home, "Library", "Application Support")
    else:
        base_dir = environ.get("XDG_CONFIG_HOME")
        if not base_dir or not os.path.isabs(base_dir):
            base_dir = path_module.join(home, ".config")

    return path_module.join(base_dir, "AHS-MediaDL")


CONFIG_DIR = get_config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
LEGACY_CONFIG_FILE = os.path.join(get_app_dir(), "config.json")


default_config = {
    "language": "system",
    "save_mode": "auto",
    "custom_path": DEFAULT_DOWNLOAD_PATH,
    "notifications": True,
    "data_saver": False,
    "show_thumbnails": True,
    "allow_downgrade": True,
    "theme": "auto",
    "speed_limit": "0",
    "concurrent_downloads": 1,
    "browser_cookies": "none",
    "last_video_format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
    "last_audio_format": "mp3-128",
    "last_sub_state": False,
    "font_family": "system",
    "font_size": 12,
    "window_width": 700,
    "window_height": 650,
    "embed_subs_default": True,
    "primary_sub_lang": "ar",
    "secondary_sub_lang": "en",
}


def _read_settings_file(path):
    try:
        with open(path, "r", encoding="utf-8") as settings_file:
            loaded = json.load(settings_file)
        if not isinstance(loaded, dict):
            return None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None

    for key, value in default_config.items():
        loaded.setdefault(key, value)
    return loaded


def load_settings():
    """Load user settings, migrating the previous app-directory file if needed."""
    if os.path.isfile(CONFIG_FILE):
        loaded = _read_settings_file(CONFIG_FILE)
        return loaded if loaded is not None else default_config.copy()

    if (
        os.path.abspath(LEGACY_CONFIG_FILE) != os.path.abspath(CONFIG_FILE)
        and os.path.isfile(LEGACY_CONFIG_FILE)
    ):
        loaded = _read_settings_file(LEGACY_CONFIG_FILE)
        if loaded is not None:
            save_settings(loaded)
            return loaded

    return default_config.copy()


def save_settings(config_dict):
    """Atomically save settings in the user's writable configuration directory."""
    config_path = os.path.abspath(CONFIG_FILE)
    config_dir = os.path.dirname(config_path)
    temporary_path = None
    temporary_fd = None

    try:
        os.makedirs(config_dir, exist_ok=True)
        temporary_fd, temporary_path = tempfile.mkstemp(
            prefix=".config-",
            suffix=".tmp",
            dir=config_dir,
        )
        with os.fdopen(temporary_fd, "w", encoding="utf-8") as settings_file:
            temporary_fd = None
            json.dump(config_dict, settings_file, indent=4, ensure_ascii=False)
            settings_file.flush()
            os.fsync(settings_file.fileno())

        os.replace(temporary_path, config_path)
        temporary_path = None
        return True
    except (OSError, TypeError, ValueError) as error:
        print(f"Could not save AHS-MediaDL settings: {error}")
        return False
    finally:
        if temporary_fd is not None:
            try:
                os.close(temporary_fd)
            except OSError:
                pass
        if temporary_path and os.path.exists(temporary_path):
            try:
                os.remove(temporary_path)
            except OSError:
                pass


app_config = load_settings()
