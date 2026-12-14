"""Smart anti-ban subtitle catalog, extraction, sorting, and resolution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .models import SubtitleOption

# Curated common subtitle languages: (code, Arabic name, English name)
SUBTITLE_LANGUAGES: Tuple[Tuple[str, str, str], ...] = (
    ("ar", "العربية (ar)", "Arabic (ar)"),
    ("en", "الإنجليزية (en)", "English (en)"),
    ("fr", "الفرنسية (fr)", "French (fr)"),
    ("de", "الألمانية (de)", "German (de)"),
    ("es", "الإسبانية (es)", "Spanish (es)"),
    ("tr", "التركية (tr)", "Turkish (tr)"),
    ("it", "الإيطالية (it)", "Italian (it)"),
    ("ru", "الروسية (ru)", "Russian (ru)"),
    ("ja", "اليابانية (ja)", "Japanese (ja)"),
    ("ko", "الكورية (ko)", "Korean (ko)"),
    ("zh", "الصينية (zh)", "Chinese (zh)"),
    ("pt", "البرتغالية (pt)", "Portuguese (pt)"),
    ("ur", "الأردية (ur)", "Urdu (ur)"),
    ("id", "الإندونيسية (id)", "Indonesian (id)"),
)

VALID_SUBTITLE_CODES = frozenset(code for code, _, _ in SUBTITLE_LANGUAGES)


def language_choices(lang_ui: str, exclude_code: str = "", include_none: bool = False, none_label: str = "None") -> List[Tuple[str, str]]:
    """Return (code, localized_label) pairs for dropdowns."""
    is_ar = lang_ui == "ar"
    items: List[Tuple[str, str]] = []
    if include_none:
        items.append(("none", none_label))
    for code, ar_name, en_name in SUBTITLE_LANGUAGES:
        if exclude_code and code == exclude_code:
            continue
        items.append((code, ar_name if is_ar else en_name))
    return items


def base_lang_code(code: str) -> str:
    """Strip YouTube's '-orig' suffix from an automatic caption language code."""
    clean = (code or "").strip()
    if clean.lower().endswith("-orig"):
        return clean[:-5]
    return clean


def _lang_match_rank(sub_code: str, target: str) -> int:
    """Return 2 for exact base match, 1 for regional variant (e.g. ar-EG), 0 otherwise."""
    if not target or target == "none":
        return 0
    base = base_lang_code(sub_code).lower()
    t = target.lower()
    if base == t:
        return 2
    if base.startswith(t + "-") or base.startswith(t + "_"):
        return 1
    return 0


def extract_available_subtitles(info: Dict[str, Any]) -> List[SubtitleOption]:
    """Extract manual subtitles and ONLY original (non-translated) auto-captions."""
    result: List[SubtitleOption] = []
    seen: set[str] = set()

    manual_map = info.get("subtitles") or {}
    for code, tracks in manual_map.items():
        if not code or code == "live_chat" or not tracks:
            continue
        if code in seen:
            continue
        seen.add(code)
        first = tracks[0] if isinstance(tracks, list) and tracks else {}
        name = first.get("name", code) if isinstance(first, dict) else code
        result.append(SubtitleOption(lang_code=str(code), name=str(name or code), is_auto=False))

    auto_map = info.get("automatic_captions") or {}
    orig_entries = [
        (code, tracks)
        for code, tracks in auto_map.items()
        if code and code != "live_chat" and tracks and str(code).lower().endswith("-orig")
    ]
    # Non-YouTube sites without '-orig' markers: only expose when there is a single non-translated track.
    if not orig_entries:
        non_chat = [
            (code, tracks)
            for code, tracks in auto_map.items()
            if code and code != "live_chat" and tracks
        ]
        if len(non_chat) == 1:
            orig_entries = non_chat

    for code, tracks in orig_entries:
        if code in seen:
            continue
        seen.add(code)
        first = tracks[0] if isinstance(tracks, list) and tracks else {}
        name = first.get("name", code) if isinstance(first, dict) else code
        result.append(SubtitleOption(lang_code=str(code), name=str(name or code), is_auto=True))

    return result


