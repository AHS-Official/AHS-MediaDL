"""Qt workers for checking, downloading, and installing external media tools."""

import os
import shutil
import tarfile
import time
import urllib.request
import zipfile

from PyQt6.QtCore import QThread, pyqtSignal

from services.binary_manager import BinaryManager
from utils.locales import tr
from utils.logger import logger


class BinaryUpdateCheckWorker(QThread):
    """Background worker that inspects local vs online tool versions."""

    check_finished = pyqtSignal(str, object)

    def __init__(self, tool_name: str, parent=None):
        super().__init__(parent)
        self.tool_name = tool_name

    def run(self):
        local_path = BinaryManager.get_binary_path(self.tool_name)
        in_app_bin = BinaryManager.is_binary_in_app_bin(self.tool_name)
        local_version = BinaryManager.get_local_version(self.tool_name)
        supported = BinaryManager.is_auto_download_supported()

        if self.tool_name == "yt-dlp":
            remote_version = BinaryManager.get_latest_yt_dlp_version()
        else:
            remote_version = BinaryManager.get_latest_ffmpeg_version()

        comparison = (
            BinaryManager.compare_versions(local_version, remote_version)
            if remote_version is not None
            else None
        )
        self.check_finished.emit(
            self.tool_name,
            {
                "tool": self.tool_name,
                "local_path": local_path,
                "in_app_bin": in_app_bin,
                "local_version": local_version,
                "remote_version": remote_version,
                "comparison": comparison,
                "supported": supported,
            },
        )


