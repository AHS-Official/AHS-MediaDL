"""Subtitle selection, naming, and format-conversion helpers."""

import os
import re


def resolve_best_subtitle(
    subtitles_dict: dict[str, dict[str, str]],
    primary_lang: str = "ar",
    secondary_lang: str = "en",
    fallback_enabled: bool = False,
) -> tuple[str | None, str | None]:
    """
    Selects the optimal subtitle language and type according to user preferences.
    Priority order:
    1. Primary manual
    2. Secondary manual
    3. Primary auto-original
    4. Secondary auto-original
    5. Fallback manual (if fallback enabled)
    6. Fallback auto-original (if fallback enabled)

    Returns:
        tuple (chosen_lang_code, chosen_type) or (None, None)
    """
    if not subtitles_dict:
        return None, None

    def match_code(target: str, candidate: str) -> bool:
        return candidate.split("-")[0].lower() == target.lower()

    # 1. Primary Manual
    for lang, s_info in subtitles_dict.items():
        if s_info.get("type") == "Manual" and match_code(primary_lang, lang):
            return lang, "primary_manual"

    # 2. Secondary Manual
    for lang, s_info in subtitles_dict.items():
        if s_info.get("type") == "Manual" and match_code(secondary_lang, lang):
            return lang, "secondary_manual"

    # 3. Primary Auto Original
    for lang, s_info in subtitles_dict.items():
        is_orig = "-orig" in lang.lower() or "-original" in lang.lower()
        if s_info.get("type") == "Auto" and is_orig and match_code(primary_lang, lang):
            return lang, "primary_auto_orig"

    # 4. Secondary Auto Original
    for lang, s_info in subtitles_dict.items():
        is_orig = "-orig" in lang.lower() or "-original" in lang.lower()
        if s_info.get("type") == "Auto" and is_orig and match_code(secondary_lang, lang):
            return lang, "secondary_auto_orig"

    # 5. Fallback
    if fallback_enabled:
        for lang, s_info in subtitles_dict.items():
            if s_info.get("type") == "Manual":
                return lang, "fallback_manual"
        for lang, s_info in subtitles_dict.items():
            is_orig = "-orig" in lang.lower() or "-original" in lang.lower()
            if s_info.get("type") == "Auto" and is_orig:
                return lang, "fallback_auto_orig"

    return None, None


def resolve_preferred_subtitle_tracks(
    subtitles_dict: dict[str, dict[str, str]],
    primary_lang: str = "ar",
    secondary_lang: str = "en",
    download_both: bool = False,
    fallback_enabled: bool = False,
) -> list[dict[str, str]]:
    """Resolve playlist subtitle tracks using the configured language priority."""
    if not subtitles_dict:
        return []

    def matching(language: str, kind: str, original_only: bool = False) -> list[str]:
        matches = []
        for code, info in subtitles_dict.items():
            if code.split("-")[0].lower() != language.lower():
                continue
            if info.get("type") != kind:
                continue
            is_original = "-orig" in code.lower() or "-original" in code.lower()
            if original_only and not is_original:
                continue
            if kind == "Auto" and not is_original:
                continue
            matches.append(code)
        return matches

    languages = [primary_lang]
    if secondary_lang and secondary_lang.lower() != primary_lang.lower():
        languages.append(secondary_lang)

    selected = []
    selected_kind = None
    for language in languages:
        matches = matching(language, "Manual")
        if matches:
            selected.extend(matches)
            selected_kind = "manual"
            if not download_both:
                break

    if not selected:
        for language in languages:
            matches = matching(language, "Auto", original_only=True)
            if matches:
                selected.extend(matches)
                selected_kind = "auto"
                if not download_both:
                    break

    if not selected and fallback_enabled:
        manual = [
            code for code, info in subtitles_dict.items()
            if info.get("type") == "Manual"
        ]
        if manual:
            selected = manual[:2] if download_both else manual[:1]
            selected_kind = "manual"
        else:
            automatic = [
                code for code, info in subtitles_dict.items()
                if info.get("type") == "Auto"
                and ("-orig" in code.lower() or "-original" in code.lower())
            ]
            selected = automatic[:2] if download_both else automatic[:1]
            selected_kind = "auto"

    kind_value = "auto" if selected_kind == "auto" else "manual"
    return [{"language": code, "kind": kind_value} for code in dict.fromkeys(selected)]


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
