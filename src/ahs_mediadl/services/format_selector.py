"""Deterministic resolution and yt-dlp media-format selection helpers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import math
import re
from typing import Any

from ..ui.i18n import _

from .errors import FormatSelectionError


RESOLUTION_BANDS: dict[int, tuple[int, int]] = {
    144: (0, 144),
    240: (145, 240),
    360: (241, 360),
    480: (361, 480),
    720: (481, 720),
    1080: (721, 1080),
    1440: (1081, 1440),
    2160: (1441, 2160),
    4320: (2161, 4320),
}


@dataclass(frozen=True, slots=True)
class MediaFormat:
    """A normalized, display-ready snapshot of one yt-dlp format entry.

    The model deliberately preserves the source format ID and the useful
    technical fields without collapsing formats that share a resolution.
    ``filesize_approx`` remains separate from ``filesize`` so the UI can mark
    estimates accurately.
    """

    format_id: str
    ext: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str | None = None
    acodec: str | None = None
    tbr: float | None = None
    vbr: float | None = None
    abr: float | None = None
    filesize: int | None = None
    filesize_approx: int | None = None
    format_note: str | None = None
    dynamic_range: str | None = None
    audio_channels: int | None = None
    sample_rate: int | None = None
    language: str | None = None

    @property
    def has_video(self) -> bool:
        return _stream_is_present(self.vcodec)

    @property
    def has_audio(self) -> bool:
        return _stream_is_present(self.acodec)

    @property
    def is_progressive(self) -> bool:
        """Whether this single source format already contains both streams."""
        return self.has_video and self.has_audio

    @property
    def resolution(self) -> str | None:
        if self.width and self.height:
            return f"{self.width}×{self.height}"
        if self.height:
            return f"{self.height}p"
        return None

    @property
    def size_bytes(self) -> int | None:
        """Exact size when known, otherwise yt-dlp's approximate size."""
        return self.filesize if self.filesize is not None else self.filesize_approx

    @property
    def size_is_approximate(self) -> bool:
        return self.filesize is None and self.filesize_approx is not None

    @property
    def bitrate_kbps(self) -> float | None:
        """Best available stream bitrate in yt-dlp's kbps units."""
        if self.has_video:
            return self.vbr or self.tbr
        return self.abr or self.tbr


@dataclass(frozen=True, slots=True)
class FormatChoice:
    """Legacy compact choice used by quick and playlist quality selection."""

    format_id: str
    height: int
    ext: str | None
    bitrate: float
    progressive: bool

    @property
    def label(self) -> str:
        return f"{self.height}p"


def _stream_is_present(codec: str | None) -> bool:
    return bool(codec and str(codec).strip().lower() != "none")


def _optional_text(value: Any, *, lower: bool = False) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    if not result:
        return None
    return result.lower() if lower else result


def _optional_number(value: Any, *, integer: bool = False,
                     allow_zero: bool = False) -> int | float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    if number < 0 or (number == 0 and not allow_zero):
        return None
    if integer:
        return int(number)
    return number


def _media_format(raw: dict[str, Any]) -> MediaFormat | None:
    raw_id = raw.get("format_id")
    if raw_id is None or not str(raw_id).strip():
        return None
    format_id = str(raw_id).strip()
    # Format IDs are inserted into yt-dlp's selector grammar. Keep the same
    # conservative character set used for caller-supplied IDs so metadata
    # cannot inject selector operators such as '+', '/', or filter brackets.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", format_id):
        return None

    return MediaFormat(
        format_id=format_id,
        ext=_optional_text(raw.get("ext"), lower=True),
        width=_optional_number(raw.get("width"), integer=True),
        height=_optional_number(raw.get("height"), integer=True),
        fps=_optional_number(raw.get("fps")),
        vcodec=_optional_text(raw.get("vcodec")),
        acodec=_optional_text(raw.get("acodec")),
        tbr=_optional_number(raw.get("tbr")),
        vbr=_optional_number(raw.get("vbr")),
        abr=_optional_number(raw.get("abr")),
        filesize=_optional_number(raw.get("filesize"), integer=True, allow_zero=True),
        filesize_approx=_optional_number(
            raw.get("filesize_approx"), integer=True, allow_zero=True
        ),
        format_note=_optional_text(raw.get("format_note")),
        dynamic_range=_optional_text(raw.get("dynamic_range")),
        audio_channels=_optional_number(raw.get("audio_channels"), integer=True),
        sample_rate=_optional_number(raw.get("asr"), integer=True),
        language=_optional_text(raw.get("language")),
    )