class BinaryDownloaderWorker(QThread):
    """
    Background worker that downloads and installs yt-dlp and/or FFmpeg
    for the current operating system and CPU architecture.
    """

    progress_signal = pyqtSignal(int, str)  # percent (0-100), status text
    step_finished_signal = pyqtSignal(str)  # tool name finished
    finished_signal = pyqtSignal(bool, str)  # success, message

    def __init__(self, download_yt_dlp=True, download_ffmpeg=True, parent=None):
        super().__init__(parent)
        self.download_yt_dlp = download_yt_dlp
        self.download_ffmpeg = download_ffmpeg
        self.is_cancelled = False

    def cancel(self):
        self.is_cancelled = True

    def run(self):
        if not BinaryManager.is_auto_download_supported():
            self.finished_signal.emit(False, tr("tools_unsupported_platform"))
            return

        target_bin = BinaryManager.get_preferred_bin_dir()
        os.makedirs(target_bin, exist_ok=True)
        temp_paths: list[str] = []

        try:
            # 1. Download yt-dlp
            if self.download_yt_dlp:
                if self.is_cancelled:
                    self.finished_signal.emit(False, tr("setup_cancelled"))
                    return
                ytdlp_url = BinaryManager.get_yt_dlp_download_url()
                if not ytdlp_url:
                    self.finished_signal.emit(False, tr("tools_unsupported_platform"))
                    return
                self.progress_signal.emit(5, tr("setup_downloading_ytdlp"))
                dest_file = os.path.join(target_bin, BinaryManager.get_executable_name("yt-dlp"))
                temp_file = dest_file + ".download"
                temp_paths.append(temp_file)
                self._download_file(ytdlp_url, temp_file, weight=30, base_pct=5)
                if os.path.exists(temp_file):
                    if os.path.exists(dest_file):
                        try:
                            os.remove(dest_file)
                        except Exception:
                            pass
                    shutil.move(temp_file, dest_file)
                    BinaryManager.ensure_executable(dest_file)
                self.step_finished_signal.emit("yt-dlp")

            # 2. Download FFmpeg Archive (.zip on Windows, .tar.xz on Linux)
            if self.download_ffmpeg:
                if self.is_cancelled:
                    self.finished_signal.emit(False, tr("setup_cancelled"))
                    return
                spec = BinaryManager.get_ffmpeg_download_spec()
                if not spec:
                    self.finished_signal.emit(False, tr("tools_unsupported_platform"))
                    return
                ffmpeg_url, archive_type = spec
                self.progress_signal.emit(35, tr("setup_downloading_ffmpeg"))
                archive_temp = os.path.join(target_bin, f"ffmpeg_temp.{archive_type}")
                temp_paths.append(archive_temp)
                self._download_file(ffmpeg_url, archive_temp, weight=55, base_pct=35)

                # 3. Extract ffmpeg and ffprobe
                self.progress_signal.emit(92, tr("setup_extracting_ffmpeg"))
                self._extract_ffmpeg_archive(archive_temp, archive_type, target_bin)
                self.step_finished_signal.emit("ffmpeg")

            self.progress_signal.emit(100, tr("setup_complete"))
            self.finished_signal.emit(True, tr("setup_complete"))
        except Exception as e:
            if str(e) == "DOWNLOAD_CANCELLED":
                self.finished_signal.emit(False, tr("setup_cancelled"))
            else:
                logger.error(f"Binary setup error: {e}")
                self.finished_signal.emit(False, str(e))
        finally:
            for temp_path in temp_paths:
                try:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                except Exception:
                    pass

    def _download_file(self, url: str, target_path: str, weight: int, base_pct: int):
        """Downloads a URL with progress reporting."""
        headers = {"User-Agent": "Mozilla/5.0"}
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            total_size = int(resp.headers.get("content-length", 0))
            downloaded = 0
            block_size = 64 * 1024  # 64 KB
            start_time = time.time()
            with open(target_path, "wb") as f:
                while True:
                    if self.is_cancelled:
                        raise Exception("DOWNLOAD_CANCELLED")
                    chunk = resp.read(block_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_size > 0:
                        file_ratio = downloaded / total_size
                        current_pct = int(base_pct + file_ratio * weight)
                        elapsed = time.time() - start_time
                        speed_mb = (downloaded / (1024 * 1024)) / (elapsed if elapsed > 0 else 1)
                        mb_down = downloaded / (1024 * 1024)
                        mb_total = total_size / (1024 * 1024)
                        status_str = tr("setup_download_progress").format(
                            downloaded=mb_down, total=mb_total, speed=speed_mb
                        )
                        self.progress_signal.emit(min(95, current_pct), status_str)

    def _extract_ffmpeg_archive(self, archive_path: str, archive_type: str, target_dir: str):
        """Extract ffmpeg and ffprobe from a zip or tar.xz archive."""
        if archive_type == "tar.xz":
            self._extract_ffmpeg_tar(archive_path, target_dir)
        else:
            self._extract_ffmpeg_zip(archive_path, target_dir)

    @staticmethod
    def _expected_ffmpeg_names() -> set[str]:
        return {
            BinaryManager.get_executable_name("ffmpeg").lower(),
            BinaryManager.get_executable_name("ffprobe").lower(),
        }

    def _extract_ffmpeg_zip(self, zip_path: str, target_dir: str):
        """Extracts only ffmpeg and ffprobe from a downloaded zip archive."""
        expected = self._expected_ffmpeg_names()
        extracted: set[str] = set()
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                base_name = os.path.basename(member).lower()
                if base_name in expected:
                    target_dest = os.path.join(target_dir, base_name)
                    if os.path.exists(target_dest):
                        try:
                            os.remove(target_dest)
                        except Exception:
                            pass
                    with zf.open(member) as source, open(target_dest, "wb") as target:
                        shutil.copyfileobj(source, target)
                    BinaryManager.ensure_executable(target_dest)
                    extracted.add(base_name)
        if not extracted:
            raise RuntimeError("FFmpeg binaries were not found inside archive")

    def _extract_ffmpeg_tar(self, tar_path: str, target_dir: str):
        """Extracts only ffmpeg and ffprobe from a downloaded .tar.xz archive."""
        expected = self._expected_ffmpeg_names()
        extracted: set[str] = set()
        with tarfile.open(tar_path, "r:xz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                base_name = os.path.basename(member.name).lower()
                if base_name in expected:
                    source = tf.extractfile(member)
                    if source is None:
                        continue
                    target_dest = os.path.join(target_dir, base_name)
                    if os.path.exists(target_dest):
                        try:
                            os.remove(target_dest)
                        except Exception:
                            pass
                    with source, open(target_dest, "wb") as target:
                        shutil.copyfileobj(source, target)
                    BinaryManager.ensure_executable(target_dest)
                    extracted.add(base_name)
        if not extracted:
            raise RuntimeError("FFmpeg binaries were not found inside archive")
