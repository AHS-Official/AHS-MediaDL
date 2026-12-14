"""Discover system and application-managed media tools and select exact versions."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import importlib.metadata
import importlib.util
import json
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Literal


ToolSource = Literal["system", "managed", "custom", "missing"]


@dataclass(frozen=True, slots=True)
class ToolInfo:
    name: str
    path: str | None
    source: ToolSource
    version: str | None = None
    available: bool = False
    companion_path: str | None = None


class ToolSelectionError(RuntimeError):
    """Raised when the selected executable and Python API cannot be matched."""


class ToolsManager:
    """Find and select tool installations without modifying system files.

    Auto selection prefers a complete system installation, then the app's
    private copy. Managed tools live below ``~/.local/share/ahs-mediadl``.
    """

    TOOL_NAMES = {
        "yt-dlp": ("yt-dlp", "yt_dlp"),
        "ffmpeg": ("ffmpeg",),
    }

    def __init__(
        self,
        managed_bin_dir: str | os.PathLike[str] | None = None,
        command_runner=subprocess.run,
        *,
        yt_dlp_preference: str = "auto",
        ffmpeg_preference: str = "auto",
    ) -> None:
        if managed_bin_dir is None:
            data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
            managed_bin_dir = data_home / "ahs-mediadl" / "bin"
        self.managed_bin_dir = Path(managed_bin_dir).expanduser()
        self.managed_python_dir = self.managed_bin_dir.parent / "python-packages"
        self._run = command_runner
        self._selection_lock = threading.RLock()
        self._loaded_ytdlp_module = None
        self._loaded_ytdlp_source: str | None = None
        self._loaded_ytdlp_version: str | None = None
        self.yt_dlp_preference = self._validate_preference(yt_dlp_preference)
        self.ffmpeg_preference = self._validate_preference(ffmpeg_preference)

    @staticmethod
    def _validate_preference(preference: str) -> str:
        if preference not in {"auto", "system", "managed"}:
            raise ValueError("Tool preference must be auto, system, or managed")
        return preference

    def set_preferences(self, *, yt_dlp: str | None = None, ffmpeg: str | None = None) -> None:
        with self._selection_lock:
            if yt_dlp is not None:
                self.yt_dlp_preference = self._validate_preference(yt_dlp)
            if ffmpeg is not None:
                self.ffmpeg_preference = self._validate_preference(ffmpeg)
            self._loaded_ytdlp_module = None
            self._loaded_ytdlp_source = None
            self._loaded_ytdlp_version = None
            self._clear_imported_ytdlp()

    @staticmethod
    def _clear_imported_ytdlp() -> None:
        for module_name in tuple(sys.modules):
            if module_name == "yt_dlp" or module_name.startswith("yt_dlp."):
                sys.modules.pop(module_name, None)
        importlib.invalidate_caches()

    @staticmethod
    def _is_executable(path: Path) -> bool:
        return path.is_file() and os.access(path, os.X_OK)

    def _version(self, path: str, name: str) -> str | None:
        args = [path, "--version"] if name == "yt-dlp" else [path, "-version"]
        try:
            result = self._run(args, capture_output=True, text=True, timeout=8, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        output = (result.stdout or result.stderr or "").strip()
        if not output:
            return None
        first = next((line.strip() for line in output.splitlines() if line.strip()), "")
        if name in {"ffmpeg", "ffprobe"}:
            if not first.lower().startswith(f"{name} version "):
                return None
            return first[:200]
        return first[:160]

    def find_tool(
        self,
        name: str,
        *,
        preference: str = "auto",
        custom_path: str | os.PathLike[str] | None = None,
    ) -> ToolInfo:
        if name not in self.TOOL_NAMES:
            raise ValueError(f"Unsupported tool name: {name}")
        if preference not in {"auto", "system", "managed", "custom"}:
            raise ValueError("preference must be auto, system, managed, or custom")

        if preference == "custom":
            if not custom_path:
                return ToolInfo(name, None, "missing", available=False)
            candidate = Path(custom_path).expanduser()
            if not self._is_executable(candidate):
                return ToolInfo(name, str(candidate), "missing", available=False)
            path = str(candidate.resolve())
            companion = self._ffprobe_for(path, "custom") if name == "ffmpeg" else None
            version = self._version(path, name)
            return ToolInfo(name, path, "custom", version, bool(version), companion)

        system_path = shutil.which(self.TOOL_NAMES[name][0])
        managed_candidates = [self.managed_bin_dir / binary for binary in self.TOOL_NAMES[name]]
        managed_path = next((str(p.resolve()) for p in managed_candidates if self._is_executable(p)), None)

        candidates: list[tuple[str, str]] = []
        if preference == "system":
            if system_path:
                candidates.append((system_path, "system"))
        elif preference == "managed":
            if managed_path:
                candidates.append((managed_path, "managed"))
        else:
            if system_path:
                candidates.append((system_path, "system"))
            if managed_path:
                candidates.append((managed_path, "managed"))

        if not candidates:
            return ToolInfo(name, None, "missing", available=False)

        inspected: list[ToolInfo] = []
        for path, source in candidates:
            companion = self._ffprobe_for(path, source) if name == "ffmpeg" else None
            version = self._version(path, name)
            info = ToolInfo(
                name=name,
                path=path,
                source=source,  # type: ignore[arg-type]
                version=version,
                available=bool(version),
                companion_path=companion,
            )
            inspected.append(info)
            if name != "ffmpeg" or companion or preference != "auto":
                return info
        return inspected[0]

    def _ffprobe_for(self, ffmpeg_path: str, source: str) -> str | None:
        """Accept only a sibling ffprobe with the same reported build version."""
        sibling_probe = Path(ffmpeg_path).with_name("ffprobe")
        if not self._is_executable(sibling_probe):
            return None
        ffmpeg_version = self._version(ffmpeg_path, "ffmpeg")
        ffprobe_version = self._version(str(sibling_probe), "ffprobe")
        if not ffmpeg_version or not ffprobe_version:
            return None

        def build_token(value: str) -> str | None:
            match = re.search(r"\bversion\s+(\S+)", value, re.IGNORECASE)
            return match.group(1) if match else None

        if build_token(ffmpeg_version) != build_token(ffprobe_version):
            return None
        return str(sibling_probe.resolve())

    def inspect_all(self) -> dict[str, ToolInfo]:
        return {
            "yt-dlp": self.find_tool("yt-dlp", preference=self.yt_dlp_preference),
            "ffmpeg": self.find_tool("ffmpeg", preference=self.ffmpeg_preference),
        }

    def active_tool_info(self, name: str) -> ToolInfo:
        if name == "yt-dlp":
            try:
                self.load_ytdlp_module()
                source = self._loaded_ytdlp_source or self.yt_dlp_preference
                return self.find_tool(name, preference=source)
            except Exception:
                return self.find_tool(name, preference=self.yt_dlp_preference)
        if name == "ffmpeg":
            return self.find_tool(name, preference=self.ffmpeg_preference)
        raise ValueError(f"Unsupported tool name: {name}")

    def find_js_runtimes(self) -> tuple[dict[str, str], ...]:
        """Return supported locally installed JS runtimes in preferred order."""
        candidates = (
            ("deno", "deno"),
            ("node", "node"),
            ("quickjs", "qjs"),
        )
        found: list[dict[str, str]] = []
        for runtime, executable in candidates:
            path = shutil.which(executable)
            if not path:
                continue
            version = self._js_runtime_version(path, runtime)
            if version:
                found.append({"name": runtime, "path": str(Path(path).resolve()), "version": version})
        return tuple(found)

    def _js_runtime_version(self, path: str, runtime: str) -> str | None:
        try:
            result = self._run([path, "--version"], capture_output=True, text=True, timeout=6, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        output = (result.stdout or result.stderr or "").strip()
        if result.returncode != 0 or not output:
            return None
        if runtime == "deno":
            match = re.search(r"\bdeno\s+(\d+)\.(\d+)\.(\d+)\b", output, re.IGNORECASE)
            if not match:
                return None
            version = tuple(int(part) for part in match.groups())
            return output.splitlines()[0].strip() if version >= (2, 3, 0) else None
        if runtime == "node":
            match = re.search(r"(?:^|\s)v?(\d+)\.(\d+)\.(\d+)(?:\s|$)", output)
            if not match:
                return None
            version = tuple(int(part) for part in match.groups())
            return output.splitlines()[0].strip() if version >= (22, 0, 0) else None
        if runtime == "quickjs":
            if re.search(r"quickjs[- ]ng", output, re.IGNORECASE):
                return output.splitlines()[0].strip()
            match = re.search(r"(\d{4})[-.](\d{1,2})[-.](\d{1,2})", output)
            if not match:
                return None
            year, month, day = (int(part) for part in match.groups())
            return output.splitlines()[0].strip() if (year, month, day) >= (2023, 12, 9) else None
        return None

    def js_runtime_options(self) -> dict[str, dict[str, str]]:
        """Build yt-dlp's runtime configuration without installing any runtime."""
        return {item["name"]: {"path": item["path"]} for item in self.find_js_runtimes()}

    def ytdlp_ejs_status(self) -> tuple[str | None, str | None, bool]:
        """Return installed EJS version, required exact version, and compatibility."""
        try:
            self.load_ytdlp_module()
            installed = importlib.metadata.version("yt-dlp-ejs")
        except (importlib.metadata.PackageNotFoundError, ToolSelectionError, ImportError, OSError):
            return None, None, False
        required = None
        try:
            distribution = importlib.metadata.distribution("yt-dlp")
            for requirement in distribution.requires or ():
                match = re.match(
                    r"^\s*yt-dlp-ejs\s*==\s*([A-Za-z0-9.!+_-]+)\s*(?:;\s*(.*))?$",
                    requirement, re.IGNORECASE,
                )
                if match:
                    marker = (match.group(2) or "").lower()
                    if not marker or ("extra" in marker and "default" in marker):
                        required = match.group(1)
                        break
        except importlib.metadata.PackageNotFoundError:
            pass
        return installed, required, required is None or installed == required

    def ytdlp_ejs_version(self) -> str | None:
        return self.ytdlp_ejs_status()[0]

    def _system_python_search_path(self, executable: str, expected_version: str) -> str | None:
        """Locate the matching system yt-dlp module using its launcher interpreter."""
        python_path = None
        try:
            with open(executable, "rb") as stream:
                first_line = stream.readline(512).decode("utf-8", errors="replace").strip()
            if first_line.startswith("#!"):
                command = first_line[2:].strip().split()
                if command:
                    candidate = command[0]
                    if candidate.endswith("/env") and len(command) > 1:
                        python_path = shutil.which(command[1])
                    elif Path(candidate).name.startswith("python"):
                        python_path = candidate
        except OSError:
            return None
        if not python_path or not Path(python_path).exists():
            return None
        code = (
            "import json, sys, yt_dlp; "
            "from yt_dlp.version import __version__; "
            "print(json.dumps({'version': __version__, 'file': yt_dlp.__file__, "
            "'python': list(sys.version_info[:2])}))"
        )
        try:
            result = self._run(
                [python_path, "-c", code], capture_output=True, text=True, timeout=8, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        try:
            payload = json.loads((result.stdout or "").strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            return None
        if payload.get("version") != expected_version:
            return None
        python_version = payload.get("python")
        if not isinstance(python_version, list) or tuple(python_version) != tuple(sys.version_info[:2]):
            return None
        package_file = Path(str(payload.get("file") or ""))
        if not package_file.is_file():
            return None
        return str(package_file.parent.parent)

    def load_ytdlp_module(self, *, preference: str | None = None):
        """Load the Python API that matches the selected yt-dlp executable."""
        with self._selection_lock:
            selected_preference = self._validate_preference(preference or self.yt_dlp_preference)
            preferences = ("system", "managed") if selected_preference == "auto" else (selected_preference,)
            errors: list[str] = []
            for source in preferences:
                info = self.find_tool("yt-dlp", preference=source)
                if not info.available or not info.path or not info.version:
                    errors.append(f"{source}: executable not found")
                    continue
                if (
                    self._loaded_ytdlp_module is not None
                    and self._loaded_ytdlp_source == source
                    and self._loaded_ytdlp_version == info.version
                ):
                    return self._loaded_ytdlp_module

                search_path: str | None = None
                if source == "managed":
                    if not (self.managed_python_dir / "yt_dlp" / "__init__.py").is_file():
                        errors.append("managed: Python package is not installed")
                        continue
                    search_path = str(self.managed_python_dir)
                else:
                    # Ask the interpreter behind the system launcher even when the
                    # app's Python environment cannot import yt_dlp directly.
                    search_path = self._system_python_search_path(info.path, info.version)
                    if search_path is None:
                        try:
                            spec = importlib.util.find_spec("yt_dlp")
                        except (ImportError, ValueError):
                            spec = None
                        if spec and spec.origin:
                            try:
                                import yt_dlp as current_module
                                current_version = str(current_module.version.__version__)
                                current_file = Path(current_module.__file__).resolve()
                                if current_version == info.version and self.managed_python_dir.resolve() not in current_file.parents:
                                    self._loaded_ytdlp_module = current_module
                                    self._loaded_ytdlp_source = source
                                    self._loaded_ytdlp_version = info.version
                                    return current_module
                            except Exception:
                                pass
                    if search_path is None:
                        errors.append("system: matching Python API package is not available")
                        continue

                self._clear_imported_ytdlp()
                if search_path:
                    while search_path in sys.path:
                        sys.path.remove(search_path)
                    sys.path.insert(0, search_path)
                try:
                    module = importlib.import_module("yt_dlp")
                    actual_version = str(module.version.__version__)
                    module_file = Path(module.__file__).resolve()
                    if actual_version != info.version:
                        raise ToolSelectionError(
                            f"The {source} yt-dlp executable reports {info.version}, but its Python API is {actual_version}."
                        )
                    if source == "managed" and self.managed_python_dir.resolve() not in module_file.parents:
                        raise ToolSelectionError("The managed yt-dlp API was loaded from outside the app's private directory.")
                    self._loaded_ytdlp_module = module
                    self._loaded_ytdlp_source = source
                    self._loaded_ytdlp_version = info.version
                    return module
                except Exception as exc:
                    errors.append(f"{source}: {exc}")
                    self._clear_imported_ytdlp()
                    continue
            detail = "; ".join(errors)
            raise ToolSelectionError(
                "A matching yt-dlp Python API could not be loaded. Install the app-managed copy or select a compatible system package. " + detail
            )

    def validate_tool_selection(self, name: str, preference: str) -> ToolInfo:
        """Validate an explicit source choice before it is saved in Settings."""
        selected = self._validate_preference(preference)
        if selected == "auto":
            return self.find_tool(name, preference="auto")
        if name == "yt-dlp":
            self.load_ytdlp_module(preference=selected)
            source = self._loaded_ytdlp_source or selected
            info = self.find_tool(name, preference=source)
            if not info.available:
                raise ToolSelectionError(f"The {selected} yt-dlp installation is not usable.")
            return info
        if name == "ffmpeg":
            info = self.find_tool(name, preference=selected)
            if not info.available or not info.companion_path:
                raise ToolSelectionError(
                    f"The {selected} FFmpeg installation does not have a matching ffprobe binary."
                )
            return info
        raise ValueError(f"Unsupported tool name: {name}")

    def create_ytdlp_factory(self):
        def factory(options):
            module = self.load_ytdlp_module()
            configured = dict(options)
            configured["js_runtimes"] = self.js_runtime_options()
            return module.YoutubeDL(configured)
        return factory

    def create_download_cancelled_factory(self):
        def create(message: str):
            module = self.load_ytdlp_module()
            try:
                utils = importlib.import_module("yt_dlp.utils")
                return utils.DownloadCancelled(message)
            except (ImportError, AttributeError):
                from .errors import DownloadControlRequested
                return DownloadControlRequested(message)
        return create
