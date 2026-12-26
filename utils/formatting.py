"""Pure formatting and parsing helpers."""

import re
from typing import Any


def clean_and_shorten_title(title: str, limit: int = 150) -> str:
    """
    Cleans illegal OS filename characters from title and truncates by UTF-8
    byte length so multi-byte titles (Arabic, CJK, etc.) stay within OS limits
    with headroom for extensions and temporary yt-dlp suffixes.

    :param title: Video/audio title string.
    :param limit: Maximum allowed length in UTF-8 bytes.
    :return: Sanitized title string.
    """
    clean = re.sub(r'[\\/*?:"<>|]', "", title).strip().rstrip(".")
    if not clean or clean in {".", ".."}:
        if limit <= 0:
            return ""
        clean = "download"
    encoded = clean.encode("utf-8")
    if len(encoded) <= limit:
        return clean

    suffix = "..."
    if limit <= len(suffix):
        return encoded[: max(limit, 0)].decode("utf-8", errors="ignore")

    max_bytes = limit - len(suffix)
    truncated = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return truncated + suffix


def clean_ansi(text: Any) -> str:
    """Strips ANSI terminal escape codes from the provided text."""
    return re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", str(text)).strip()


def format_duration(duration: int | float | str | None, *, zero_as_empty: bool = False) -> str:
    """Format a duration as MM:SS or HH:MM:SS.

    Invalid values return an empty string. Callers that use zero to mean
    unknown can request an empty result with zero_as_empty=True.
    """
    try:
        seconds = max(0, int(duration or 0))
    except (TypeError, ValueError):
        return ""

    if zero_as_empty and seconds == 0:
        return ""

    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


def format_bytes(bytes_size: int | float, precision: int = 1) -> str:
    """
    Formats byte size to a human-readable string (e.g. 512 B, 1.5 KB, 24.3 MB, 1.2 GB).
    """
    if not bytes_size or bytes_size <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(bytes_size)
    unit_idx = 0
    while size >= 1024.0 and unit_idx < len(units) - 1:
        size /= 1024.0
        unit_idx += 1
    if unit_idx == 0:
        return f"{int(size)} B"
    return f"{size:.{precision}f} {units[unit_idx]}"


def parse_eta_seconds(eta_text: str | None) -> int:
    """Convert yt-dlp ETA values (MM:SS or HH:MM:SS) to seconds."""
    if not eta_text:
        return 0

    value = str(eta_text).strip()
    if value.upper() in {"N/A", "NA", "UNKNOWN", "--:--"}:
        return 0

    parts = value.split(":")
    if len(parts) not in {2, 3} or not all(part.isdigit() for part in parts):
        return 0

    values = [int(part) for part in parts]
    if len(values) == 2:
        minutes, seconds = values
        return minutes * 60 + seconds if seconds < 60 else 0

    hours, minutes, seconds = values
    if minutes >= 60 or seconds >= 60:
        return 0
    return hours * 3600 + minutes * 60 + seconds


def parse_speed_to_bps(speed_str: str) -> float:
    """Converts speed strings like '1.2MiB/s' or '500KB/s' to float bytes per second."""
    if not speed_str or speed_str in ("N/A", "NA"):
        return 0.0
    match = re.search(r"([\d.]+)\s*([KMGTP]?i?B/s)", speed_str, re.IGNORECASE)
    if not match:
        return 0.0
    val = float(match.group(1))
    unit = match.group(2).upper()
    if "G" in unit:
        return val * 1024 * 1024 * 1024
    if "M" in unit:
        return val * 1024 * 1024
    if "K" in unit:
        return val * 1024
    return val


def get_video_resolution_label(height: int) -> str:
    """Maps vertical resolution (height) to standard resolution label."""
    if height <= 144:
        return "Very Low"
    elif height <= 240:
        return "Low"
    elif height <= 360:
        return "Medium"
    elif height <= 480:
        return "Standard (SD)"
    elif height <= 720:
        return "High (HD)"
    elif height <= 1080:
        return "Full HD"
    elif height <= 1440:
        return "2K"
    elif height <= 2160:
        return "4K"
    else:
        return "8K"


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> str:
    """
    Converts a HEX color string to CSS/Qt rgba() string representation.

    :param hex_color: Hex color string (e.g. "#ffffff" or "ffffff").
    :param alpha: Opacity value between 0.0 and 1.0.
    :return: Formatted 'rgba(r, g, b, alpha)' string.
    """
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 6:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        return f"rgba({r}, {g}, {b}, {alpha})"
    return hex_color
