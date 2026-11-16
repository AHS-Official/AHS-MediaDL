"""Centralized UI translation catalogs and language selection."""

import locale
import os
import sys

from utils.locales.strings_en import STRINGS as EN_STRINGS
from utils.locales.strings_ar import STRINGS as AR_STRINGS

LANGUAGE_CATALOGS = {
    "en": EN_STRINGS,
    "ar": AR_STRINGS,
}

UI_LANGUAGE_OPTIONS = (
    ("system", "lang_system"),
    ("en", "lang_en"),
    ("ar", "lang_ar"),
)

# Keep imports deterministic and free of filesystem access. Bootstrap applies
# the saved language before importing any GUI modules.
lang = "en"
STRINGS = EN_STRINGS.copy()


def resolve_lang(lang_setting: str | None) -> str:
    """Resolve the system language or return an explicitly selected language."""
    if lang_setting != "system":
        return lang_setting or "en"

    try:
        if sys.platform == "win32":
            import ctypes

            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "ar" if (lcid & 0x3FF) == 0x01 else "en"

        system_locale = locale.getlocale()[0]
        if not system_locale:
            system_locale = (
                os.environ.get("LC_ALL")
                or os.environ.get("LC_MESSAGES")
                or os.environ.get("LANG")
                or ""
            )
        return "ar" if system_locale.lower().startswith("ar") else "en"
    except Exception:
        return "en"


def set_current_language(lang_setting: str | None) -> None:
    """Activate the requested UI language using the registered catalog."""
    global lang, STRINGS
    actual_lang = resolve_lang(lang_setting)
    lang = actual_lang
    STRINGS = EN_STRINGS.copy()
    STRINGS.update(LANGUAGE_CATALOGS.get(actual_lang, {}))


def tr(key: str) -> str:
    """Return the active translation or the key when it is unavailable."""
    return STRINGS.get(key, key)
