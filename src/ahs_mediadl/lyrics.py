"""Synced LRC lyrics embedding for MP3, M4A, Opus, OGG, and FLAC using mutagen."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from mutagen.flac import FLAC
from mutagen.id3 import ID3, SYLT, USLT, Encoding, ID3NoHeaderError
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis

SUBTITLE_EXTENSIONS = (".lrc", ".srt", ".vtt", ".ass")

_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_SRT_CUE_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})"
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")

_ISO639_2_MAP = {
    "ar": "ara",
    "en": "eng",
    "fr": "fra",
    "es": "spa",
    "de": "deu",
    "tr": "tur",
    "ja": "jpn",
    "ko": "kor",
    "zh": "zho",
    "ru": "rus",
    "it": "ita",
    "pt": "por",
    "hi": "hin",
    "id": "ind",
    "ur": "urd",
    "fa": "fas",
}


def _to_iso639_2(lang_code: str) -> str:
    base = (lang_code or "").strip().lower().split("-")[0].split("_")[0]
    if len(base) == 3 and base.isalpha():
        return base
    return _ISO639_2_MAP.get(base, "und")


def _extract_lang_from_filename(audio_stem: str, sub_path: Path) -> str:
    prefix = f"{audio_stem}."
    if not sub_path.name.startswith(prefix):
        return ""
    remainder = sub_path.name[len(prefix) : -len(sub_path.suffix)]
    return remainder.strip(".")


def find_companion_subtitles(
    audio_path: Path,
    preferred_langs: Optional[Sequence[str]] = None,
) -> List[Path]:
    """Find companion subtitle files matching audio_path's stem, ordered by preference."""
    if not audio_path.parent.is_dir():
        return []

    prefix = f"{audio_path.stem}."
    candidates = [
        p
        for p in audio_path.parent.iterdir()
        if p.is_file()
        and p.suffix.lower() in SUBTITLE_EXTENSIONS
        and p.name.startswith(prefix)
    ]
    if not candidates:
        return []

    lang_rank = {lang.lower(): idx for idx, lang in enumerate(preferred_langs or ())}

    def sort_key(p: Path) -> tuple[int, int, str]:
        lang = _extract_lang_from_filename(audio_path.stem, p).lower()
        base_lang = lang.split("-")[0]
        rank = lang_rank.get(lang, lang_rank.get(base_lang, len(lang_rank)))
        ext_rank = SUBTITLE_EXTENSIONS.index(p.suffix.lower())
        return (rank, ext_rank, p.name)

    candidates.sort(key=sort_key)
    return candidates


def parse_lrc_entries(lrc_text: str) -> List[Tuple[str, int]]:
    """Parse LRC lines into sorted (text, timestamp_ms) tuples for ID3 SYLT."""
    entries: List[Tuple[str, int]] = []
    for raw_line in (lrc_text or "").splitlines():
        matches = list(_LRC_TIME_RE.finditer(raw_line))
        if not matches:
            continue
        lyric = _LRC_TIME_RE.sub("", raw_line).strip()
        if not lyric:
            continue
        for m in matches:
            minutes = int(m.group(1))
            seconds = int(m.group(2))
            frac = m.group(3) or "0"
            ms_part = int(frac.ljust(3, "0")[:3])
            total_ms = (minutes * 60 + seconds) * 1000 + ms_part
            entries.append((lyric, total_ms))
    entries.sort(key=lambda item: item[1])
    return entries


def srt_vtt_to_lrc(text: str) -> str:
    """Convert basic SRT or WebVTT content into timestamped LRC lines."""
    lines = (text or "").replace("\r\n", "\n").splitlines()
    out: List[str] = []
    idx = 0
    while idx < len(lines):
        match = _SRT_CUE_RE.search(lines[idx])
        if not match:
            idx += 1
            continue
        hours = int(match.group(1) or 0)
        minutes = hours * 60 + int(match.group(2))
        seconds = int(match.group(3))
        centis = int(match.group(4)[:2])
        stamp = f"[{minutes:02d}:{seconds:02d}.{centis:02d}]"
        idx += 1
        cue_lines: List[str] = []
        while idx < len(lines) and lines[idx].strip():
            cleaned = _HTML_TAG_RE.sub("", lines[idx]).strip()
            if cleaned:
                cue_lines.append(cleaned)
            idx += 1
        if cue_lines:
            out.append(f"{stamp} {' '.join(cue_lines)}")
    return "\n".join(out)