def _all_media_formats(info: dict[str, Any] | None) -> list[MediaFormat]:
    if not isinstance(info, dict):
        return []
    raw_formats = info.get("formats") or ()
    if not isinstance(raw_formats, Iterable) or isinstance(raw_formats, (str, bytes, dict)):
        return []

    parsed: list[MediaFormat] = []
    for raw in raw_formats:
        if not isinstance(raw, dict):
            continue
        item = _media_format(raw)
        if item is not None:
            parsed.append(item)
    return parsed


def get_available_video_formats(info: dict[str, Any] | None) -> tuple[MediaFormat, ...]:
    """Return every format containing video, including progressive formats.

    Formats at the same resolution are intentionally retained independently:
    different codecs, frame rates, containers, or bitrates can represent
    meaningfully different user choices.
    """
    formats = [item for item in _all_media_formats(info) if item.has_video]
    formats.sort(key=lambda item: (
        -(item.height or 0),
        -(item.width or 0),
        -(item.fps or 0),
        -(item.vbr or item.tbr or 0),
        item.ext or "",
        item.format_id,
    ))
    return tuple(formats)


def get_available_audio_formats(info: dict[str, Any] | None) -> tuple[MediaFormat, ...]:
    """Return standalone audio formats, ordered from highest to lowest quality.

    Progressive formats are exposed through ``get_available_video_formats``;
    listing them again as independent audio tracks could cause a second audio
    stream to be muxed when a user selects both dropdowns.
    """
    formats = [
        item for item in _all_media_formats(info)
        if item.has_audio and not item.has_video
    ]
    formats.sort(key=lambda item: (
        -(item.abr or item.tbr or 0),
        -(item.sample_rate or 0),
        -(item.audio_channels or 0),
        item.ext or "",
        item.format_id,
    ))
    return tuple(formats)


def _format_size(size_bytes: int | None, *, approximate: bool = False) -> str | None:
    """Format a byte count for a compact source-format label."""
    if size_bytes is None:
        return None
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            rendered = f"{value:.1f} {unit}"
            return f"~{rendered}" if approximate else rendered
        value /= 1024
    return None


def format_option_label(item: MediaFormat, *, media_kind: str) -> str:
    """Return a detailed, human-readable label for one source format.

    The label keeps the technical details users need to distinguish formats
    that share a resolution: codec, FPS/bitrate, container, size, and ID.
    Missing metadata is omitted rather than displayed as misleading zeros.
    """
    parts: list[str] = []
    kind = str(media_kind).strip().lower()

    if kind == "video":
        if item.resolution:
            parts.append(item.resolution)
        codec = item.vcodec
        if codec:
            parts.append(codec.upper())
        if item.fps is not None:
            parts.append(f"{item.fps:g} FPS")
        bitrate = item.vbr or item.tbr
        if bitrate is not None:
            parts.append(f"{bitrate:g} kbps")
        if item.dynamic_range:
            parts.append(item.dynamic_range)
        if item.format_note and item.format_note.lower() not in {
            str(item.height or "").lower(),
            f"{item.height}p".lower() if item.height else "",
        }:
            parts.append(item.format_note)
        if item.is_progressive:
            parts.append(_("فيديو + صوت مدمج"))
    elif kind == "audio":
        if item.acodec:
            parts.append(item.acodec.upper())
        bitrate = item.abr or item.tbr
        if bitrate is not None:
            parts.append(f"{bitrate:g} kbps")
        if item.sample_rate is not None:
            parts.append(f"{item.sample_rate / 1000:g} kHz")
        if item.audio_channels is not None:
            parts.append(f"{item.audio_channels} ch")
        if item.language:
            parts.append(item.language)
    else:
        raise ValueError("media_kind must be 'video' or 'audio'.")

    if item.ext:
        parts.append(item.ext.upper())
    size_label = _format_size(
        item.size_bytes, approximate=item.size_is_approximate
    )
    if size_label:
        parts.append(size_label)
    parts.append(f"ID {item.format_id}")
    return " • ".join(parts)


