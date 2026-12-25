"""Subtitle selection, naming, and format-conversion helpers."""

import os
import re


def _base_language_code(language: str) -> str:
    """Return the base language code from a regional or tagged language code."""
    return str(language or "").split("-")[0].lower()


def _is_original_auto_track(language: str, info: dict[str, str]) -> bool:
    """Return whether a track is an original automatic caption track."""
    lowered = str(language or "").lower()
    is_original = "-orig" in lowered or "-original" in lowered
    return str(info.get("type", "")).lower() == "auto" and is_original


def build_subtitle_catalog(info: dict | None) -> dict[str, dict[str, str]]:
    """
    Build a normalized subtitle catalog from yt-dlp metadata.

    Manual tracks are added first so automatic captions never overwrite a manual
    track with the same language code. Live-chat tracks and invalid inputs are
    ignored while preserving source order.
    """
    if not isinstance(info, dict):
        return {}

    catalog: dict[str, dict[str, str]] = {}
    for field_name, track_type in (
        ("subtitles", "Manual"),
        ("automatic_captions", "Auto"),
    ):
        tracks = info.get(field_name)
        if not isinstance(tracks, dict):
            continue
        for language in tracks:
            if not isinstance(language, str):
                continue
            lowered = language.lower()
            if "live_chat" in lowered or "chat" in lowered:
                continue
            if language not in catalog:
                catalog[language] = {"type": track_type, "code": language}
    return catalog


def resolve_best_subtitle(
    subtitles_dict: dict[str, dict[str, str]],
    primary_lang: str = "ar",
    secondary_lang: str = "en",
    fallback_enabled: bool = False,
) -> tuple[str | None, str | None]:
    """
    Select one subtitle track without allowing automatic captions to outrank manual tracks.

    Manual tracks are always considered first: primary, secondary, then any manual
    language only when fallback is enabled. Automatic original tracks are considered
    only when no manual tracks exist at all.
    """
    if not subtitles_dict:
        return None, None

    manual_languages = [
        language
        for language, info in subtitles_dict.items()
        if str(info.get("type", "")).lower() == "manual"
    ]

    preferred_languages = [
        (primary_lang, "primary"),
        (secondary_lang, "secondary"),
    ]
    for target, priority in preferred_languages:
        if not target:
            continue
        target_code = _base_language_code(target)
        for language in manual_languages:
            if _base_language_code(language) == target_code:
                return language, f"{priority}_manual"

    if manual_languages:
        if fallback_enabled:
            return manual_languages[0], "fallback_manual"
        return None, None

    automatic_languages = [
        language
        for language, info in subtitles_dict.items()
        if _is_original_auto_track(language, info)
    ]
    for target, priority in preferred_languages:
        if not target:
            continue
        target_code = _base_language_code(target)
        for language in automatic_languages:
            if _base_language_code(language) == target_code:
                return language, f"{priority}_auto_orig"

    if fallback_enabled and automatic_languages:
        return automatic_languages[0], "fallback_auto_orig"

    return None, None


def resolve_preferred_subtitle_tracks(
    subtitles_dict: dict[str, dict[str, str]],
    primary_lang: str = "ar",
    secondary_lang: str = "en",
    download_both: bool = False,
    fallback_enabled: bool = False,
) -> list[dict[str, str]]:
    """Resolve subtitle tracks while keeping manual and automatic selection exclusive."""
    if not subtitles_dict:
        return []

    manual_languages = [
        code
        for code, info in subtitles_dict.items()
        if str(info.get("type", "")).lower() == "manual"
    ]

    languages = [primary_lang] if primary_lang else []
    if (
        secondary_lang
        and _base_language_code(secondary_lang) != _base_language_code(primary_lang)
    ):
        languages.append(secondary_lang)

    selected: list[str] = []
    for language in languages:
        target_code = _base_language_code(language)
        matches = [
            code
            for code in manual_languages
            if _base_language_code(code) == target_code
        ]
        if matches:
            selected.extend(matches)
            if not download_both:
                break

    selected_kind = "manual"
    if not selected and manual_languages:
        if fallback_enabled:
            selected = manual_languages[:2] if download_both else manual_languages[:1]
        else:
            return []

    if not manual_languages:
        automatic_languages = [
            code
            for code, info in subtitles_dict.items()
            if _is_original_auto_track(code, info)
        ]
        for language in languages:
            target_code = _base_language_code(language)
            matches = [
                code
                for code in automatic_languages
                if _base_language_code(code) == target_code
            ]
            if matches:
                selected.extend(matches)
                if not download_both:
                    break

        selected_kind = "auto"
        if not selected and fallback_enabled:
            selected = automatic_languages[:2] if download_both else automatic_languages[:1]

    return [
        {"language": code, "kind": selected_kind}
        for code in dict.fromkeys(selected)
    ]


