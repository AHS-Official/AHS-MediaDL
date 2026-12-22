"""Embed companion subtitle tracks as lyrics metadata in downloaded audio files."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path

from mutagen.flac import FLAC
from mutagen.id3 import ID3, SYLT, USLT, Encoding, ID3NoHeaderError
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis

SUBTITLE_EXTENSIONS = (".lrc", ".srt", ".vtt", ".ass")

_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_SRT_CUE_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*"
    r"(?:(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})"
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ASS_TAG_RE = re.compile(r"\{[^}]*\}")

_ISO639_2_MAP = {
    "ar": "ara", "en": "eng", "fr": "fra", "es": "spa", "de": "deu",
    "tr": "tur", "ja": "jpn", "ko": "kor", "zh": "zho", "ru": "rus",
    "it": "ita", "pt": "por", "hi": "hin", "id": "ind", "ur": "urd",
    "fa": "fas",
}


def to_iso639_2(lang_code: str) -> str:
    """Convert a two-letter or regional subtitle code to an ID3 language code."""
    base = (lang_code or "").strip().lower().split("-")[0].split("_")[0]
    if len(base) == 3 and base.isalpha():
        return base
    return _ISO639_2_MAP.get(base, "und")


def extract_language_from_filename(audio_stem: str, subtitle_path: Path) -> str:
    prefix = f"{audio_stem}."
    if not subtitle_path.name.startswith(prefix):
        return ""
    return subtitle_path.name[len(prefix) : -len(subtitle_path.suffix)].strip(".")


def find_companion_subtitles(
    audio_path: Path,
    preferred_langs: Sequence[str] | None = None,
) -> list[Path]:
    """Find subtitle sidecars belonging to an audio file, in preferred-language order."""
    if not audio_path.parent.is_dir():
        return []
    prefix = f"{audio_path.stem}."
    candidates = [
        path
        for path in audio_path.parent.iterdir()
        if path.is_file()
        and path.suffix.lower() in SUBTITLE_EXTENSIONS
        and path.name.startswith(prefix)
    ]
    language_rank = {
        str(language).lower(): index
        for index, language in enumerate(preferred_langs or ())
        if language
    }

    def sort_key(path: Path) -> tuple[int, int, str]:
        language = extract_language_from_filename(audio_path.stem, path).lower()
        base_language = language.split("-")[0].split("_")[0]
        rank = language_rank.get(
            language,
            language_rank.get(base_language, len(language_rank)),
        )
        return rank, SUBTITLE_EXTENSIONS.index(path.suffix.lower()), path.name

    return sorted(candidates, key=sort_key)


def parse_lrc_entries(lrc_text: str) -> list[tuple[str, int]]:
    """Parse LRC lines into sorted (lyric, timestamp-in-milliseconds) pairs."""
    entries: list[tuple[str, int]] = []
    for raw_line in (lrc_text or "").splitlines():
        matches = list(_LRC_TIME_RE.finditer(raw_line))
        if not matches:
            continue
        lyric = _LRC_TIME_RE.sub("", raw_line).strip()
        if not lyric:
            continue
        for match in matches:
            minutes = int(match.group(1))
            seconds = int(match.group(2))
            fraction = (match.group(3) or "0").ljust(3, "0")[:3]
            milliseconds = (minutes * 60 + seconds) * 1000 + int(fraction)
            entries.append((lyric, milliseconds))
    return sorted(entries, key=lambda item: item[1])


def _timestamp_to_lrc(timestamp: str) -> str | None:
    parts = timestamp.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds_text = parts[2].replace(",", ".")
        seconds, fraction = (seconds_text.split(".", 1) + ["0"])[:2]
        total_minutes = hours * 60 + minutes
        centiseconds = int((fraction + "00")[:2])
        return f"[{total_minutes:02d}:{int(seconds):02d}.{centiseconds:02d}]"
    except (TypeError, ValueError):
        return None


def srt_vtt_to_lrc(text: str) -> str:
    """Convert basic SRT/WebVTT cue blocks to timestamped LRC lines."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").splitlines()
    output: list[str] = []
    index = 0
    while index < len(lines):
        match = _SRT_CUE_RE.search(lines[index])
        if not match:
            index += 1
            continue
        hours = int(match.group(1) or 0)
        minutes = hours * 60 + int(match.group(2))
        seconds = int(match.group(3))
        centiseconds = int(match.group(4)[:2])
        stamp = f"[{minutes:02d}:{seconds:02d}.{centiseconds:02d}]"
        index += 1
        cue_lines: list[str] = []
        while index < len(lines) and lines[index].strip():
            cleaned = _HTML_TAG_RE.sub("", lines[index]).strip()
            if cleaned and "-->" not in cleaned:
                cue_lines.append(cleaned)
            index += 1
        if cue_lines:
            output.append(f"{stamp} {' '.join(cue_lines)}")
    return "\n".join(output)