def _selector_part(value: MediaFormat | str | None, *, media_kind: str) -> str | None:
    if value is None:
        return None

    if isinstance(value, MediaFormat):
        if media_kind == "video" and not value.has_video:
            raise FormatSelectionError("The selected format does not contain a video stream.")
        if media_kind == "audio" and (not value.has_audio or value.has_video):
            raise FormatSelectionError("The selected format is not a standalone audio format.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value.format_id):
            raise FormatSelectionError(f"Invalid {media_kind} format ID: {value.format_id!r}")
        return value.format_id

    if not isinstance(value, str) or not value.strip():
        raise FormatSelectionError(f"Invalid {media_kind} format selection.")
    selection = value.strip().lower()
    if selection in {"best", "worst"}:
        return f"{selection}{media_kind}"

    # Format IDs are inserted into yt-dlp's selector grammar. Reject selector
    # operators and whitespace rather than allowing a malformed expression.
    format_id = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", format_id):
        raise FormatSelectionError(f"Invalid {media_kind} format ID: {format_id!r}")
    return format_id


def build_format_selector(
    video_format: MediaFormat | str | None = None,
    audio_format: MediaFormat | str | None = None,
) -> str:
    """Build a yt-dlp selector for an explicit video/audio choice.

    ``None`` disables that stream, while the strings ``best`` and ``worst``
    map to yt-dlp's corresponding stream-specific selectors. A concrete
    ``MediaFormat`` carries enough metadata to validate the selected stream.
    """
    video_part = _selector_part(video_format, media_kind="video")
    audio_part = _selector_part(audio_format, media_kind="audio")

    if isinstance(video_format, MediaFormat) and video_format.is_progressive and audio_part:
        raise FormatSelectionError(
            "A progressive video format already contains audio; choose None for audio."
        )
    if video_part and audio_part:
        combined = f"{video_part}+{audio_part}"
        video_alias = video_format.strip().lower() if isinstance(video_format, str) else None
        audio_alias = audio_format.strip().lower() if isinstance(audio_format, str) else None
        if video_alias == "best" and audio_alias == "best":
            return f"{combined}/best"
        if video_alias == "worst" and audio_alias == "worst":
            return f"{combined}/worst"
        return combined
    if video_part:
        video_alias = video_format.strip().lower() if isinstance(video_format, str) else None
        if video_alias == "best":
            return f"{video_part}/best"
        if video_alias == "worst":
            return f"{video_part}/worst"
        return video_part
    if audio_part:
        audio_alias = audio_format.strip().lower() if isinstance(audio_format, str) else None
        if audio_alias == "best":
            return f"{audio_part}/best"
        if audio_alias == "worst":
            return f"{audio_part}/worst"
        return audio_part
    raise FormatSelectionError("Select a video format, an audio format, or both.")


def _valid_video_formats(formats: Iterable[dict[str, Any]]) -> list[FormatChoice]:
    candidates: list[FormatChoice] = []
    for fmt in formats:
        height = fmt.get("height")
        format_id = fmt.get("format_id")
        vcodec = fmt.get("vcodec")
        if not format_id or not isinstance(height, (int, float)) or height <= 0:
            continue
        if vcodec in (None, "none"):
            continue
        candidates.append(FormatChoice(
            format_id=str(format_id),
            height=int(height),
            ext=fmt.get("ext"),
            bitrate=float(fmt.get("tbr") or fmt.get("vbr") or 0),
            progressive=fmt.get("acodec") not in (None, "none"),
        ))
    return candidates


def select_nearest_video_format(info: dict[str, Any], requested_height: int,
                                 *, output_container: str | None = None) -> FormatChoice:
    """Choose the nearest resolution; on equal distance prefer the higher one.

    Candidate formats are restricted to the requested resolution band when at
    least one candidate exists in that band. If the band is empty, all valid
    resolutions are considered. At the same resolution, prefer a higher
    bitrate; then prefer a progressive format to avoid a merge when quality is
    otherwise equivalent; then use a stable format-id ordering.
    """
    if requested_height not in RESOLUTION_BANDS:
        raise FormatSelectionError(f"Unsupported requested resolution: {requested_height}")
    candidates = _valid_video_formats(info.get("formats") or [])
    if not candidates:
        raise FormatSelectionError("No downloadable video formats with known resolution were found.")

    low, high = RESOLUTION_BANDS[requested_height]
    in_band = [choice for choice in candidates if low <= choice.height <= high]
    pool = in_band or candidates
    chosen = min(
        pool,
        key=lambda item: (
            abs(item.height - requested_height),
            -item.height,
            -item.bitrate,
            0 if (output_container and item.ext == output_container) else 1,
            0 if item.progressive else 1,
            item.format_id,
        ),
    )
    return chosen


def select_quick_video_format(info: dict[str, Any], max_height: int | None = None,
                              *, output_container: str | None = None) -> FormatChoice:
    candidates = _valid_video_formats(info.get("formats") or [])
    if not candidates:
        raise FormatSelectionError("No downloadable video formats with known resolution were found.")
    if max_height is not None:
        capped = [item for item in candidates if item.height <= max_height]
        if not capped:
            raise FormatSelectionError(f"No video format is available at or below {max_height}p.")
        candidates = capped
    return max(
        candidates,
        key=lambda item: (
            item.height,
            item.bitrate,
            1 if (output_container and item.ext == output_container) else 0,
            1 if item.progressive else 0,
            item.format_id,
        ),
    )


def build_video_selector(choice: FormatChoice, *, prefer_separate_audio: bool = True) -> str:
    if choice.progressive or not prefer_separate_audio:
        return choice.format_id
    return f"{choice.format_id}+bestaudio/best"


def build_quick_video_selector(quality: int | str | None = None) -> str:
    """Build a quick-download selector for Best, Worst, or a height ceiling.

    A numeric choice is a maximum height, not an exact resolution: yt-dlp
    selects the best video stream at or below that height, then combines it
    with the best audio stream. ``None`` remains the legacy alias for Best.
    """
    if quality is None or (isinstance(quality, str) and quality.strip().lower() == "best"):
        return "bestvideo+bestaudio/best"
    if isinstance(quality, str) and quality.strip().lower() == "worst":
        return "worstvideo+bestaudio/worst"
    if isinstance(quality, bool):
        raise FormatSelectionError("Video quality must be Best, Worst, or a positive height.")
    if isinstance(quality, str):
        value = quality.strip().lower()
        if value.endswith("p"):
            value = value[:-1]
        if not value.isdigit():
            raise FormatSelectionError("Video quality must be Best, Worst, or a positive height.")
        quality = int(value)
    if not isinstance(quality, int) or quality < 1:
        raise FormatSelectionError("Maximum video height must be a positive integer.")
    return f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]"