def _read_subtitle_as_lrc(sub_path: Path) -> str:
    raw = sub_path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").strip()
    if not raw:
        return ""
    ext = sub_path.suffix.lower()
    if ext == ".lrc":
        return raw
    if ext in (".srt", ".vtt"):
        converted = srt_vtt_to_lrc(raw)
        return converted or raw
    return raw


def build_combined_lyrics(audio_stem: str, sub_files: Sequence[Path]) -> Tuple[str, str]:
    """Read and combine subtitle files into LRC text and an ISO 639-2 language code."""
    tracks: List[str] = []
    primary_lang = "und"
    for sub_path in sub_files:
        text = _read_subtitle_as_lrc(sub_path)
        if not text:
            continue
        if not tracks:
            primary_lang = _to_iso639_2(_extract_lang_from_filename(audio_stem, sub_path))
        if text not in tracks:
            tracks.append(text)
    return "\n\n".join(tracks).strip(), primary_lang


def _embed_mp3(audio_path: Path, lyrics_text: str, lang_code: str) -> None:
    try:
        tags = ID3(str(audio_path))
    except ID3NoHeaderError:
        tags = ID3()
    tags.delall("USLT")
    tags.delall("SYLT")
    tags.add(USLT(encoding=Encoding.UTF8, lang=lang_code, desc="", text=lyrics_text))
    sylt_entries = parse_lrc_entries(lyrics_text)
    if sylt_entries:
        tags.add(
            SYLT(
                encoding=Encoding.UTF8,
                lang=lang_code,
                format=2,
                type=1,
                desc="",
                text=sylt_entries,
            )
        )
    tags.save(str(audio_path))


def _embed_mp4(audio_path: Path, lyrics_text: str, _lang_code: str) -> None:
    tags = MP4(str(audio_path))
    tags["\xa9lyr"] = [lyrics_text]
    tags.save()


def _make_vorbis_embedder(cls: type) -> Callable[[Path, str, str], None]:
    def _embed(audio_path: Path, lyrics_text: str, _lang_code: str) -> None:
        tags = cls(str(audio_path))
        tags["LYRICS"] = [lyrics_text]
        tags.save()

    return _embed


_EMBEDDERS: dict[str, Callable[[Path, str, str], None]] = {
    ".mp3": _embed_mp3,
    ".m4a": _embed_mp4,
    ".mp4": _embed_mp4,
    ".aac": _embed_mp4,
    ".alac": _embed_mp4,
    ".opus": _make_vorbis_embedder(OggOpus),
    ".ogg": _make_vorbis_embedder(OggVorbis),
    ".flac": _make_vorbis_embedder(FLAC),
}


def embed_lyrics_in_audio(audio_path: Path, lyrics_text: str, lang_code: str = "und") -> bool:
    """Embed lyrics directly into supported audio containers; return True on success."""
    if not lyrics_text or not audio_path.is_file():
        return False
    handler = _EMBEDDERS.get(audio_path.suffix.lower())
    if handler is None:
        return False
    try:
        handler(audio_path, lyrics_text, lang_code or "und")
        return True
    except Exception:
        return False


def process_audio_lyrics(
    audio_path: Path,
    preferred_langs: Optional[Sequence[str]] = None,
) -> bool:
    """Embed companion subtitle files into audio_path and delete them when successful."""
    sub_files = find_companion_subtitles(audio_path, preferred_langs=preferred_langs)
    if not sub_files:
        return False
    lyrics_text, lang_code = build_combined_lyrics(audio_path.stem, sub_files)
    if not lyrics_text:
        return False
    if not embed_lyrics_in_audio(audio_path, lyrics_text, lang_code=lang_code):
        return False
    for sub_path in sub_files:
        sub_path.unlink(missing_ok=True)
    return True
