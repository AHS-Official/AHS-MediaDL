"""
External Binary Manager for AHS-MediaDL.

Manages discovery, versioning, updating, and importing for:
- ffmpeg / ffmpeg.exe
- ffprobe / ffprobe.exe
- yt-dlp / yt-dlp.exe

Compatible with Python development mode, PyInstaller, and Nuitka standalone
on both Windows and Linux (x64 and ARM64).
"""

import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from typing import Any, cast

from utils.locales import tr
from utils.logger import logger
from utils.paths import get_app_root_dir, get_data_dir

# Official Download Endpoints
YT_DLP_DOWNLOAD_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
YT_DLP_LINUX_X64_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_linux"
YT_DLP_LINUX_ARM64_URL = (
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_linux_aarch64"
)
YT_DLP_API_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"

FFMPEG_ESSENTIALS_ZIP_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
FFMPEG_VERSION_URL = "https://www.gyan.dev/ffmpeg/builds/release-version"

FFMPEG_LINUX_API_URL = "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest"
FFMPEG_LINUX_X64_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-linux64-gpl.tar.xz"
)
FFMPEG_LINUX_ARM64_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-linuxarm64-gpl.tar.xz"
)

_SUPPORTED_TARGETS = {
    ("windows", "x64"),
    ("windows", "arm64"),
    ("linux", "x64"),
    ("linux", "arm64"),
}