def build_quick_audio_selector(quality: str = "best") -> str:
    """Build a source-audio selector without changing the output codec."""
    if not isinstance(quality, str):
        raise FormatSelectionError("Audio quality must be Best or Worst.")
    normalized = quality.strip().lower()
    if normalized == "best":
        return "bestaudio/best"
    if normalized == "worst":
        return "worstaudio/worst"
    raise FormatSelectionError("Audio quality must be Best or Worst.")


def build_playlist_format_selector(
    video_quality: int | str = "best",
    audio_quality: str = "best",
) -> str:
    """Build one video-plus-audio selector for a playlist item.

    Playlist choices intentionally stay lightweight: video quality is Best,
    Worst, or a maximum height, while audio quality is Best or Worst. yt-dlp
    resolves the selector for each entry when that entry's queued task starts;
    the playlist itself does not need a format scan.

    The progressive fallback follows the selected video preference because a
    progressive format contains both streams and cannot independently choose
    a different audio quality. When separate streams are available, the audio
    selector is applied exactly as requested.
    """
    quick_video_selector = build_quick_video_selector(video_quality)
    video_part, fallback_part = quick_video_selector.split("/", 1)
    video_stream = video_part.split("+", 1)[0]

    quick_audio_selector = build_quick_audio_selector(audio_quality)
    audio_stream = quick_audio_selector.split("/", 1)[0]

    return f"{video_stream}+{audio_stream}/{fallback_part}"
