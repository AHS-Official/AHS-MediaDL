"""Regression tests for persisted settings and the PySide6 theme manager."""

from __future__ import annotations

import json
import os

import pytest

from PySide6.QtCore import Qt

from utils import helpers as helpers_module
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
    legacy_config_path = tmp_path / "missing-legacy-config.json"
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))
    monkeypatch.setattr(settings_module, "LEGACY_CONFIG_FILE", str(legacy_config_path))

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


def test_config_directory_uses_xdg_config_home():
    config_dir = settings_module.get_config_dir(
        platform_name="linux",
        environ={"XDG_CONFIG_HOME": "/tmp/user-config"},
        home="/home/test-user",
    )
    assert config_dir == os.path.join("/tmp/user-config", "AHS-MediaDL")


def test_config_directory_uses_linux_default_when_xdg_path_is_relative():
    config_dir = settings_module.get_config_dir(
        platform_name="linux",
        environ={"XDG_CONFIG_HOME": "relative-config"},
        home="/home/test-user",
    )
    assert config_dir == os.path.join(
        "/home/test-user", ".config", "AHS-MediaDL"
    )


def test_config_directory_uses_windows_roaming_profile():
    config_dir = settings_module.get_config_dir(
        platform_name="win32",
        environ={"APPDATA": r"C:\Users\tester\AppData\Roaming"},
        home=r"C:\Users\tester",
    )
    assert config_dir == r"C:\Users\tester\AppData\Roaming\AHS-MediaDL"


def test_config_directory_uses_macos_application_support():
    config_dir = settings_module.get_config_dir(
        platform_name="darwin",
        environ={},
        home="/Users/tester",
    )
    assert config_dir == os.path.join(
        "/Users/tester", "Library", "Application Support", "AHS-MediaDL"
    )


def test_load_settings_migrates_legacy_config_file(monkeypatch, tmp_path):
    config_path = tmp_path / "user-config" / "config.json"
    legacy_path = tmp_path / "old-app-folder" / "config.json"
    legacy_path.parent.mkdir()
    legacy_path.write_text(
        json.dumps({"theme": "light", "font_family": "system"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))
    monkeypatch.setattr(settings_module, "LEGACY_CONFIG_FILE", str(legacy_path))

    loaded = settings_module.load_settings()

    assert loaded["theme"] == "light"
    assert loaded["font_family"] == "system"
    assert loaded["language"] == settings_module.default_config["language"]
    assert json.loads(config_path.read_text(encoding="utf-8")) == loaded
    assert legacy_path.exists()


def test_save_settings_creates_user_config_directory_atomically(monkeypatch, tmp_path):
    config_path = tmp_path / "nested" / "config" / "config.json"
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))
    expected = settings_module.default_config.copy()
    expected.update({"language": "ar", "theme": "dark"})

    assert settings_module.save_settings(expected) is True
    assert json.loads(config_path.read_text(encoding="utf-8")) == expected
    assert list(config_path.parent.glob(".config-*.tmp")) == []


def test_save_settings_keeps_previous_file_when_replace_fails(monkeypatch, tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"theme": "light"}', encoding="utf-8")
    monkeypatch.setattr(settings_module, "CONFIG_FILE", str(config_path))

    def fail_replace(_source, _destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(settings_module.os, "replace", fail_replace)

    assert settings_module.save_settings({"theme": "dark"}) is False
    assert json.loads(config_path.read_text(encoding="utf-8")) == {"theme": "light"}
    assert list(tmp_path.glob(".config-*.tmp")) == []


def test_resource_path_uses_source_tree_not_current_working_directory(
    monkeypatch, tmp_path
):
    project_dir = tmp_path / "project"
    utils_dir = project_dir / "utils"
    utils_dir.mkdir(parents=True)
    monkeypatch.setattr(helpers_module, "__file__", str(utils_dir / "helpers.py"))
    monkeypatch.delattr(helpers_module.sys, "_MEIPASS", raising=False)
    monkeypatch.setattr(helpers_module.sys, "frozen", False, raising=False)
    monkeypatch.chdir(tmp_path)

    assert helpers_module.resource_path("assets/icon.svg") == os.path.join(
        str(project_dir), "assets", "icon.svg"
    )


def test_resource_path_uses_pyinstaller_bundle_directory(monkeypatch, tmp_path):
    bundle_dir = tmp_path / "bundle"
    monkeypatch.setattr(helpers_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(helpers_module.sys, "_MEIPASS", str(bundle_dir), raising=False)

    assert helpers_module.resource_path("assets/icon.svg") == os.path.join(
        str(bundle_dir), "assets", "icon.svg"
    )


def test_settings_widget_preserves_system_font_when_saving_other_settings(
    monkeypatch, qapp
):
    config = settings_module.default_config.copy()
    monkeypatch.setattr(settings_page_module, "app_config", config)
    widget = SettingsWidget()

    assert config["font_family"] == "system"
    assert widget.restart_btn.isHidden()

    widget.notify_check.setChecked(not widget.notify_check.isChecked())
    widget.save_data()

    assert config["font_family"] == "system"
    assert widget.restart_btn.isHidden()
    widget.close()


def test_settings_widget_persists_font_only_after_user_changes_it(
    monkeypatch, qapp
):
    from PySide6.QtGui import QFont, QFontDatabase

    config = settings_module.default_config.copy()
    monkeypatch.setattr(settings_page_module, "app_config", config)
    widget = SettingsWidget()
    original_font = widget.font_combo.currentFont().family()
    another_font = next(
        (family for family in QFontDatabase.families() if family != original_font),
        None,
    )

    if another_font is None:
        widget.close()
        pytest.skip("Only one font family is available in this environment")

    widget.font_combo.setCurrentFont(QFont(another_font))
    widget.check_restart_needed()
    assert not widget.restart_btn.isHidden()

    widget.save_data()
    assert config["font_family"] == another_font
    widget.close()