def get_full_language_name(code: str) -> str:
    """
    Converts 2-letter language code (e.g., 'ar', 'en') to human-readable language name.

    :param code: ISO language code string.
    :return: Full language name string.
    """
    from utils.locales import tr

    lang_names = {
        "ar": tr("lang_ar_name"),
        "en": tr("lang_en_name"),
        "fr": tr("lang_fr_name"),
        "es": tr("lang_es_name"),
        "de": tr("lang_de_name"),
        "ru": tr("lang_ru_name"),
        "zh": tr("lang_zh_name"),
    }
    base_code = code.split("-")[0].lower()
    iso_languages = {
        "aa": "Afar",
        "ab": "Abkhazian",
        "ae": "Avestan",
        "af": "Afrikaans",
        "ak": "Akan",
        "am": "Amharic",
        "an": "Aragonese",
        "ar": "Arabic",
        "as": "Assamese",
        "av": "Avaric",
        "ay": "Aymara",
        "az": "Azerbaijani",
        "ba": "Bashkir",
        "be": "Belarusian",
        "bg": "Bulgarian",
        "bh": "Bihari",
        "bi": "Bislama",
        "bm": "Bambara",
        "bn": "Bengali",
        "bo": "Tibetan",
        "br": "Breton",
        "bs": "Bosnian",
        "ca": "Catalan",
        "ce": "Chechen",
        "ch": "Chamorro",
        "co": "Corsican",
        "cr": "Cree",
        "cs": "Czech",
        "cu": "Church Slavic",
        "cv": "Chuvash",
        "cy": "Welsh",
        "da": "Danish",
        "de": "German",
        "dv": "Divehi",
        "dz": "Dzongkha",
        "ee": "Ewe",
        "el": "Greek",
        "en": "English",
        "eo": "Esperanto",
        "es": "Spanish",
        "et": "Estonian",
        "eu": "Basque",
        "fa": "Persian",
        "ff": "Fulah",
        "fi": "Finnish",
        "fj": "Fijian",
        "fo": "Faroese",
        "fr": "French",
        "fy": "Western Frisian",
        "ga": "Irish",
        "gd": "Scottish Gaelic",
        "gl": "Galician",
        "gn": "Guarani",
        "gu": "Gujarati",
        "gv": "Manx",
        "ha": "Hausa",
        "he": "Hebrew",
        "hi": "Hindi",
        "ho": "Hiri Motu",
        "hr": "Croatian",
        "ht": "Haitian",
        "hu": "Hungarian",
        "hy": "Armenian",
        "hz": "Herero",
        "ia": "Interlingua",
        "id": "Indonesian",
        "ie": "Interlingue",
        "ig": "Igbo",
        "ii": "Sichuan Yi",
        "ik": "Inupiaq",
        "io": "Ido",
        "is": "Icelandic",
        "it": "Italian",
        "iu": "Inuktitut",
        "ja": "Japanese",
        "jv": "Javanese",
        "ka": "Georgian",
        "kg": "Kongo",
        "ki": "Kikuyu",
        "kj": "Kuanyama",
        "kk": "Kazakh",
        "kl": "Kalaallisut",
        "km": "Khmer",
        "kn": "Kannada",
        "ko": "Korean",
        "kr": "Kanuri",
        "ks": "Kashmiri",
        "ku": "Kurdish",
        "kv": "Komi",
        "kw": "Cornish",
        "ky": "Kirghiz",
        "la": "Latin",
        "lb": "Luxembourgish",
        "lg": "Ganda",
        "li": "Limburgish",
        "ln": "Lingala",
        "lo": "Lao",
        "lt": "Lithuanian",
        "lu": "Luba-Katanga",
        "lv": "Latvian",
        "mg": "Malagasy",
        "mh": "Marshallese",
        "mi": "Maori",
        "mk": "Macedonian",
        "ml": "Malayalam",
        "mn": "Mongolian",
        "mr": "Marathi",
        "ms": "Malay",
        "mt": "Maltese",
        "my": "Burmese",
        "na": "Nauru",
        "nb": "Norwegian Bokmål",
        "nd": "North Ndebele",
        "ne": "Nepali",
        "ng": "Ndonga",
        "nl": "Dutch",
        "nn": "Norwegian Nynorsk",
        "no": "Norwegian",
        "nr": "South Ndebele",
        "nv": "Navajo",
        "ny": "Chichewa",
        "oc": "Occitan",
        "oj": "Ojibwa",
        "om": "Oromo",
        "or": "Oriya",
        "os": "Ossetian",
        "pa": "Panjabi",
        "pi": "Pali",
        "pl": "Polish",
        "ps": "Pashto",
        "pt": "Portuguese",
        "qu": "Quechua",
        "rm": "Romansh",
        "rn": "Rundi",
        "ro": "Romanian",
        "ru": "Russian",
        "rw": "Kinyarwanda",
        "sa": "Sanskrit",
        "sc": "Sardinian",
        "sd": "Sindhi",
        "se": "Northern Sami",
        "sg": "Sango",
        "si": "Sinhala",
        "sk": "Slovak",
        "sl": "Slovenian",
        "sm": "Samoan",
        "sn": "Shona",
        "so": "Somali",
        "sq": "Albanian",
        "sr": "Serbian",
        "ss": "Swati",
        "st": "Southern Sotho",
        "su": "Sundanese",
        "sv": "Swedish",
        "sw": "Swahili",
        "ta": "Tamil",
        "te": "Telugu",
        "tg": "Tajik",
        "th": "Thai",
        "ti": "Tigrinya",
        "tk": "Turkmen",
        "tl": "Tagalog",
        "tn": "Tswana",
        "to": "Tonga",
        "tr": "Turkish",
        "ts": "Tsonga",
        "tt": "Tatar",
        "tw": "Twi",
        "ty": "Tahitian",
        "ug": "Uighur",
        "uk": "Ukrainian",
        "ur": "Urdu",
        "uz": "Uzbek",
        "ve": "Venda",
        "vi": "Vietnamese",
        "vo": "Volapük",
        "wa": "Walloon",
        "wo": "Wolof",
        "xh": "Xhosa",
        "yi": "Yiddish",
        "yo": "Yoruba",
        "za": "Zhuang",
        "zh": "Chinese",
        "zu": "Zulu",
    }
    name = lang_names.get(base_code) or iso_languages.get(base_code)
    if name:
        return name
    return base_code.upper()