def sort_subtitle_options(
    options: List[SubtitleOption],
    primary: str,
    secondary: str = "none",
) -> List[SubtitleOption]:
    """Sort available subtitles: Primary first, Secondary second, then remaining manual, then auto-orig."""

    def sort_key(opt: SubtitleOption) -> Tuple[int, int, int, str]:
        p_rank = _lang_match_rank(opt.lang_code, primary)
        s_rank = _lang_match_rank(opt.lang_code, secondary)
        if p_rank > 0:
            group = 0
            match_strength = -p_rank
        elif s_rank > 0:
            group = 1
            match_strength = -s_rank
        elif not opt.is_auto:
            group = 2
            match_strength = 0
        else:
            group = 3
            match_strength = 0
        return (group, 1 if opt.is_auto else 0, match_strength, opt.lang_code.lower())

    return sorted(options, key=sort_key)


@dataclass
class ResolvedSubtitles:
    manual_langs: List[str]
    auto_langs: List[str]

    @property
    def selected_codes(self) -> List[str]:
        return [*self.manual_langs, *self.auto_langs]

    @property
    def is_empty(self) -> bool:
        return not self.manual_langs and not self.auto_langs


def _pick_best_match(
    candidates: List[SubtitleOption],
    target: str,
) -> Optional[SubtitleOption]:
    if not target or target == "none":
        return None
    best: Optional[SubtitleOption] = None
    best_score: Tuple[int, int] = (0, 0)
    for opt in candidates:
        rank = _lang_match_rank(opt.lang_code, target)
        if rank == 0:
            continue
        # Prefer manual (1) over auto-orig (0), and exact match (2) over regional (1)
        score = (0 if opt.is_auto else 1, rank)
        if score > best_score:
            best_score = score
            best = opt
    return best


def resolve_subtitles(
    available: List[SubtitleOption],
    primary: str,
    secondary: str = "none",
    download_both: bool = False,
    allow_any: bool = False,
) -> ResolvedSubtitles:
    """Select safe subtitle tracks according to priority & anti-ban rules."""
    if not available:
        return ResolvedSubtitles(manual_langs=[], auto_langs=[])

    # Guard against accidental primary == secondary
    eff_secondary = "" if (not secondary or secondary == "none" or secondary == primary) else secondary

    manual_pool = [s for s in available if not s.is_auto]
    auto_pool = [s for s in available if s.is_auto]

    prim_match = _pick_best_match(available, primary)
    sec_match = _pick_best_match(available, eff_secondary) if eff_secondary else None

    chosen: List[SubtitleOption] = []
    if prim_match or sec_match:
        if download_both:
            if prim_match:
                chosen.append(prim_match)
            if sec_match and sec_match.lang_code != (prim_match.lang_code if prim_match else ""):
                chosen.append(sec_match)
        else:
            # Manual has priority over auto-orig; on tie, primary wins over secondary.
            candidates = [c for c in (prim_match, sec_match) if c is not None]
            candidates.sort(
                key=lambda c: (
                    0 if c.is_auto else 1,
                    1 if (prim_match and c.lang_code == prim_match.lang_code) else 0,
                ),
                reverse=True,
            )
            chosen.append(candidates[0])
    elif allow_any:
        # Neither primary nor secondary found: pick ONE manual track, else ONE original auto track.
        if manual_pool:
            en_match = _pick_best_match(manual_pool, "en")
            chosen.append(en_match or manual_pool[0])
        elif auto_pool:
            chosen.append(auto_pool[0])

    manual_langs = [s.lang_code for s in chosen if not s.is_auto]
    auto_langs = [s.lang_code for s in chosen if s.is_auto]
    return ResolvedSubtitles(manual_langs=manual_langs, auto_langs=auto_langs)
