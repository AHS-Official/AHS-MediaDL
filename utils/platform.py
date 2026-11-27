"""Operating-system helpers without import-time platform side effects."""

import os
import sys
import threading
from typing import TypedDict


class _SystemThemeCache(TypedDict):
    theme: str | None
    ts: float


_system_theme_cache: _SystemThemeCache = {"theme": None, "ts": 0.0}
_system_theme_lock = threading.Lock()


def detect_system_theme() -> str:
    """
    Detects current OS theme preference ('dark' or 'light').

    :return: Theme string 'dark' or 'light'.
    """
    import time

    global _system_theme_cache

    with _system_theme_lock:
        now = time.monotonic()
        # كاش لمدة 5 ثواني لتجنب بطء استدعاء gsettings المتكرر
        cached_theme = _system_theme_cache["theme"]
        if cached_theme is not None and now - _system_theme_cache["ts"] < 5.0:
            return cached_theme

        if sys.platform.startswith("linux"):
            is_dark = False
            try:
                import subprocess

                res = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )
                if res.returncode == 0:
                    val = res.stdout.strip().strip("'").strip('"')
                    if "dark" in val.lower():
                        is_dark = True
            except Exception:
                pass

            if not is_dark:
                try:
                    res = subprocess.run(
                        ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
                        capture_output=True,
                        text=True,
                        timeout=1,
                    )
                    if res.returncode == 0:
                        val = res.stdout.strip().strip("'").strip('"')
                        if "dark" in val.lower():
                            is_dark = True
                except Exception:
                    pass
            result = "dark" if is_dark else "light"
        elif sys.platform == "win32":
            try:
                import winreg

                key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                    apps_use_light_theme, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                result = "light" if apps_use_light_theme else "dark"
            except Exception:
                result = "light"
        else:
            try:
                import subprocess

                res = subprocess.run(
                    ["defaults", "read", "-g", "AppleInterfaceStyle"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )
                result = "dark" if res.returncode == 0 and "dark" in res.stdout.lower() else "light"
            except Exception:
                result = "light"

        _system_theme_cache["theme"] = result
        _system_theme_cache["ts"] = now
        return result


def open_file_or_folder(path: str, select_file: bool = False) -> None:
    """
    Opens target file or folder in OS file manager or default player.

    :param path: Absolute path to target file or directory.
    :param select_file: If True, selects the file inside parent directory (Windows explorer).
    """
    import subprocess

    path = os.path.abspath(os.path.normpath(path))
    if not os.path.exists(path):
        return

    if select_file and sys.platform == "win32":
        try:
            import ctypes

            ole32 = ctypes.oledll.ole32
            shell32 = ctypes.windll.shell32
            ole32.CoInitialize(None)
            pidl = shell32.ILCreateFromPathW(path)
            if pidl:
                shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
                shell32.ILFree(pidl)
                return
        except Exception:
            pass
        # Fallback if ctypes call fails
        subprocess.Popen(f'explorer /select,"{path}"')
        return

    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "linux":
        target = os.path.dirname(path) if select_file and os.path.isfile(path) else path
        subprocess.Popen(["xdg-open", target])
    elif sys.platform == "darwin":
        if select_file:
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["open", path])


def trim_working_set_memory() -> None:
    """
    Trims physical RAM usage (Working Set) on Windows using EmptyWorkingSet.
    Safely reduces idle/background RAM consumption down to ~4-10 MB.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            psapi = ctypes.windll.psapi
            psapi.EmptyWorkingSet.argtypes = [ctypes.c_void_p]
            psapi.EmptyWorkingSet.restype = wintypes.BOOL
            psapi.EmptyWorkingSet(kernel32.GetCurrentProcess())
        except Exception:
            pass
