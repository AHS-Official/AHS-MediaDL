"""Qt-free parsing and phase tracking for yt-dlp download progress lines."""

import os
from collections.abc import Callable
from dataclasses import dataclass

from core.downloads.state import DownloadState
from utils.formatting import clean_ansi, parse_eta_seconds, parse_speed_to_bps

PROGRESS_PREFIX = "download-progress:"
SUBTITLE_EXTENSIONS = (".srt", ".vtt", ".ass", ".lrc")


@dataclass(frozen=True)
class ProgressUpdate:
    """Normalized progress transition emitted by parsing one yt-dlp line."""

    kind: str
    last_percent: int
    last_raw_percent: float
    download_phase: int
    finished_files_count: int
    last_update_time: float
    percent: int | None = None
    state: DownloadState | None = None
    status_key: str | None = None
    speed_str: str | None = None
    speed_bps: float | None = None
    downloaded_text: str | None = None
    eta_str: str | None = None
    eta_seconds: int | None = None
    reset_speed: bool = False


def _is_subtitle_filename(filename: str) -> bool:
    """Return True when the filename's actual extension is a subtitle format."""
    cleaned = filename.strip().lower()
    if not cleaned:
        return False
    stem, ext = os.path.splitext(cleaned)
    if ext == ".part":
        _, ext = os.path.splitext(stem)
    return ext in SUBTITLE_EXTENSIONS


def parse_download_progress_line(
    line_str: str,
    *,
    format_code: str = "",
    expected_files_count: int = 1,
    finished_files_count: int = 0,
    download_phase: int = 1,
    last_percent: int = 0,
    last_raw_percent: float = -1,
    last_update_time: float = 0.0,
    now: float = 0.0,
    ansi_cleaner: Callable[[str], str] = clean_ansi,
    speed_parser: Callable[[str], float] = parse_speed_to_bps,
) -> ProgressUpdate | None:
    """
    Parse one ``download-progress:`` line into a Qt-free ``ProgressUpdate``.

    Returns ``None`` when the line does not carry a valid progress payload.
    """
    if not isinstance(line_str, str) or not line_str.startswith(PROGRESS_PREFIX):
        return None

    raw = line_str[len(PROGRESS_PREFIX) :].strip()
    parts = raw.split("|")
    if len(parts) < 6:
        return None

    percent_str = parts[0]
    speed_clean = ansi_cleaner(parts[1]) if parts[1] != "NA" else "N/A"
    eta_clean = ansi_cleaner(parts[2]) if parts[2] != "NA" else "N/A"
    downloaded_clean = ansi_cleaner(parts[3]) if parts[3] != "NA" else "0B"
    total_clean = ansi_cleaner(parts[4]) if parts[4] != "NA" else "Unknown"
    status_clean = parts[5]

    p_clean = ansi_cleaner(percent_str).replace("%", "")
    try:
        percent_raw = float(p_clean)
    except ValueError:
        percent_raw = 0.0
    percent_raw = max(0.0, min(100.0, percent_raw))

    filename_clean = parts[6] if len(parts) > 6 else ""
    if _is_subtitle_filename(filename_clean):
        sub_percent = min(1, max(0, int(percent_raw * 0.01)))
        emit_percent = sub_percent > last_percent
        new_last_percent = sub_percent if emit_percent else last_percent
        return ProgressUpdate(
            kind="subtitle",
            percent=sub_percent if emit_percent else None,
            state=DownloadState.DOWNLOADING,
            status_key="status_downloading_subs",
            last_percent=new_last_percent,
            last_raw_percent=last_raw_percent,
            download_phase=download_phase,
            finished_files_count=finished_files_count,
            last_update_time=last_update_time,
        )

    if status_clean == "finished":
        if expected_files_count >= 2:
            finished_files_count += 1
            if finished_files_count < expected_files_count:
                new_last_percent = max(last_percent, 85)
                return ProgressUpdate(
                    kind="finished_part",
                    percent=new_last_percent,
                    reset_speed=True,
                    last_percent=new_last_percent,
                    last_raw_percent=last_raw_percent,
                    download_phase=2,
                    finished_files_count=finished_files_count,
                    last_update_time=last_update_time,
                )
        return ProgressUpdate(
            kind="finished",
            percent=99,
            state=DownloadState.PROCESSING,
            status_key="status_processing",
            reset_speed=True,
            last_percent=99,
            last_raw_percent=last_raw_percent,
            download_phase=download_phase,
            finished_files_count=finished_files_count,
            last_update_time=last_update_time,
        )

    format_code_str = str(format_code)
    is_audio = format_code_str.startswith("audio:")
    is_two_parts = not is_audio and (
        expected_files_count >= 2 or ("+" in format_code_str)
    )

    if is_two_parts:
        if finished_files_count >= 1:
            download_phase = 2
        elif download_phase == 1 and last_raw_percent > 70 and percent_raw < 30:
            download_phase = 2

    if is_audio:
        display_percent = 1 + int((percent_raw / 100.0) * 98.0)
    elif is_two_parts:
        if download_phase == 1:
            display_percent = 1 + int((percent_raw / 100.0) * 84.0)
        else:
            display_percent = 86 + int((percent_raw / 100.0) * 13.0)
    else:
        display_percent = 1 + int((percent_raw / 100.0) * 98.0)

    display_percent = max(last_percent, display_percent)
    display_percent = min(99, max(1, display_percent))

    if (now - last_update_time > 0.5) or (display_percent != last_percent):
        return ProgressUpdate(
            kind="downloading",
            percent=display_percent,
            state=DownloadState.DOWNLOADING,
            speed_str=speed_clean,
            speed_bps=speed_parser(speed_clean),
            downloaded_text=f"{downloaded_clean} / {total_clean}",
            eta_str=eta_clean,
            eta_seconds=parse_eta_seconds(eta_clean),
            last_percent=display_percent,
            last_raw_percent=percent_raw,
            download_phase=download_phase,
            finished_files_count=finished_files_count,
            last_update_time=now,
        )

    return ProgressUpdate(
        kind="throttled",
        last_percent=last_percent,
        last_raw_percent=last_raw_percent,
        download_phase=download_phase,
        finished_files_count=finished_files_count,
        last_update_time=last_update_time,
    )