def ass_to_lrc(text: str) -> str:
    """Convert common SubStation Alpha Dialogue rows to basic LRC."""
    output: list[str] = []
    for line in (text or "").splitlines():
        if not line.lstrip().lower().startswith("dialogue:"):
            continue
        payload = line.split(":", 1)[-1].strip().split(",", 9)
        if len(payload) != 10:
            continue
        stamp = _timestamp_to_lrc(payload[1])
        lyric = _ASS_TAG_RE.sub("", payload[9]).replace("\\N", " ").replace("\\n", " ").strip()
        if stamp and lyric:
            output.append(f"{stamp} {lyric}")
    return "\n".join(output)


def read_subtitle_as_lrc(subtitle_path: Path) -> str:
    raw = subtitle_path.read_text(
        encoding="utf-8",
        errors="replace",
    ).lstrip("\ufeff").strip()
    if not raw:
        return ""
    extension = subtitle_path.suffix.lower()
    if extension == ".lrc":
        return raw
    if extension in (".srt", ".vtt"):
        return srt_vtt_to_lrc(raw) or raw
    if extension == ".ass":
        return ass_to_lrc(raw) or raw
    return raw


def build_combined_lyrics(
    audio_stem: str,
    subtitle_files: Sequence[Path],
) -> tuple[str, str]:
    """Combine distinct subtitle tracks and return text plus the primary ISO language."""
    tracks: list[str] = []
    primary_language = "und"
    for subtitle_path in subtitle_files:
        text = read_subtitle_as_lrc(subtitle_path)
        if not text:
            continue
        if not tracks:
            primary_language = to_iso639_2(
                extract_language_from_filename(audio_stem, subtitle_path)
            )
        if text not in tracks:
            tracks.append(text)
    return "\n\n".join(tracks).strip(), primary_language


def _embed_mp3(audio_path: Path, lyrics_text: str, language: str) -> None:
    try:
        tags = ID3(str(audio_path))
    except ID3NoHeaderError:
        tags = ID3()
    tags.delall("USLT")
    tags.delall("SYLT")
    tags.add(
        USLT(
            encoding=Encoding.UTF8,
            lang=language,
            desc="",
            text=lyrics_text,
        )
    )
    synchronized = parse_lrc_entries(lyrics_text)
    if synchronized:
        tags.add(
            SYLT(
                encoding=Encoding.UTF8,
                lang=language,
                format=2,
                type=1,
                desc="",
                text=synchronized,
            )
        )
    tags.save(str(audio_path))


def _embed_mp4(audio_path: Path, lyrics_text: str, _language: str) -> None:
    tags = MP4(str(audio_path))
    tags["\xa9lyr"] = [lyrics_text]
    tags.save()


def _make_vorbis_embedder(
    tag_class: type,
) -> Callable[[Path, str, str], None]:
    def embed(audio_path: Path, lyrics_text: str, _language: str) -> None:
        tags = tag_class(str(audio_path))
        tags["LYRICS"] = [lyrics_text]
        tags.save()

    return embed


_EMBEDDERS: dict[str, Callable[[Path, str, str], None]] = {
    ".mp3": _embed_mp3,
    ".m4a": _embed_mp4,
    ".m4b": _embed_mp4,
    ".mp4": _embed_mp4,
    ".alac": _embed_mp4,
    ".opus": _make_vorbis_embedder(OggOpus),
    ".ogg": _make_vorbis_embedder(OggVorbis),
    ".flac": _make_vorbis_embedder(FLAC),
}


def embed_lyrics_in_audio(
    audio_path: Path,
    lyrics_text: str,
    language: str = "und",
) -> bool:
    """Embed lyrics into a supported audio file, returning False without changing sidecars on error."""
    if not lyrics_text or not audio_path.is_file():
        return False
    embedder = _EMBEDDERS.get(audio_path.suffix.lower())
    if embedder is None:
        return False
    try:
        embedder(audio_path, lyrics_text, language or "und")
        return True
    except Exception:
        return False


def process_audio_lyrics(
    audio_path: Path,
    preferred_langs: Sequence[str] | None = None,
) -> bool:
    """Embed adjacent subtitle files, deleting them only after the embed succeeds."""
    subtitle_files = find_companion_subtitles(
        audio_path,
        preferred_langs=preferred_langs,
    )
    if not subtitle_files:
        return False
    lyrics_text, language = build_combined_lyrics(audio_path.stem, subtitle_files)
    if not lyrics_text or not embed_lyrics_in_audio(audio_path, lyrics_text, language):
        return False
    for subtitle_path in subtitle_files:
        subtitle_path.unlink(missing_ok=True)
    return True
