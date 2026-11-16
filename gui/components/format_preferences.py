"""Shared format-selection preference behavior for media preview panels."""

import re


class FormatPreferencesMixin:
    """Mixin للمكونات التي تختار الجودة وتدعم ميزة تذكر الجودة"""

    def auto_select_saved_format(self):
        if (
            not hasattr(self, "remember_choice_cb")
            or not hasattr(self, "format_combo")
            or not hasattr(self, "main_app")
        ):
            return
        if not self.remember_choice_cb.isChecked():
            return

        settings = self.main_app.settings_manager
        saved_choice = settings.get("saved_format_choice", "")
        if not saved_choice:
            return

        self.format_combo.blockSignals(True)
        try:
            if saved_choice == "audio":
                for i in range(self.format_combo.count()):
                    code = self.format_combo.itemData(i)
                    if code and str(code).startswith("audio:"):
                        self.format_combo.setCurrentIndex(i)
                        break
            else:
                for i in range(self.format_combo.count()):
                    code = self.format_combo.itemData(i)
                    if (
                        code
                        and not str(code).startswith("audio:")
                        and self._matches_video_resolution(code, saved_choice)
                    ):
                        self.format_combo.setCurrentIndex(i)
                        break
        finally:
            self.format_combo.blockSignals(False)

    @staticmethod
    def _matches_video_resolution(format_code, resolution):
        pattern = rf"height<={re.escape(str(resolution))}(?!\d)"
        return bool(re.search(pattern, str(format_code)))

    @staticmethod
    def _preference_for_format_code(format_code):
        if not format_code:
            return ""

        code = str(format_code)
        if code.startswith("audio:"):
            return "audio"

        match = re.search(r"height<=(2160|1440|1080|720|480|360|240|144)(?!\d)", code)
        return match.group(1) if match else ""

    def save_format_preference(self):
        if (
            not all(
                hasattr(self, attr) for attr in ("remember_choice_cb", "format_combo", "main_app")
            )
            or not self.remember_choice_cb.isChecked()
        ):
            return

        preference = self._preference_for_format_code(self.format_combo.currentData())
        if not preference:
            return

        settings = self.main_app.settings_manager
        settings.set("saved_format_choice", preference)
        settings.set("remember_format_choice", True)
        settings.save()

    def on_remember_choice_toggled(self, checked):
        if not hasattr(self, "format_combo") or not hasattr(self, "main_app"):
            return

        settings = self.main_app.settings_manager
        settings.set("remember_format_choice", checked)

        if checked:
            preference = self._preference_for_format_code(self.format_combo.currentData())
            if preference:
                settings.set("saved_format_choice", preference)

        settings.save()
