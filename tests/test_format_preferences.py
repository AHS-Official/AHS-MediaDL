"""Behavior tests for remembered media-format preferences."""

import unittest
from types import SimpleNamespace

from gui.components.format_preferences import FormatPreferencesMixin


class FakeSettings:
    def __init__(self, values=None):
        self.values = dict(values or {})
        self.save_count = 0

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value

    def save(self):
        self.save_count += 1


class FakeCheckbox:
    def __init__(self, checked):
        self.checked = checked

    def isChecked(self):
        return self.checked


class FakeCombo:
    def __init__(self, items, current_index=0):
        self.items = list(items)
        self.current_index = current_index
        self.signals_blocked = False

    def count(self):
        return len(self.items)

    def itemData(self, index):
        return self.items[index]

    def currentData(self):
        if not self.items:
            return None
        return self.items[self.current_index]

    def setCurrentIndex(self, index):
        self.current_index = index

    def blockSignals(self, blocked):
        previous = self.signals_blocked
        self.signals_blocked = blocked
        return previous


class FakePanel(FormatPreferencesMixin):
    def __init__(self, settings, items, checked=True):
        self.main_app = SimpleNamespace(settings_manager=settings)
        self.remember_choice_cb = FakeCheckbox(checked)
        self.format_combo = FakeCombo(items)


class TestFormatPreferences(unittest.TestCase):
    def test_auto_selects_saved_audio_format(self):
        settings = FakeSettings({"saved_format_choice": "audio"})
        panel = FakePanel(settings, ["bestvideo[height<=1080]", "audio:bestaudio"])

        panel.auto_select_saved_format()

        self.assertEqual(panel.format_combo.current_index, 1)
        self.assertFalse(panel.format_combo.signals_blocked)

    def test_auto_selects_saved_video_resolution(self):
        settings = FakeSettings({"saved_format_choice": "720"})
        panel = FakePanel(
            settings,
            ["bestvideo[height<=1080]", "bestvideo[height<=720]", "audio:bestaudio"],
        )

        panel.auto_select_saved_format()

        self.assertEqual(panel.format_combo.current_index, 1)

    def test_saves_audio_preference(self):
        settings = FakeSettings()
        panel = FakePanel(settings, ["audio:bestaudio"])

        panel.save_format_preference()

        self.assertEqual(settings.values["saved_format_choice"], "audio")
        self.assertTrue(settings.values["remember_format_choice"])
        self.assertEqual(settings.save_count, 1)

    def test_saved_144_resolution_does_not_match_1440(self):
        settings = FakeSettings({"saved_format_choice": "144"})
        panel = FakePanel(
            settings,
            ["bestvideo[height<=1440]", "bestvideo[height<=144]"],
        )

        panel.auto_select_saved_format()

        self.assertEqual(panel.format_combo.current_index, 1)

    def test_saves_video_preference(self):
        settings = FakeSettings()
        panel = FakePanel(settings, ["bestvideo[height<=1440]+bestaudio"])

        panel.save_format_preference()

        self.assertEqual(settings.values["saved_format_choice"], "1440")
        self.assertEqual(settings.save_count, 1)

    def test_toggle_updates_preference_and_persists(self):
        settings = FakeSettings()
        panel = FakePanel(settings, ["bestvideo[height<=1080]"])

        panel.on_remember_choice_toggled(True)
        self.assertTrue(settings.values["remember_format_choice"])
        self.assertEqual(settings.values["saved_format_choice"], "1080")
        self.assertEqual(settings.save_count, 1)

        panel.on_remember_choice_toggled(False)
        self.assertFalse(settings.values["remember_format_choice"])
        self.assertEqual(settings.values["saved_format_choice"], "1080")
        self.assertEqual(settings.save_count, 2)

    def test_unchecked_remember_option_does_not_save_current_format(self):
        settings = FakeSettings()
        panel = FakePanel(settings, ["audio:bestaudio"], checked=False)

        panel.save_format_preference()

        self.assertNotIn("saved_format_choice", settings.values)
        self.assertEqual(settings.save_count, 0)

    def test_unknown_format_does_not_overwrite_saved_preference(self):
        settings = FakeSettings({"saved_format_choice": "720"})
        panel = FakePanel(settings, ["best/unknown"])

        panel.save_format_preference()

        self.assertEqual(settings.values["saved_format_choice"], "720")
        self.assertEqual(settings.save_count, 0)


if __name__ == "__main__":
    unittest.main()
