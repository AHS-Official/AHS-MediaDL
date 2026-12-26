"""Application and user-data path helpers."""

import os
import sys


def is_compiled() -> bool:
    """Returns True if the application is compiled (via Nuitka, PyInstaller, or frozen binary)."""
    return (
        getattr(sys, "frozen", False) or hasattr(sys, "__compiled__") or "__compiled__" in globals()
    )


def get_app_root_dir() -> str:
    """
    Returns the root directory containing the application:
    - In compiled mode (Nuitka / PyInstaller), returns folder containing the .exe.
    - In development mode, returns project workspace root.
    """
    if is_compiled():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(relative_path: str) -> str:
    """
    Returns absolute path to resource, working for dev, Nuitka (.dist), and PyInstaller.

    :param relative_path: Path relative to application root.
    :return: Resolved absolute path.
    """
    if hasattr(sys, "_MEIPASS"):
        candidate = os.path.join(sys._MEIPASS, relative_path)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(get_app_root_dir(), relative_path)


def get_data_dir() -> str:
    """
    Returns writable user data directory path.
    In compiled mode (.exe), returns OS app data location.
    In dev mode, returns workspace root.
    """
    if is_compiled():
        if sys.platform == "win32":
            base_dir = os.environ.get("APPDATA", os.path.expanduser("~"))
            data_dir = os.path.join(base_dir, "AHS-MediaDL")
        else:
            data_dir = os.path.expanduser("~/.local/share/AHS-MediaDL")
        os.makedirs(data_dir, exist_ok=True)
        return data_dir
    return get_app_root_dir()


def get_default_output_directory(
    settings,
    *,
    last_save_dir: str = "",
    is_audio: bool = False,
) -> str:
    """Resolve the preferred output directory from the current download settings."""
    if is_audio and settings.get("separate_audio_dir", False):
        audio_dir = settings.get("audio_dir", "")
        if audio_dir:
            return audio_dir

    downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")
    path_type = settings.get("download_path_type", "downloads")
    custom_path = settings.get("custom_path", "")

    if path_type == "downloads":
        return downloads_dir
    if path_type == "custom" and custom_path:
        return custom_path
    return last_save_dir or downloads_dir


def get_unique_output_path(directory, filename, reserved_paths=None):
    """Return a non-existing output path that is not already reserved."""
    base_name, extension = os.path.splitext(filename)
    candidate = os.path.join(directory, filename)
    counter = 1
    if reserved_paths is None:
        reserved_paths = set()
    while os.path.exists(candidate) or candidate in reserved_paths:
        candidate = os.path.join(directory, f"{base_name}_{counter}{extension}")
        counter += 1
    return candidate


def get_data_path(relative_path: str) -> str:
    """
    Returns full path to a file inside the writable user data directory.

    :param relative_path: Path relative to data directory.
    :return: Full path to target data file.
    """
    return os.path.join(get_data_dir(), relative_path)