class BinaryManager:
    """Manages locating, validating, and updating external binaries."""

    _preferences = {"yt-dlp": "auto", "ffmpeg": "auto"}

    @classmethod
    def set_preferences(
        cls, *, yt_dlp: str | None = None, ffmpeg: str | None = None
    ) -> None:
        """Set whether yt-dlp and FFmpeg should resolve from system or app storage."""
        for name, value in (("yt-dlp", yt_dlp), ("ffmpeg", ffmpeg)):
            if value is None:
                continue
            preference = str(value).strip().lower()
            if preference not in {"auto", "system", "managed"}:
                raise ValueError(f"Unsupported {name} preference: {value}")
            cls._preferences[name] = preference

    @classmethod
    def get_preference(cls, binary_name: str) -> str:
        """Return the configured source policy for a tool."""
        key = "ffmpeg" if binary_name in {"ffmpeg", "ffprobe"} else binary_name
        return cls._preferences.get(key, "auto")

    @staticmethod
    def normalize_platform(
        platform_name: str | None = None,
        os_name: str | None = None,
    ) -> str:
        """Return a normalized OS key ('windows', 'linux', or 'unsupported')."""
        plat = (platform_name if platform_name is not None else sys.platform).lower()
        cur_os = (os_name if os_name is not None else os.name).lower()
        if plat.startswith("win") or (platform_name is None and cur_os == "nt"):
            return "windows"
        if plat.startswith("linux"):
            return "linux"
        return "unsupported"

    @staticmethod
    def normalize_arch(machine: str | None = None) -> str:
        """Return a normalized CPU architecture key ('x64', 'arm64', or 'unsupported')."""
        raw = (machine if machine is not None else platform.machine()).strip().lower()
        if raw in {"x86_64", "amd64", "x64"}:
            return "x64"
        if raw in {"aarch64", "arm64", "armv8l", "armv8b"}:
            return "arm64"
        return "unsupported"

    @classmethod
    def get_platform_info(
        cls,
        platform_name: str | None = None,
        machine: str | None = None,
    ) -> tuple[str, str]:
        """Return `(os_key, arch_key)` for the current or provided platform."""
        os_key = cls.normalize_platform(platform_name=platform_name)
        arch_key = cls.normalize_arch(machine=machine)
        return os_key, arch_key

    @classmethod
    def is_auto_download_supported(
        cls,
        platform_name: str | None = None,
        machine: str | None = None,
    ) -> bool:
        """Return True when automatic binary downloads are supported on this target."""
        return cls.get_platform_info(platform_name=platform_name, machine=machine) in (
            _SUPPORTED_TARGETS
        )

    @classmethod
    def get_executable_name(
        cls,
        binary_name: str,
        platform_name: str | None = None,
    ) -> str:
        """Return the platform-appropriate filename for a binary."""
        os_key = cls.normalize_platform(platform_name=platform_name)
        if os_key == "windows":
            return binary_name if binary_name.endswith(".exe") else f"{binary_name}.exe"
        return binary_name[:-4] if binary_name.endswith(".exe") else binary_name

    @classmethod
    def get_yt_dlp_download_url(
        cls,
        platform_name: str | None = None,
        machine: str | None = None,
    ) -> str | None:
        """Return the official yt-dlp download URL for the detected OS and architecture."""
        os_key, arch_key = cls.get_platform_info(platform_name=platform_name, machine=machine)
        if os_key == "windows" and arch_key in {"x64", "arm64"}:
            return YT_DLP_DOWNLOAD_URL
        if os_key == "linux" and arch_key == "x64":
            return YT_DLP_LINUX_X64_URL
        if os_key == "linux" and arch_key == "arm64":
            return YT_DLP_LINUX_ARM64_URL
        return None

    @classmethod
    def _get_linux_ffmpeg_asset_suffix(cls, arch_key: str) -> str | None:
        if arch_key == "x64":
            return "linux64-gpl.tar.xz"
        if arch_key == "arm64":
            return "linuxarm64-gpl.tar.xz"
        return None

    @classmethod
    def _fetch_latest_btbn_release(cls, arch_key: str) -> tuple[str | None, str | None]:
        """Return `(version, asset_url)` from BtbN/FFmpeg-Builds latest release."""
        suffix = cls._get_linux_ffmpeg_asset_suffix(arch_key)
        if not suffix:
            return None, None
        fallback_url = FFMPEG_LINUX_X64_URL if arch_key == "x64" else FFMPEG_LINUX_ARM64_URL
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(FFMPEG_LINUX_API_URL, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))

            assets = data.get("assets", []) if isinstance(data, dict) else []
            release_candidates: list[tuple[tuple[int, ...], str, str]] = []
            master_url: str | None = None

            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                name = str(asset.get("name", ""))
                url = str(asset.get("browser_download_url", ""))
                if not name.endswith(suffix) or not url:
                    continue
                match = re.match(rf"^ffmpeg-n(\d+(?:\.\d+)*)-latest-{re.escape(suffix)}$", name)
                if match:
                    ver_str = match.group(1)
                    ver_tuple = tuple(int(part) for part in ver_str.split("."))
                    release_candidates.append((ver_tuple, ver_str, url))
                elif name == f"ffmpeg-master-latest-{suffix}":
                    master_url = url

            if release_candidates:
                release_candidates.sort(key=lambda item: item[0], reverse=True)
                _, best_ver, best_url = release_candidates[0]
                return best_ver, best_url

            release_name = str(data.get("name") or data.get("tag_name") or "").strip() or None
            return release_name, master_url or fallback_url
        except Exception as e:
            logger.warning(f"Failed to query BtbN FFmpeg release metadata: {e}")
            return None, fallback_url

    @classmethod
    def get_ffmpeg_download_spec(
        cls,
        platform_name: str | None = None,
        machine: str | None = None,
    ) -> tuple[str, str] | None:
        """Return `(download_url, archive_type)` for FFmpeg on the target platform."""
        os_key, arch_key = cls.get_platform_info(platform_name=platform_name, machine=machine)
        if os_key == "windows" and arch_key in {"x64", "arm64"}:
            return FFMPEG_ESSENTIALS_ZIP_URL, "zip"
        if os_key == "linux" and arch_key in {"x64", "arm64"}:
            _, asset_url = cls._fetch_latest_btbn_release(arch_key)
            if asset_url:
                return asset_url, "tar.xz"
        return None

    @staticmethod
    def ensure_executable(file_path: str) -> None:
        """Ensure POSIX binaries carry executable permissions."""
        if os.name != "nt" and os.path.isfile(file_path):
            os.chmod(file_path, 0o755)

    @staticmethod
    def get_manual_install_hint(platform_name: str | None = None) -> str:
        """Return a concise OS-specific fallback hint for manual tool installation."""
        os_key = BinaryManager.normalize_platform(platform_name=platform_name)
        if os_key != "linux":
            return ""
        if shutil.which("apt"):
            return "sudo apt update && sudo apt install ffmpeg yt-dlp"
        if shutil.which("dnf"):
            return "sudo dnf install ffmpeg yt-dlp"
        if shutil.which("pacman"):
            return "sudo pacman -S ffmpeg yt-dlp"
        if shutil.which("zypper"):
            return "sudo zypper install ffmpeg yt-dlp"
        return "sudo apt install ffmpeg yt-dlp  # or pacman -S / dnf install"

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
        """Resolve a tool according to its Auto, System, or Managed source preference."""
        preference = cls.get_preference(binary_name)
        app_root = get_app_root_dir()
        appdata_dir = get_data_dir()
        exts = [".exe", ""] if os.name == "nt" else [""]

        managed_dirs = [
            os.path.join(app_root, "bin"),
            app_root,
            os.path.join(appdata_dir, "bin"),
            appdata_dir,
        ]
        if preference != "system":
            for search_dir in managed_dirs:
                if not os.path.exists(search_dir):
                    continue
                for ext in exts:
                    candidate = os.path.join(search_dir, f"{binary_name}{ext}")
                    if os.path.isfile(candidate) and (
                        os.name == "nt" or os.access(candidate, os.X_OK)
                    ):
                        return os.path.abspath(candidate)

        if preference == "managed":
            return None

        system_bin = shutil.which(binary_name)
        if system_bin:
            return os.path.abspath(system_bin)

        # On Windows, query Registry PATH dynamically if it is not in this process PATH.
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
    def get_binary_source(cls, binary_name: str) -> str:
        """Return 'managed', 'system', or 'missing' for the currently selected tool."""
        path = cls.get_binary_path(binary_name)
        if not path:
            return "missing"
        return "managed" if cls.is_binary_in_app_bin(binary_name) else "system"

    @staticmethod
    def _runtime_version(path: str) -> str:
        try:
            result = subprocess.run(
                [path, "--version"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
                creationflags=(
                    int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if os.name == "nt"
                    else 0
                ),
            )
        except (OSError, subprocess.SubprocessError):
            return "unknown"
        output = (result.stdout or result.stderr or "").strip()
        return output.splitlines()[0][:120] if output else "unknown"

    @classmethod
    def get_javascript_runtime_status(cls) -> dict[str, dict[str, str | None]]:
        """Inspect supported JavaScript runtimes without installing or executing scripts."""
        aliases = {
            "deno": ("deno",),
            "node": ("node",),
            "quickjs": ("qjs", "quickjs"),
            "bun": ("bun",),
        }
        status: dict[str, dict[str, str | None]] = {}
        for runtime, binary_names in aliases.items():
            path = next(
                (candidate for name in binary_names if (candidate := cls.get_binary_path(name))),
                None,
            )
            status[runtime] = {
                "path": path,
                "version": cls._runtime_version(path) if path else None,
            }
        return status

    @staticmethod
    def get_ytdlp_ejs_status() -> dict[str, str | bool | None]:
        """Inspect the host Python environment for the optional yt-dlp EJS package."""
        try:
            distribution = importlib.metadata.distribution("yt-dlp-ejs")
        except importlib.metadata.PackageNotFoundError:
            return {
                "installed": False,
                "version": None,
                "location": None,
                "note": "not-found-in-host-python",
            }
        return {
            "installed": True,
            "version": distribution.version,
            "location": str(distribution.locate_file("")),
            "note": "host-python-package",
        }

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
                int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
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
    def is_binary_in_app_bin(cls, binary_name: str) -> bool:
        """Return True if the resolved binary lives inside one of the app's own folders."""
        resolved = cls.get_binary_path(binary_name)
        if not resolved:
            return False

        resolved_norm = os.path.normcase(os.path.abspath(resolved))
        app_dirs = [
            os.path.join(get_app_root_dir(), "bin"),
            get_app_root_dir(),
            os.path.join(get_data_dir(), "bin"),
            get_data_dir(),
        ]
        for folder in app_dirs:
            folder_norm = os.path.normcase(os.path.abspath(folder))
            if os.path.dirname(resolved_norm) == folder_norm:
                return True
        return False

    @staticmethod
    def _parse_version_tuple(version_str: str | None) -> tuple[int, ...] | None:
        """Extract a comparable numeric version tuple from common version strings."""
        if not version_str:
            return None
        cleaned = version_str.strip()
        if not cleaned:
            return None
        match = re.match(r"^(?:[vV]|n(?=\d))?(\d+(?:\.\d+)*)", cleaned)
        if not match:
            return None
        return tuple(int(part) for part in match.group(1).split("."))

    @classmethod
    def compare_versions(cls, local_version: str | None, remote_version: str | None) -> int | None:
        """Compare two version strings.

        Returns -1 if local < remote, 0 if equal, 1 if local > remote,
        or None if either version cannot be compared numerically.
        """
        if not local_version or local_version in {
            tr("tools_version_not_installed"),
            tr("tools_version_unknown"),
        }:
            return None
        local_tuple = cls._parse_version_tuple(local_version)
        remote_tuple = cls._parse_version_tuple(remote_version)
        if local_tuple is None or remote_tuple is None:
            return None

        max_len = max(len(local_tuple), len(remote_tuple))
        local_padded = local_tuple + (0,) * (max_len - len(local_tuple))
        remote_padded = remote_tuple + (0,) * (max_len - len(remote_tuple))
        if local_padded < remote_padded:
            return -1
        if local_padded > remote_padded:
            return 1
        return 0

    @classmethod
    def update_yt_dlp_binary(cls) -> tuple[bool, str]:
        """
        Updates yt-dlp ONLY in the app's own bin/ folder.
        - If yt-dlp exists in bin/: runs self-update (-U) on that copy.
        - If yt-dlp is NOT in bin/ (even if it exists in PATH):
          downloads a fresh copy into bin/ without touching PATH.
        Returns (success: bool, new_version_or_message: str).
        """
        if not cls.is_auto_download_supported():
            return (False, tr("tools_unsupported_platform"))

        target_dir = cls.get_preferred_bin_dir()
        os.makedirs(target_dir, exist_ok=True)
        exe_name = cls.get_executable_name("yt-dlp")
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
                cls.ensure_executable(bin_ytdlp_path)
                new_ver = cls.get_local_version("yt-dlp")
                if proc.returncode == 0:
                    return (True, new_ver)
                combined_out = ((proc.stdout or "") + (proc.stderr or "")).lower()
                if "up to date" in combined_out or "latest version" in combined_out:
                    return (True, new_ver)
            except Exception as e:
                logger.warning(f"Self-update failed for yt-dlp in bin/: {e}")

        # Case 2: download fresh copy into bin/ (does NOT modify PATH copy)
        download_url = cls.get_yt_dlp_download_url()
        if not download_url:
            return (False, tr("tools_unsupported_platform"))

        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(download_url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                expected_size = cls._parse_content_length(getattr(resp, "headers", None))
                cls._write_extracted_binary(
                    resp,
                    bin_ytdlp_path,
                    expected_size=expected_size,
                    verify_executable=True,
                )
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
    def get_latest_ffmpeg_version(
        cls,
        platform_name: str | None = None,
        machine: str | None = None,
    ) -> str | None:
        """Fetches latest version string of FFmpeg for the current/target platform."""
        os_key, arch_key = cls.get_platform_info(platform_name=platform_name, machine=machine)
        if os_key == "linux":
            if arch_key not in {"x64", "arm64"}:
                return None
            version, _ = cls._fetch_latest_btbn_release(arch_key)
            return version
        if os_key != "windows":
            return None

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
        Copies any of ffmpeg, ffprobe, yt-dlp (with .exe on Windows) found in
        source_folder into the preferred local bin directory.
        """
        if not os.path.exists(source_folder):
            return False, []

        target_bin = cls.get_preferred_bin_dir()
        os.makedirs(target_bin, exist_ok=True)
        copied = []

        for tool_name in ["ffmpeg", "ffprobe", "yt-dlp"]:
            name = cls.get_executable_name(tool_name)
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
                        cls.ensure_executable(dest)
                        copied.append(name)
                        break
                    except Exception as e:
                        logger.error(f"Failed copying {src} to {dest}: {e}")

        return (len(copied) > 0, copied)

    @staticmethod
    def _parse_content_length(headers: Any) -> int | None:
        """Return a positive Content-Length integer when present and valid."""
        if headers is None:
            return None
        raw_len = headers.get("content-length")
        if raw_len is None:
            return None
        try:
            parsed = int(raw_len)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @classmethod
    def verify_binary_executable(cls, path: str, timeout: int = 10) -> None:
        """Validate a downloaded executable by running `<path> --version`."""
        creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else 0
        proc = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not ((proc.stdout or "") + (proc.stderr or "")).strip():
            raise ValueError(f"Downloaded binary failed validation (exit {proc.returncode})")

    @classmethod
    def _write_extracted_binary(
        cls,
        source: Any,
        target_dest: str,
        *,
        expected_size: int | None = None,
        verify_executable: bool = False,
    ) -> None:
        """Write an extracted executable to a temp file before replacing target_dest."""
        temp_dest = f"{target_dest}.tmp"
        try:
            written = 0
            with open(temp_dest, "wb") as target:
                while True:
                    chunk = source.read(64 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)
                    written += len(chunk)
            if expected_size is not None and expected_size > 0 and written != expected_size:
                raise ValueError(
                    f"Incomplete binary download: expected {expected_size} bytes, got {written}"
                )
            if written == 0:
                raise ValueError("Downloaded binary is empty")
            cls.ensure_executable(temp_dest)
            if verify_executable:
                cls.verify_binary_executable(temp_dest)
            os.replace(temp_dest, target_dest)
        except Exception:
            if os.path.exists(temp_dest):
                try:
                    os.remove(temp_dest)
                except OSError:
                    pass
            raise

    @classmethod
    def extract_ffmpeg_archive(
        cls,
        archive_path: str,
        archive_type: str,
        target_dir: str,
    ) -> set[str]:
        """Extract both ffmpeg and ffprobe from a zip or tar.xz archive safely."""
        os.makedirs(target_dir, exist_ok=True)
        expected = {
            cls.get_executable_name("ffmpeg").lower(),
            cls.get_executable_name("ffprobe").lower(),
        }
        extracted: set[str] = set()

        if archive_type == "tar.xz":
            with tarfile.open(archive_path, "r:xz") as tf:
                for member in tf.getmembers():
                    if not member.isfile():
                        continue
                    base_name = os.path.basename(member.name).lower()
                    if base_name in expected:
                        source = tf.extractfile(member)
                        if source is None:
                            continue
                        with source:
                            cls._write_extracted_binary(
                                source,
                                os.path.join(target_dir, base_name),
                            )
                        extracted.add(base_name)
        elif archive_type == "zip":
            with zipfile.ZipFile(archive_path, "r") as zf:
                for entry_name in zf.namelist():
                    base_name = os.path.basename(entry_name).lower()
                    if base_name in expected:
                        with zf.open(entry_name) as source:
                            cls._write_extracted_binary(
                                source,
                                os.path.join(target_dir, base_name),
                            )
                        extracted.add(base_name)
        else:
            raise ValueError(f"Unsupported FFmpeg archive type: {archive_type}")

        missing = sorted(expected - extracted)
        if missing:
            raise RuntimeError(
                f"FFmpeg binaries missing from archive: {', '.join(missing)}"
            )
        return extracted
