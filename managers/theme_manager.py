"""Runtime theme state and settings-backed theme access."""

from utils.platform import detect_system_theme
from utils.settings_protocol import SettingsProvider
from utils.theme import ACCENTS, DARK, LIGHT, get_style_sheet


class ThemeManager:
    """Resolve the active palette and accent from an injected settings provider."""

    def __init__(self, settings: SettingsProvider):
        if settings is None:
            raise ValueError("ThemeManager requires a settings provider")
        self.settings = settings
        self._current_override: str | None = None

    def set_theme_mode(self, mode: str | None) -> None:
        self._current_override = mode

    def get_theme_mode(self) -> str:
        return self._current_override or self.settings.get("theme", "auto")

    def get_actual_theme(self) -> str:
        theme = self.get_theme_mode()
        return detect_system_theme() if theme == "auto" else theme

    def is_dark(self) -> bool:
        return self.get_actual_theme() == "dark"

    def get_palette(self) -> dict:
        return DARK if self.is_dark() else LIGHT

    def get_theme_color(self) -> str:
        """Return the legacy icon color for the active light/dark theme."""
        return "#f1f5f9" if self.is_dark() else "#0f172a"

    def get_accent_theme_name(self) -> str:
        return self.settings.get("accent_theme", "orange")

    def get_accent_palette(self) -> dict:
        # Preserve the previous fallback for invalid stored accent names.
        return ACCENTS.get(self.get_accent_theme_name(), ACCENTS["blue"])

    def get_accent_hex(self) -> str:
        return self.get_accent_palette()["accent_hex"]

    def get_accent_hover_hex(self) -> str:
        return self.get_accent_palette()["accent_hover_hex"]

    def get_app_icon_gradient_end_hex(self) -> str:
        """Return the darker end of the selected application icon gradient."""
        return self.get_accent_palette()["app_icon_gradient_end_hex"]

    def get_style(self, font_family="System Default", font_size=12, is_rtl=False) -> str:
        return get_style_sheet(
            self.get_theme_mode(),
            font_family,
            font_size,
            is_rtl=is_rtl,
            accent_theme=self.get_accent_theme_name(),
        )
