"""
External Binary Manager for AHS-MediaDL.

Manages discovery, versioning, updating, and importing for:
- ffmpeg.exe
- ffprobe.exe
- yt-dlp.exe

Compatible with Python development mode, PyInstaller, and Nuitka standalone.
"""

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from typing import Any, cast

from utils.locales import tr
from utils.logger import logger
from utils.paths import get_app_root_dir, get_data_dir

# Official Download Endpoints
YT_DLP_DOWNLOAD_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
YT_DLP_API_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"

FFMPEG_ESSENTIALS_ZIP_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
FFMPEG_VERSION_URL = "https://www.gyan.dev/ffmpeg/builds/release-version"


class BinaryManager:
    """Manages locating, validating, and updating external binaries."""

    @staticmethod
    def get_preferred_bin_dir() -> str:
        """
        Determines the optimal directory to store downloaded binaries:
        1. Checks <app_root_dir>/bin: If writable, uses it (ideal for portable/standalone apps).
        2. Fallback to <user_data_dir>/bin: Guaranteed writable without admin privileges.
        """
        app_root = get_app_root_dir()
        local_bin = os.path.join(app_root, "bin")

        # Test if local_bin is writable
        try:
            os.makedirs(local_bin, exist_ok=True)
            test_file = os.path.join(local_bin, ".write_test")
            with open(test_file, "w") as f:
                f.write("ok")
            os.remove(test_file)
            return local_bin
        except Exception:
            pass

        # Fallback to AppData / User Data dir
        appdata_bin = os.path.join(get_data_dir(), "bin")
        os.makedirs(appdata_bin, exist_ok=True)
        return appdata_bin

    @classmethod
    def get_binary_path(cls, binary_name: str) -> str | None:
        """
        Searches for a binary in order of priority:
        1. <app_root>/bin/
        2. <app_root>/
        3. <user_data_dir>/bin/
        4. System PATH via shutil.which()
        """
        app_root = get_app_root_dir()
        appdata_dir = get_data_dir()
        exts = [".exe", ""] if os.name == "nt" else [""]

        search_dirs = [
            os.path.join(app_root, "bin"),
            app_root,
            os.path.join(appdata_dir, "bin"),
            appdata_dir,
        ]

        for s_dir in search_dirs:
            if not os.path.exists(s_dir):
                continue
            for ext in exts:
                candidate = os.path.join(s_dir, f"{binary_name}{ext}")
                if os.path.isfile(candidate) and (os.name != "nt" or os.access(candidate, os.X_OK)):
                    return os.path.abspath(candidate)

        # Fallback to System PATH
        system_bin = shutil.which(binary_name)
        if system_bin:
            return os.path.abspath(system_bin)

        # On Windows, query Registry PATH dynamically if not updated in current process env
        if os.name == "nt":
            try:
                import winreg

                registry = cast(Any, winreg)
                reg_paths = []
                try:
                    u_key = registry.OpenKey(registry.HKEY_CURRENT_USER, r"Environment")
                    u_path, _ = registry.QueryValueEx(u_key, "Path")
                    reg_paths.append(u_path)
                except Exception:
                    pass
                try:
                    m_key = registry.OpenKey(
                        registry.HKEY_LOCAL_MACHINE,
                        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
                    )
                    m_path, _ = registry.QueryValueEx(m_key, "Path")
                    reg_paths.append(m_path)
                except Exception:
                    pass
                comb = os.pathsep.join(filter(None, [os.environ.get("PATH", "")] + reg_paths))
                reg_bin = shutil.which(binary_name, path=comb)
                if reg_bin:
                    os.environ["PATH"] = comb
                    return os.path.abspath(reg_bin)
            except Exception:
                pass

        return None

    @classmethod
    def is_ffmpeg_available(cls) -> bool:
        """Returns True if both ffmpeg and ffprobe are available."""
        return bool(cls.get_binary_path("ffmpeg") and cls.get_binary_path("ffprobe"))

    @classmethod
    def is_yt_dlp_available(cls) -> bool:
        """Returns True if yt-dlp binary is available in bin or PATH."""
        return bool(cls.get_binary_path("yt-dlp"))

    @classmethod
    def are_all_tools_available(cls) -> bool:
        """Returns True if all required external binaries (ffmpeg, ffprobe, yt-dlp) are present."""
        return cls.is_ffmpeg_available() and cls.is_yt_dlp_available()

    @classmethod
    def get_missing_tools(cls) -> list[str]:
        """Returns a list of missing tool names."""
        missing = []
        if not cls.get_binary_path("ffmpeg"):
            missing.append("ffmpeg")
        if not cls.get_binary_path("ffprobe"):
            missing.append("ffprobe")
        if not cls.get_binary_path("yt-dlp"):
            missing.append("yt-dlp")
        return missing

    @classmethod
    def get_local_version(cls, binary_name: str) -> str:
        """Runs the binary with --version and returns the first line/version token."""
        bin_path = cls.get_binary_path(binary_name)
        if not bin_path or not os.path.exists(bin_path):
            return tr("tools_version_not_installed")
        try:
            creationflags = (
                int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if sys.platform == "win32"
                else 0
            )
            res = subprocess.run(
                [bin_path, "--version"],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=creationflags,
            )
            out = res.stdout.strip() or res.stderr.strip()
            if out:
                first_line = out.splitlines()[0]
                if binary_name.lower() in ["ffmpeg", "ffprobe"] and "version" in first_line:
                    parts = first_line.split("version")
                    if len(parts) > 1:
                        return parts[1].split()[0]
                return first_line.split()[0] if binary_name == "yt-dlp" else first_line[:30]
        except Exception as e:
            logger.debug(f"Error inspecting version for {binary_name}: {e}")
        return tr("tools_version_unknown")

    @classmethod
    def update_yt_dlp_binary(cls) -> tuple[bool, str]:
        """
        Updates yt-dlp ONLY in the app's own bin/ folder.
        - If yt-dlp exists in bin/: runs self-update (-U) on that copy.
        - If yt-dlp is NOT in bin/ (even if it exists in PATH):
          downloads a fresh copy into bin/ without touching PATH.
        Returns (success: bool, new_version_or_message: str).
        """
        target_dir = cls.get_preferred_bin_dir()
        os.makedirs(target_dir, exist_ok=True)
        exe_name = "yt-dlp.exe" if os.name == "nt" else "yt-dlp"
        bin_ytdlp_path = os.path.join(target_dir, exe_name)

        # Case 1: yt-dlp exists in OUR bin/ → try self-update on it only
        if os.path.isfile(bin_ytdlp_path):
            try:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                proc = subprocess.run(
                    [bin_ytdlp_path, "-U"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                    creationflags=creationflags,
                )
                new_ver = cls.get_local_version("yt-dlp")
                if proc.returncode == 0:
                    return (True, new_ver)
                combined_out = ((proc.stdout or "") + (proc.stderr or "")).lower()
                if "up to date" in combined_out or "latest version" in combined_out:
                    return (True, new_ver)
            except Exception as e:
                logger.warning(f"Self-update failed for yt-dlp in bin/: {e}")

        # Case 2: download fresh copy into bin/ (does NOT modify PATH copy)
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(YT_DLP_DOWNLOAD_URL, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp, open(bin_ytdlp_path, "wb") as f:
                shutil.copyfileobj(resp, f)
            if os.name != "nt":
                os.chmod(bin_ytdlp_path, 0o755)
            new_ver = cls.get_local_version("yt-dlp")
            return (True, new_ver)
        except Exception as e:
            return (False, str(e))

    @classmethod
    def get_latest_yt_dlp_version(cls) -> str | None:
        """Fetches latest version tag of yt-dlp from GitHub releases."""
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(YT_DLP_API_URL, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
                return data.get("tag_name")
        except Exception as e:
            logger.warning(f"Failed to check latest yt-dlp version: {e}")
            return None

    @classmethod
    def get_latest_ffmpeg_version(cls) -> str | None:
        """Fetches latest version string of Gyan.dev FFmpeg release."""
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(FFMPEG_VERSION_URL, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.read().decode().strip()
        except Exception as e:
            logger.warning(f"Failed to check latest ffmpeg version: {e}")
            return None

    @classmethod
    def import_binaries_from_folder(cls, source_folder: str) -> tuple[bool, list[str]]:
        """
        Copies any of ffmpeg.exe, ffprobe.exe, yt-dlp.exe found in source_folder
        into the preferred local bin directory.
        """
        if not os.path.exists(source_folder):
            return False, []

        target_bin = cls.get_preferred_bin_dir()
        os.makedirs(target_bin, exist_ok=True)
        copied = []

        for name in ["ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe"]:
            # Check source directly or in a bin subfolder
            src_candidates = [
                os.path.join(source_folder, name),
                os.path.join(source_folder, "bin", name),
            ]
            for src in src_candidates:
                if os.path.isfile(src):
                    dest = os.path.join(target_bin, name)
                    try:
                        shutil.copy2(src, dest)
                        copied.append(name)
                        break
                    except Exception as e:
                        logger.error(f"Failed copying {src} to {dest}: {e}")

        return (len(copied) > 0, copied)
