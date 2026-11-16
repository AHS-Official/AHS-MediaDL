"""Qt worker for downloading and installing external media tools."""

import os
import shutil
import time
import urllib.request
import zipfile

from PyQt6.QtCore import QThread, pyqtSignal

from services.binary_manager import (
    FFMPEG_ESSENTIALS_ZIP_URL,
    YT_DLP_DOWNLOAD_URL,
    BinaryManager,
)
from utils.locales import tr
from utils.logger import logger


class BinaryDownloaderWorker(QThread):
    """
    Background worker that downloads and installs yt-dlp.exe and/or FFmpeg essentials.
    Emits progress and status updates.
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
        target_bin = BinaryManager.get_preferred_bin_dir()
        os.makedirs(target_bin, exist_ok=True)

        try:
            # 1. Download yt-dlp.exe
            if self.download_yt_dlp:
                if self.is_cancelled:
                    self.finished_signal.emit(False, tr("setup_cancelled"))
                    return
                self.progress_signal.emit(5, tr("setup_downloading_ytdlp"))
                dest_file = os.path.join(target_bin, "yt-dlp.exe")
                temp_file = dest_file + ".download"
                self._download_file(YT_DLP_DOWNLOAD_URL, temp_file, weight=30, base_pct=5)
                if os.path.exists(temp_file):
                    if os.path.exists(dest_file):
                        try:
                            os.remove(dest_file)
                        except Exception:
                            pass
                    shutil.move(temp_file, dest_file)
                self.step_finished_signal.emit("yt-dlp")

            # 2. Download FFmpeg Essentials Zip
            if self.download_ffmpeg:
                if self.is_cancelled:
                    self.finished_signal.emit(False, tr("setup_cancelled"))
                    return
                self.progress_signal.emit(35, tr("setup_downloading_ffmpeg"))
                zip_temp = os.path.join(target_bin, "ffmpeg_temp.zip")
                self._download_file(FFMPEG_ESSENTIALS_ZIP_URL, zip_temp, weight=55, base_pct=35)

                # 3. Extract ffmpeg.exe and ffprobe.exe
                self.progress_signal.emit(92, tr("setup_extracting_ffmpeg"))
                self._extract_ffmpeg_zip(zip_temp, target_bin)

                # Clean up zip
                try:
                    if os.path.exists(zip_temp):
                        os.remove(zip_temp)
                except Exception:
                    pass
                self.step_finished_signal.emit("ffmpeg")

            self.progress_signal.emit(100, tr("setup_complete"))
            self.finished_signal.emit(True, tr("setup_complete"))
        except Exception as e:
            logger.error(f"Binary setup error: {e}")
            self.finished_signal.emit(False, str(e))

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

    def _extract_ffmpeg_zip(self, zip_path: str, target_dir: str):
        """Extracts only ffmpeg.exe and ffprobe.exe from the downloaded archive."""
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                base_name = os.path.basename(member).lower()
                if base_name in ["ffmpeg.exe", "ffprobe.exe", "ffmpeg", "ffprobe"]:
                    target_dest = os.path.join(target_dir, base_name)
                    if os.path.exists(target_dest):
                        try:
                            os.remove(target_dest)
                        except Exception:
                            pass
                    with zf.open(member) as source, open(target_dest, "wb") as target:
                        shutil.copyfileobj(source, target)
