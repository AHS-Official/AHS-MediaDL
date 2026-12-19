"""Regression tests for persisted settings and the PySide6 theme manager."""

from __future__ import annotations

import json

import pytest

from PySide6.QtCore import Qt

from utils import settings as settings_module
from gui import theme as theme_module
from gui import settings_page as settings_page_module
from gui.theme import Theme
from gui.settings_page import SettingsWidget


@pytest.fixture
def isolated_theme():
    previous = Theme._inst
    Theme._inst = None
    try:
        yield Theme.instance()
    finally:
        Theme._inst = previous


def test_load_settings_returns_defaults_when_file_is_missing(monkeypatch, tmp_path):
    config_path = tmp_path / "missing-config.json"
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))

    loaded = settings_module.load_settings()

    assert loaded == settings_module.default_config
    assert loaded is not settings_module.default_config


def test_load_settings_merges_missing_defaults(monkeypatch, tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"theme": "light", "concurrent_downloads": 4}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))

    loaded = settings_module.load_settings()

    assert loaded["theme"] == "light"
    assert loaded["concurrent_downloads"] == 4
    assert loaded["language"] == settings_module.default_config["language"]
    assert loaded["show_thumbnails"] == settings_module.default_config["show_thumbnails"]


def test_load_settings_recovers_from_invalid_json(monkeypatch, tmp_path):
    config_path = tmp_path / "broken-config.json"
    config_path.write_text("{ invalid json", encoding="utf-8")
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))

    assert settings_module.load_settings() == settings_module.default_config


def test_save_settings_writes_json_round_trip(monkeypatch, tmp_path):
    config_path = tmp_path / "saved-config.json"
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))
    expected = settings_module.default_config.copy()
    expected.update({"theme": "light", "concurrent_downloads": 3})

    settings_module.save_settings(expected)

    actual = json.loads(config_path.read_text(encoding="utf-8"))
    assert actual == expected


def test_theme_is_a_singleton(isolated_theme):
    assert Theme.instance() is isolated_theme
    assert Theme.instance() is Theme.instance()


def test_theme_mode_changes_emit_signal_once_and_toggle(isolated_theme):
    changes = []
    isolated_theme.changed.connect(lambda: changes.append(isolated_theme.mode))

    isolated_theme.set_mode("light")
    isolated_theme.set_mode("light")
    isolated_theme.toggle()

    assert changes == ["light", "dark"]
    assert isolated_theme.is_dark()


def test_theme_rejects_unknown_mode_by_falling_back_to_dark(isolated_theme):
    isolated_theme.set_mode("light")
    isolated_theme.set_mode("system")

    assert isolated_theme.mode == "dark"
    assert isolated_theme.color("accent") == theme_module.DARK["accent"]


def test_theme_font_uses_saved_base_size_and_bold_flag(monkeypatch):
    monkeypatch.setattr(
        theme_module,
        "app_config",
        {"font_family": "system", "font_size": 17},
    )

    font = Theme.font("size_base", bold=True)

    assert font.pointSize() == 17
    assert font.bold()


def test_settings_widget_loads_saved_preferences(monkeypatch, qapp):
    config = settings_module.default_config.copy()
    config.update(
        {
            "theme": "light",
            "language": "ar",
            "save_mode": "custom",
            "custom_path": "/tmp/ahs-media",
            "speed_limit": "7M",
            "concurrent_downloads": 4,
            "notifications": False,
            "data_saver": True,
            "show_thumbnails": False,
            "allow_downgrade": False,
            "embed_subs_default": False,
            "primary_sub_lang": "en",
            "secondary_sub_lang": "fr",
            "browser_cookies": "firefox",
            "font_size": 16,
        }
    )
    monkeypatch.setattr(settings_page_module, "app_config", config)
    widget = SettingsWidget()

    assert widget.theme_combo.currentData() == "light"
    assert widget.lang_combo.currentData() == "ar"
    assert widget.location_combo.currentData() == "custom"
    assert widget.custom_loc_btn.property("path") == "/tmp/ahs-media"
    assert widget.speed_combo.currentData() == "custom"
    assert widget.custom_speed_spin.value() == 7
    assert widget.custom_speed_unit.currentText() == "MB/s"
    assert widget.custom_speed_unit.currentText() == "MB/s"
    assert widget.concurrent_spin.value() == 4
    assert not widget.notify_check.isChecked()
    assert widget.data_saver_check.isChecked()
    assert not widget.thumb_check.isChecked()
    assert not widget.downgrade_check.isChecked()
    assert not widget.embed_subs_check.isChecked()
    assert widget.prim_sub_combo.currentData() == "en"
    assert widget.sec_sub_combo.currentData() == "fr"
    assert widget.cookie_combo.currentData() == "firefox"
    assert widget.font_size_spin.value() == 16
    widget.close()


