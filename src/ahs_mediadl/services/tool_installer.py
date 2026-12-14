"""Consent-gated downloads and installation of app-managed media tools."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Callable
from urllib.error import URLError
from urllib.request import Request, urlopen
import zipfile

from .tools_manager import ToolsManager


ProgressCallback = Callable[[int, int], None]


@dataclass(frozen=True, slots=True)
class ToolArtifact:
    tool: str
    version: str
    filename: str
    url: str
    size: int
    sha256: str
    package_type: str
    source_url: str
    python_dependencies: tuple["ToolArtifact", ...] = ()


class ToolInstallError(RuntimeError):
    """Raised when an update artifact cannot be safely installed."""


class ToolInstaller:
    """Resolve official/recommended artifacts and install them privately.

    No download or installation is possible unless ``approved=True`` is passed
    by the caller after an explicit consent dialog.
    """

    PYPI_JSON = "https://pypi.org/pypi/yt-dlp/json"
    FFMPEG_RELEASES_API = "https://api.github.com/repos/FFmpeg-Builds/FFmpeg-Builds/releases/latest"
    FFMPEG_PROJECT_DOWNLOADS = "https://ffmpeg.org/download.html"
    FFMPEG_BUILDS_REPOSITORY = "https://github.com/FFmpeg-Builds/FFmpeg-Builds"
    MAX_YTDLP_WHEEL = 32 * 1024 * 1024
    MAX_EJS_WHEEL = 24 * 1024 * 1024
    MAX_EXTRACTED_WHEEL = 128 * 1024 * 1024
    MAX_FFMPEG_ARCHIVE = 400 * 1024 * 1024

    def __init__(
        self,
        tools_manager: ToolsManager | None = None,
        *,
        opener=urlopen,
        command_runner=subprocess.run,
        python_executable: str | None = None,
    ) -> None:
        self.tools_manager = tools_manager or ToolsManager()
        self.opener = opener
        self.command_runner = command_runner
        self.python_executable = python_executable or sys.executable

    @staticmethod
    def _request(url: str, *, accept: str = "*/*") -> Request:
        return Request(
            url,
            headers={
                "User-Agent": "AHS-MediaDL-ToolsManager/1.0",
                "Accept": accept,
            },
        )

    def _read_json(self, url: str) -> dict:
        with self.opener(self._request(url, accept="application/json"), timeout=25) as response:
            payload = response.read(8 * 1024 * 1024 + 1)
        if len(payload) > 8 * 1024 * 1024:
            raise ToolInstallError("The update metadata response is unexpectedly large.")
        try:
            parsed = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ToolInstallError("The update server returned invalid metadata.") from exc
        if not isinstance(parsed, dict):
            raise ToolInstallError("The update server returned an unsupported response.")
        return parsed

    def _read_text(self, url: str, limit: int = 2 * 1024 * 1024) -> str:
        with self.opener(self._request(url, accept="text/plain"), timeout=25) as response:
            payload = response.read(limit + 1)
        if len(payload) > limit:
            raise ToolInstallError("The checksum file is unexpectedly large.")
        return payload.decode("utf-8", errors="strict")

    def latest_ytdlp(self) -> ToolArtifact:
        data = self._read_json(self.PYPI_JSON)
        info = data.get("info") or {}
        version = str(info.get("version") or "").strip()
        if not version or not re.fullmatch(r"[A-Za-z0-9.!+_-]+", version):
            raise ToolInstallError("PyPI did not provide a valid yt-dlp version.")
        ejs_version = self._required_ejs_version(info.get("requires_dist") or [])
        if not ejs_version:
            raise ToolInstallError(
                "The current yt-dlp release metadata does not identify its matching yt-dlp-ejs dependency. "
                "The app will not install an incomplete YouTube tool bundle."
            )
        main = self._pypi_wheel_artifact("yt-dlp", version, max_size=self.MAX_YTDLP_WHEEL)
        ejs = self._pypi_wheel_artifact(
            "yt-dlp-ejs", ejs_version, max_size=self.MAX_EJS_WHEEL
        )
        return ToolArtifact(
            tool=main.tool, version=main.version, filename=main.filename, url=main.url,
            size=main.size, sha256=main.sha256, package_type=main.package_type,
            source_url=main.source_url, python_dependencies=(ejs,),
        )

    @staticmethod
    def _required_ejs_version(requirements) -> str | None:
        if not isinstance(requirements, list):
            return None
        pattern = re.compile(r"^\s*yt-dlp-ejs\s*==\s*([A-Za-z0-9.!+_-]+)\s*(?:;\s*(.*))?$", re.IGNORECASE)
        for requirement in requirements:
            if not isinstance(requirement, str):
                continue
            match = pattern.match(requirement)
            if not match:
                continue
            marker = (match.group(2) or "").lower()
            if marker and ("extra" not in marker or "default" not in marker):
                continue
            return match.group(1)
        return None

    def _pypi_wheel_artifact(self, package: str, version: str, *, max_size: int) -> ToolArtifact:
        data = self._read_json(f"https://pypi.org/pypi/{package}/{version}/json")
        info = data.get("info") or {}
        actual_version = str(info.get("version") or "").strip()
        if actual_version != version:
            raise ToolInstallError(f"PyPI returned an unexpected {package} version.")
        releases = data.get("urls") or []
        wheel = next(
            (item for item in releases if isinstance(item, dict) and str(item.get("filename", "")).endswith("-py3-none-any.whl")),
            None,
        )
        if not isinstance(wheel, dict):
            raise ToolInstallError(f"PyPI did not provide a universal Python wheel for {package}.")
        size = int(wheel.get("size") or 0)
        digest = str((wheel.get("digests") or {}).get("sha256") or "").lower()
        url = str(wheel.get("url") or "")
        filename = str(wheel.get("filename") or "")
        if (
            not url.startswith("https://files.pythonhosted.org/")
            or not filename
            or Path(filename).name != filename
            or size <= 0
        ):
            raise ToolInstallError(f"The {package} package metadata is incomplete or untrusted.")
        if size > max_size or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ToolInstallError(f"The {package} wheel failed metadata validation.")
        return ToolArtifact(
            tool=package, version=version, filename=filename, url=url, size=size, sha256=digest,
            package_type="wheel", source_url=f"https://pypi.org/pypi/{package}/{version}/json",
        )

    def latest_ffmpeg(self) -> ToolArtifact:
        machine = platform.machine().lower()
        if machine in {"x86_64", "amd64"}:
            target = "linux64"
        elif machine in {"aarch64", "arm64"}:
            target = "linuxarm64"
        else:
            raise ToolInstallError(f"App-managed FFmpeg is not currently available for {machine or 'this architecture'}.")

        release = self._read_json(self.FFMPEG_RELEASES_API)
        assets = release.get("assets") or []
        pattern = re.compile(
            rf"^ffmpeg-n(?P<version>\d+(?:\.\d+){{1,2}})-(?P<build>\d+)-g(?P<commit>[0-9a-f]+)-{target}-lgpl-(?P<branch>\d+\.\d+)\.tar\.xz$",
            re.IGNORECASE,
        )
        candidates: list[tuple[tuple[int, ...], tuple[int, ...], dict, re.Match]] = []
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "")
            match = pattern.match(name)
            if not match:
                continue
            version_key = tuple(int(part) for part in match.group("version").split("."))
            branch_key = tuple(int(part) for part in match.group("branch").split("."))
            candidates.append((branch_key, version_key, asset, match))
        if not candidates:
            raise ToolInstallError(
                "No supported stable LGPL FFmpeg build was found in the latest published build release."
            )
        candidates.sort(key=lambda item: (item[0], item[1], int(item[2].get("size") or 0)), reverse=True)
        _branch, _version_key, asset, match = candidates[0]
        filename = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        size = int(asset.get("size") or 0)
        digest = str(asset.get("digest") or "").removeprefix("sha256:").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            checksum_asset = next((item for item in assets if item.get("name") == "checksums.sha256"), None)
            if not isinstance(checksum_asset, dict):
                raise ToolInstallError("The FFmpeg release does not provide a checksum manifest.")
            checksum_text = self._read_text(str(checksum_asset.get("browser_download_url") or ""))
            digest = self._find_checksum(checksum_text, filename)
        if not url.startswith("https://github.com/") or size <= 0:
            raise ToolInstallError("The FFmpeg release metadata is incomplete.")
        if size > self.MAX_FFMPEG_ARCHIVE or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ToolInstallError("The FFmpeg archive failed metadata validation.")
        version = f"n{match.group('version')}-{match.group('build')}-g{match.group('commit')}"
        return ToolArtifact(
            tool="ffmpeg", version=version, filename=filename, url=url,
            size=size, sha256=digest, package_type="tar.xz", source_url=self.FFMPEG_BUILDS_REPOSITORY,
        )

    @staticmethod
    def _find_checksum(text: str, filename: str) -> str:
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            pieces = stripped.split()
            if len(pieces) >= 2 and pieces[-1].lstrip("*") == filename:
                digest = pieces[0].lower()
                if re.fullmatch(r"[0-9a-f]{64}", digest):
                    return digest
        raise ToolInstallError(f"The FFmpeg checksum manifest has no entry for {filename}.")

    def check_latest(self, tool: str) -> ToolArtifact:
        if tool == "yt-dlp":
            return self.latest_ytdlp()
        if tool == "ffmpeg":
            return self.latest_ffmpeg()
        raise ValueError(f"Unsupported tool: {tool}")

    def install_managed(
        self,
        artifact: ToolArtifact,
        *,
        approved: bool = False,
        progress: ProgressCallback | None = None,
        cancel_event=None,
    ) -> str:
        if approved is not True:
            raise PermissionError("Explicit user approval is required before downloading tools.")
        if artifact.tool not in {"yt-dlp", "ffmpeg"}:
            raise ValueError(f"Unsupported tool: {artifact.tool}")

        if artifact.tool == "ffmpeg" and artifact.python_dependencies:
            raise ToolInstallError("FFmpeg artifacts cannot include Python package dependencies.")
        if artifact.tool == "yt-dlp":
            for dependency in artifact.python_dependencies:
                if dependency.tool != "yt-dlp-ejs" or dependency.package_type != "wheel":
                    raise ToolInstallError("The yt-dlp companion dependency metadata is invalid.")
        root = self.tools_manager.managed_bin_dir.parent
        root.mkdir(parents=True, exist_ok=True)
        artifacts = (artifact, *artifact.python_dependencies)
        total_size = sum(item.size for item in artifacts)
        if total_size <= 0 or total_size > self.MAX_FFMPEG_ARCHIVE:
            raise ToolInstallError("The combined tool download exceeds the allowed size.")
        with tempfile.TemporaryDirectory(prefix=f"ahs-{artifact.tool}-", dir=root) as temp_name:
            temp = Path(temp_name)
            archives: dict[str, Path] = {}
            offset = 0
            for item in artifacts:
                if Path(item.filename).name != item.filename:
                    raise ToolInstallError("The package filename is invalid.")
                archive = temp / item.filename

                def report(done, item_total, *, base=offset):
                    if progress is not None:
                        progress(min(total_size, base + done), total_size)

                self._download(item, archive, progress=report if progress is not None else None, cancel_event=cancel_event)
                digest = self._sha256(archive)
                if digest != item.sha256:
                    raise ToolInstallError(f"The downloaded {item.tool} file failed SHA-256 verification and was not installed.")
                archives[item.tool] = archive
                offset += item.size
            if artifact.tool == "yt-dlp":
                return self._install_ytdlp_wheel(
                    archives["yt-dlp"], artifact,
                    dependency_archives={name: path for name, path in archives.items() if name != "yt-dlp"},
                )
            return self._install_ffmpeg_archive(archives["ffmpeg"], artifact, temp)

    def _download(self, artifact: ToolArtifact, destination: Path, *, progress=None, cancel_event=None) -> None:
        request = self._request(artifact.url)
        try:
            response_context = self.opener(request, timeout=45)
            with response_context as response, destination.open("wb") as output:
                header_size = int(response.headers.get("Content-Length") or 0)
                total = header_size or artifact.size
                downloaded = 0
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise ToolInstallError("The tool download was cancelled.")
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > artifact.size or downloaded > self.MAX_FFMPEG_ARCHIVE:
                        raise ToolInstallError("The downloaded file exceeded its declared size.")
                    output.write(chunk)
                    if progress is not None:
                        progress(downloaded, total)
                output.flush()
                os.fsync(output.fileno())
        except (OSError, URLError, TimeoutError) as exc:
            raise ToolInstallError(f"Unable to download {artifact.tool}: {exc}") from exc
        actual_size = destination.stat().st_size
        if actual_size != artifact.size:
            raise ToolInstallError(
                f"The downloaded size does not match the release metadata ({actual_size} != {artifact.size})."
            )
        if progress is not None:
            progress(actual_size, actual_size)

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _safe_wheel_name(name: str, package_root: str) -> bool:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            return False
        dist_prefixes = {package_root + "-", package_root.replace("_", "-") + "-"}
        return path.parts[0] == package_root or (
            any(path.parts[0].startswith(prefix) for prefix in dist_prefixes)
            and path.parts[0].endswith(".dist-info")
        )

    def _install_ytdlp_wheel(
        self, archive: Path, artifact: ToolArtifact, *, dependency_archives: dict[str, Path] | None = None
    ) -> str:
        manager = self.tools_manager
        package_root = manager.managed_python_dir
        package_root.parent.mkdir(parents=True, exist_ok=True)
        stage = package_root.parent / f".yt-dlp-stage-{os.getpid()}-{time.time_ns()}"
        backup = package_root.parent / f".yt-dlp-backup-{os.getpid()}-{time.time_ns()}"
        stage.mkdir(mode=0o700)
        old_wrapper = manager.managed_bin_dir / "yt-dlp"
        package_backup_created = False
        package_installed = False
        wrapper_backup = None
        if old_wrapper.exists():
            wrapper_backup = stage.parent / f".yt-dlp-wrapper-backup-{os.getpid()}-{time.time_ns()}"
            shutil.copy2(old_wrapper, wrapper_backup)

        try:
            package_roots = {"yt-dlp": "yt_dlp", "yt-dlp-ejs": "yt_dlp_ejs"}
            wheel_inputs = [("yt-dlp", archive)]
            for dependency_name, dependency_archive in (dependency_archives or {}).items():
                if dependency_name not in package_roots:
                    raise ToolInstallError(f"Unsupported Python companion package: {dependency_name}.")
                wheel_inputs.append((dependency_name, dependency_archive))
            for package_name, wheel_path in wheel_inputs:
                package_root_name = package_roots[package_name]
                with zipfile.ZipFile(wheel_path) as wheel:
                    names = wheel.namelist()
                    selected = [name for name in names if self._safe_wheel_name(name, package_root_name)]
                    if not any(name.startswith(package_root_name + "/") for name in selected):
                        raise ToolInstallError(f"The downloaded {package_name} wheel does not contain its Python package.")
                    for name in selected:
                        member = PurePosixPath(name)
                        target = stage.joinpath(*member.parts)
                        if name.endswith("/"):
                            target.mkdir(parents=True, exist_ok=True)
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with wheel.open(name) as src, target.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
            if not (stage / "yt_dlp" / "__init__.py").is_file():
                raise ToolInstallError("The downloaded yt-dlp package is incomplete.")
            if "yt-dlp-ejs" in (dependency_archives or {}) and not (stage / "yt_dlp_ejs").is_dir():
                raise ToolInstallError("The downloaded yt-dlp-ejs package is incomplete.")
            expected_ejs = next(
                (item.version for item in artifact.python_dependencies if item.tool == "yt-dlp-ejs"), None
            )
            self._verify_python_package(stage, artifact.version, expected_ejs=expected_ejs)

            if package_root.exists():
                os.replace(package_root, backup)
                package_backup_created = True
            os.replace(stage, package_root)
            package_installed = True
            manager.managed_bin_dir.mkdir(parents=True, exist_ok=True)
            if not Path(self.python_executable).is_file() or not os.access(self.python_executable, os.X_OK):
                raise ToolInstallError("The active Python interpreter is not an executable file.")
            launcher_code = (
                "import runpy, sys\n"
                f"sys.path.insert(0, {str(package_root)!r})\n"
                "runpy.run_module('yt_dlp', run_name='__main__')\n"
            )
            # Keep the kernel shebang free of the interpreter path: project and
            # virtual-environment paths may contain spaces or non-ASCII chars.
            script = (
                "#!/bin/sh\n"
                f"exec {shlex.quote(self.python_executable)} -c {shlex.quote(launcher_code)} \"$@\"\n"
            )
            self._atomic_write_executable(old_wrapper, script.encode("utf-8"))
            result = self.command_runner(
                [str(old_wrapper), "--version"], capture_output=True, text=True, timeout=15, check=False
            )
            detected = (result.stdout or result.stderr or "").strip().splitlines()
            if result.returncode != 0 or not detected or detected[0].strip() != artifact.version:
                raise ToolInstallError("The installed yt-dlp launcher failed its version verification.")
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            if wrapper_backup and wrapper_backup.exists():
                try:
                    wrapper_backup.unlink()
                except OSError:
                    pass
            return str(old_wrapper)
        except Exception:
            if package_installed and package_root.exists():
                shutil.rmtree(package_root, ignore_errors=True)
            if package_backup_created and backup.exists():
                os.replace(backup, package_root)
            if wrapper_backup and wrapper_backup.exists():
                os.replace(wrapper_backup, old_wrapper)
            elif old_wrapper.exists() and not wrapper_backup:
                old_wrapper.unlink()
            raise
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def _verify_python_package(
        self, package_root: Path, expected_version: str, *, expected_ejs: str | None = None
    ) -> None:
        env = os.environ.copy()
        previous = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(package_root) + (os.pathsep + previous if previous else "")
        code = (
            "import importlib.metadata, json, yt_dlp; "
            "payload = {'yt_dlp': yt_dlp.version.__version__}; "
            "\ntry: payload['yt_dlp_ejs'] = importlib.metadata.version('yt-dlp-ejs')"
            "\nexcept importlib.metadata.PackageNotFoundError: payload['yt_dlp_ejs'] = None"
            "\nprint(json.dumps(payload))"
        )
        result = self.command_runner(
            [self.python_executable, "-c", code], capture_output=True, text=True,
            timeout=20, check=False, env=env,
        )
        lines = (result.stdout or "").strip().splitlines()
        if result.returncode != 0 or not lines:
            raise ToolInstallError("The downloaded yt-dlp Python package failed its import/version check.")
        try:
            versions = json.loads(lines[-1])
        except json.JSONDecodeError as exc:
            raise ToolInstallError("The downloaded Python packages returned invalid verification output.") from exc
        if versions.get("yt_dlp") != expected_version:
            raise ToolInstallError("The downloaded yt-dlp Python package failed its version check.")
        if expected_ejs and versions.get("yt_dlp_ejs") != expected_ejs:
            raise ToolInstallError("The yt-dlp-ejs companion package does not match the selected yt-dlp release.")

    @staticmethod
    def _atomic_write_executable(path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
        try:
            with temporary.open("wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.chmod(0o755)
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def _install_ffmpeg_archive(self, archive: Path, artifact: ToolArtifact, temp: Path) -> str:
        extracted: dict[str, Path] = {}
        try:
            with tarfile.open(archive, mode="r:xz") as bundle:
                for member in bundle.getmembers():
                    if not member.isfile():
                        continue
                    parts = PurePosixPath(member.name).parts
                    if len(parts) < 2 or parts[-2] != "bin" or parts[-1] not in {"ffmpeg", "ffprobe"}:
                        continue
                    source = bundle.extractfile(member)
                    if source is None:
                        continue
                    output = temp / parts[-1]
                    with source, output.open("wb") as stream:
                        shutil.copyfileobj(source, stream)
                    output.chmod(0o755)
                    extracted[parts[-1]] = output
            if set(extracted) != {"ffmpeg", "ffprobe"}:
                raise ToolInstallError("The FFmpeg archive does not contain both ffmpeg and ffprobe binaries.")
            reported_versions: dict[str, str] = {}
            for name in ("ffmpeg", "ffprobe"):
                result = self.command_runner(
                    [str(extracted[name]), "-version"], capture_output=True, text=True, timeout=10, check=False
                )
                output = (result.stdout or result.stderr or "").strip()
                first_line = next((line.strip() for line in output.splitlines() if line.strip()), "")
                version_match = re.search(r"\bversion\s+(\S+)", first_line, re.IGNORECASE)
                if result.returncode != 0 or not version_match:
                    raise ToolInstallError(f"The extracted {name} binary failed its executable/version check.")
                reported_versions[name] = version_match.group(1)
            if reported_versions["ffmpeg"] != reported_versions["ffprobe"]:
                raise ToolInstallError("The FFmpeg archive contains mismatched ffmpeg and ffprobe versions.")
            if reported_versions["ffmpeg"] != artifact.version:
                raise ToolInstallError(
                    f"The FFmpeg binary version {reported_versions['ffmpeg']} does not match the verified release {artifact.version}."
                )

            target_dir = self.tools_manager.managed_bin_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            backups: dict[str, Path] = {}
            replaced: list[str] = []
            try:
                for name in ("ffmpeg", "ffprobe"):
                    target = target_dir / name
                    if target.exists() or target.is_symlink():
                        backup = temp / f"{name}.previous"
                        os.replace(target, backup)
                        backups[name] = backup
                    os.replace(extracted[name], target)
                    replaced.append(name)
                manager_info = self.tools_manager.find_tool("ffmpeg", preference="managed")
                if not manager_info.available or not manager_info.companion_path:
                    raise ToolInstallError("The installed FFmpeg pair did not pass discovery verification.")
                return str(target_dir / "ffmpeg")
            except Exception:
                for name in reversed(replaced):
                    target = target_dir / name
                    if target.exists():
                        target.unlink()
                for name, backup in backups.items():
                    if backup.exists():
                        os.replace(backup, target_dir / name)
                raise
        except (tarfile.TarError, OSError) as exc:
            if isinstance(exc, ToolInstallError):
                raise
            raise ToolInstallError(f"Unable to safely unpack FFmpeg: {exc}") from exc
