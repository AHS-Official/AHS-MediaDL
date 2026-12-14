"""Subtitle discovery and the approved playlist smart-language policy."""

from __future__ import annotations
from ..ui.i18n import _

from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import parse_qs, urlparse

SUBTITLE_OUTPUT_FORMATS = ("srt", "vtt", "ass", "lrc")


@dataclass(frozen=True, slots=True)
class SubtitleTrack:
    language: str
    kind: str  # "manual" or "automatic"
    extension: str | None
    url: str | None
    name: str | None = None
    raw: tuple[tuple[str, Any], ...] = ()

    @property
    def is_translated_automatic(self) -> bool:
        if self.kind != "automatic":
            return False
        if _url_has_translation_target(self.url):
            return True
        name = (self.name or "").casefold()
        return "translated" in name or "auto-translate" in name or "translation" in name

    @property
    def is_original_automatic(self) -> bool:
        return self.kind == "automatic" and not self.is_translated_automatic


@dataclass(frozen=True, slots=True)
class SmartSubtitleSelection:
    tracks: tuple[SubtitleTrack, ...]
    status: str

    @property
    def languages(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(track.language for track in self.tracks))


def _url_has_translation_target(url: str | None) -> bool:
    if not url:
        return False
    try:
        query = parse_qs(urlparse(url).query)
    except (TypeError, ValueError):
        return False
    return bool(query.get("tlang") or query.get("target_lang") or query.get("translate_to"))


def language_matches(actual: str, requested: str) -> bool:
    """Match a language tag by its primary subtag (ar, ar-SA, ar-orig)."""
    actual_base = str(actual or "").lower().replace("_", "-").split("-")[0]
    requested_base = str(requested or "").lower().replace("_", "-").split("-")[0]
    return bool(actual_base and requested_base and actual_base == requested_base)


class SubtitleService:
    @staticmethod
    def collect_tracks(info: dict[str, Any]) -> tuple[SubtitleTrack, ...]:
        tracks: list[SubtitleTrack] = []
        for kind, key in (("manual", "subtitles"), ("automatic", "automatic_captions")):
            for language, variants in (info.get(key) or {}).items():
                for variant in variants or []:
                    if not isinstance(variant, Mapping):
                        continue
                    tracks.append(SubtitleTrack(
                        language=str(language),
                        kind=kind,
                        extension=variant.get("ext"),
                        url=variant.get("url"),
                        name=variant.get("name"),
                        raw=tuple(sorted(variant.items(), key=lambda pair: str(pair[0]))),
                    ))
        return tuple(tracks)

    @classmethod
    def select_smart_tracks(
        cls,
        info: dict[str, Any],
        *,
        primary_language: str,
        secondary_language: str,
        allow_any_language: bool = False,
    ) -> SmartSubtitleSelection:
        """Select manual captions first, then original-language auto captions.

        Auto-translated tracks are never selected. At most two tracks are
        selected in the normal Primary/Secondary mode; allow-any may fill the
        remaining places with other original tracks.
        """
        if language_matches(primary_language, secondary_language):
            raise ValueError("Primary and Secondary subtitle languages must differ")

        tracks = cls.collect_tracks(info)
        manual = [track for track in tracks if track.kind == "manual"]
        automatic = [track for track in tracks if track.is_original_automatic]

        def pick_by_language(candidates: list[SubtitleTrack], language: str) -> SubtitleTrack | None:
            return next((track for track in candidates if language_matches(track.language, language)), None)

        def pick_distinct_languages(candidates: list[SubtitleTrack], limit: int) -> list[SubtitleTrack]:
            result: list[SubtitleTrack] = []
            for track in candidates:
                if any(language_matches(track.language, chosen.language) for chosen in result):
                    continue
                result.append(track)
                if len(result) >= limit:
                    break
            return result

        selected: list[SubtitleTrack] = []
        manual_selected = [
            track for language in (primary_language, secondary_language)
            for track in [pick_by_language(manual, language)]
            if track is not None
        ]
        selected.extend(manual_selected[:2])

        # Manual captions have global priority. Only when none of the chosen
        # languages has a manual track do we fall back to original auto captions.
        if not selected and allow_any_language:
            selected.extend(pick_distinct_languages(manual, 2))

        if not selected:
            automatic_selected = [
                track for language in (primary_language, secondary_language)
                for track in [pick_by_language(automatic, language)]
                if track is not None
            ]
            selected.extend(automatic_selected[:2])

        if not selected and allow_any_language:
            selected.extend(pick_distinct_languages(automatic, 2))

        if not selected:
            has_translated_auto = any(track.is_translated_automatic for track in tracks)
            has_original_auto = any(track.is_original_automatic for track in tracks)
            if has_translated_auto and not has_original_auto:
                status = _('لم تتوفر ترجمة أصلية مناسبة؛ تمت استبعاد الترجمات الآلية المولّدة')
            else:
                status = _('لا توجد ترجمة متاحة باللغات المحددة')
            return SmartSubtitleSelection((), status)

        names = []
        for track in selected:
            kind = _('يدوية') if track.kind == "manual" else _('تلقائية أصلية')
            names.append(f"{track.language} ({kind})")
        return SmartSubtitleSelection(tuple(selected), _('الترجمة المختارة: ') + _('، ').join(names))

    @staticmethod
    def build_smart_options(
        selection: SmartSubtitleSelection,
        *,
        subtitle_format: str = "srt",
        embed: bool = False,
    ) -> dict[str, Any]:
        if not selection.tracks:
            return {
                "writesubtitles": False,
                "writeautomaticsub": False,
                "embedsubtitles": False,
            }
        manual = [track.language for track in selection.tracks if track.kind == "manual"]
        automatic = [track.language for track in selection.tracks if track.kind == "automatic"]
        # Never request both caption origins in one yt-dlp run: its shared
        # subtitleslangs filter applies to both sources and could duplicate a
        # language that has a manual track and an automatic track.
        return {
            "subtitleslangs": list(dict.fromkeys(manual or automatic)),
            "subtitlesformat": f"{subtitle_format}/best",
            "writesubtitles": bool(manual),
            "writeautomaticsub": bool(automatic) and not bool(manual),
            "embedsubtitles": bool(embed),
        }

    @staticmethod
    def build_legacy_selection_options(
        selected: list[str] | tuple[str, ...],
        *,
        subtitle_format: str = "srt",
        embed: bool = False,
    ) -> dict[str, Any]:
        """Build explicit language options for single and multiple URL tasks."""
        manual = [item for item in selected if "(auto)" not in item]
        automatic = [item.replace(" (auto)", "") for item in selected if "(auto)" in item]
        output_format = str(subtitle_format or "srt").lower()
        if output_format not in SUBTITLE_OUTPUT_FORMATS:
            output_format = "srt"
        options: dict[str, Any] = {
            "subtitleslangs": manual + automatic,
            "subtitlesformat": f"{output_format}/best",
            "embedsubtitles": bool(embed),
        }
        if manual:
            options["writesubtitles"] = True
        if automatic:
            options["writeautomaticsub"] = True
        return options