def convert_to_lrc(subtitle_path: str, lrc_path: str) -> bool:
    """
    Converts a .vtt or .srt subtitle file to .lrc lyrics format.

    :param subtitle_path: Path to existing subtitle file (.vtt or .srt).
    :param lrc_path: Target path to save .lrc file.
    :return: True if conversion succeeded, False otherwise.
    """
    if not os.path.exists(subtitle_path):
        return False
    try:
        with open(subtitle_path, encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        lrc_lines = []
        timestamp_regex = re.compile(r"(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{2,3})")
        current_text = []
        current_time_str = None
        for line in lines:
            line_str = line.strip()
            if not line_str:
                if current_time_str and current_text:
                    clean_text = " ".join(current_text)
                    if clean_text:
                        lrc_lines.append(f"{current_time_str}{clean_text}")
                    current_text = []
                    current_time_str = None
                continue
            if "-->" in line_str:
                start_part = line_str.split("-->")[0].strip()
                match = timestamp_regex.search(start_part)
                if match:
                    hours = int(match.group(1)) if match.group(1) else 0
                    minutes = int(match.group(2))
                    seconds = int(match.group(3))
                    ms_str = match.group(4)
                    csecs = int(ms_str[:2])
                    total_minutes = hours * 60 + minutes
                    current_time_str = f"[{total_minutes:02d}:{seconds:02d}.{csecs:02d}]"
                continue
            if line_str.isdigit() or line_str.upper() == "WEBVTT" or line_str.startswith("NOTE"):
                continue
            clean_line = re.sub(r"<[^>]*>", "", line_str)
            if clean_line:
                current_text.append(clean_line)
        if current_time_str and current_text:
            clean_text = " ".join(current_text)
            if clean_text:
                lrc_lines.append(f"{current_time_str}{clean_text}")
        with open(lrc_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lrc_lines))
        return True
    except Exception as e:
        from utils.logger import logger

        logger.warning(f"Error converting to LRC: {e}")
        return False