def test_settings_widget_saves_selected_preferences(monkeypatch, qapp):
    config = settings_module.default_config.copy()
    saved = []
    monkeypatch.setattr(settings_page_module, "app_config", config)
    monkeypatch.setattr(
        settings_page_module,
        "save_settings",
        lambda value: saved.append(value.copy()),
    )
    widget = SettingsWidget()

    controls = [
        widget.theme_combo,
        widget.lang_combo,
        widget.location_combo,
        widget.speed_combo,
        widget.custom_speed_unit,
        widget.prim_sub_combo,
        widget.sec_sub_combo,
        widget.cookie_combo,
    ]
    for control in controls:
        control.blockSignals(True)

    widget.theme_combo.setCurrentIndex(widget.theme_combo.findData("dark"))
    widget.lang_combo.setCurrentIndex(widget.lang_combo.findData("en"))
    widget.location_combo.setCurrentIndex(widget.location_combo.findData("custom"))
    widget.custom_loc_btn.setProperty("path", "/tmp/ahs-output")
    widget.speed_combo.setCurrentIndex(widget.speed_combo.findData("custom"))
    widget.custom_speed_spin.setValue(3)
    widget.custom_speed_unit.setCurrentText("MB/s")
    widget.concurrent_spin.setValue(5)
    widget.notify_check.setChecked(False)
    widget.data_saver_check.setChecked(True)
    widget.thumb_check.setChecked(False)
    widget.cookie_combo.setCurrentIndex(widget.cookie_combo.findData("firefox"))
    widget.font_size_spin.setValue(18)
    widget.downgrade_check.setChecked(False)
    widget.embed_subs_check.setChecked(False)
    widget.prim_sub_combo.setCurrentIndex(widget.prim_sub_combo.findData("en"))
    widget.sec_sub_combo.setCurrentIndex(widget.sec_sub_combo.findData("fr"))

    # Earlier control changes trigger the widget's automatic-save signals.
    # Clear those observations so this assertion covers the explicit call below.
    saved.clear()
    widget.save_data()

    assert len(saved) == 1
    assert config["theme"] == "dark"
    assert config["language"] == "en"
    assert config["save_mode"] == "custom"
    assert config["custom_path"] == "/tmp/ahs-output"
    assert config["speed_limit"] == "3M"
    assert config["concurrent_downloads"] == 5
    assert config["notifications"] is False
    assert config["data_saver"] is True
    assert config["show_thumbnails"] is False
    assert config["browser_cookies"] == "firefox"
    assert config["font_size"] == 18
    assert config["allow_downgrade"] is False
    assert config["embed_subs_default"] is False
    assert config["primary_sub_lang"] == "en"
    assert config["secondary_sub_lang"] == "fr"
    assert saved[0] == config
    widget.close()


def test_settings_widget_restores_custom_kilobyte_speed(monkeypatch, qapp):
    config = settings_module.default_config.copy()
    config.update({"speed_limit": "750K"})
    monkeypatch.setattr(settings_page_module, "app_config", config)
    widget = SettingsWidget()

    assert widget.speed_combo.currentData() == "custom"
    assert widget.custom_speed_spin.value() == 750
    assert widget.custom_speed_unit.currentText() == "KB/s"
    widget.close()
