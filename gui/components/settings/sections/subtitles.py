"""Subtitle language and fallback preferences section."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout

from gui.components.buttons import ToggleSwitch
from gui.components.settings.sections.base import SettingsSectionBase
from gui.icons import get_colored_icon
from utils.locales import tr


class SubtitlesSettingsSection(SettingsSectionBase):
    def __init__(self, theme_manager, parent=None, *, settings_manager=None, main_app=None):
        super().__init__(theme_manager, parent, settings_manager=settings_manager, main_app=main_app)
        self._build_ui()

    def _build_ui(self):
        subtitles_layout = QVBoxLayout(self)
        subtitles_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        subtitles_layout.setSpacing(18)
        subtitles_layout.setContentsMargins(0, 0, 0, 0)
        box_pref, box_pref_layout = self.create_group_box(tr("subtitle_preferences"))
        sub_primary_layout = QHBoxLayout()
        self.sub_primary_label = QLabel(tr("sub_primary_label"))
        self.sub_primary_combo = QComboBox()
        self.sub_primary_combo.setFixedWidth(180)
        sub_primary_layout.addWidget(self.sub_primary_label)
        sub_primary_layout.addWidget(self.sub_primary_combo)
        sub_primary_layout.addStretch()
        box_pref_layout.addLayout(sub_primary_layout)
        sub_secondary_layout = QHBoxLayout()
        self.sub_secondary_label = QLabel(tr("sub_secondary_label"))
        self.sub_secondary_combo = QComboBox()
        self.sub_secondary_combo.setFixedWidth(180)
        sub_secondary_layout.addWidget(self.sub_secondary_label)
        sub_secondary_layout.addWidget(self.sub_secondary_combo)
        sub_secondary_layout.addStretch()
        box_pref_layout.addLayout(sub_secondary_layout)
        subtitles_layout.addWidget(box_pref)
        box_sub_fallback, box_sub_fallback_layout = self.create_group_box(
            tr("subtitle_fallback_policy")
        )
        fallback_layout = QHBoxLayout()
        self.fallback_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.fallback_lbl = QLabel(tr("sub_fallback_label"))
        self.fallback_lbl.setStyleSheet("background: transparent;")
        self.fallback_info_icon = QLabel()
        self.fallback_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                16, 16
            )
        )
        self.fallback_info_icon.setToolTip(tr("sub_fallback_info_tooltip"))
        fallback_layout.addWidget(self.fallback_cb)
        fallback_layout.addWidget(self.fallback_lbl)
        fallback_layout.addWidget(self.fallback_info_icon)
        fallback_layout.addStretch()
        box_sub_fallback_layout.addLayout(fallback_layout)
        subtitles_layout.addWidget(box_sub_fallback)

        self.sub_primary_combo.currentIndexChanged.connect(self.save_subtitles_settings)
        self.sub_secondary_combo.currentIndexChanged.connect(self.save_subtitles_settings)
        self.fallback_cb.toggled.connect(self.save_subtitles_settings)

    @staticmethod
    def _language_options():
        """Build translated subtitle language choices for the active UI language."""
        return [
            (tr("lang_ar_name"), "ar"),
            (tr("lang_en_name"), "en"),
            (tr("lang_fr_name"), "fr"),
            (tr("lang_es_name"), "es"),
            (tr("lang_de_name"), "de"),
            (tr("lang_ru_name"), "ru"),
            (tr("lang_zh_name"), "zh"),
        ]

    def load_subtitles_settings(self):
        """قراءة إعدادات الترجمة وتطبيقها على الواجهة"""
        mgr = self.main_app.settings_manager
        primary = mgr.get("primary_sub_lang", "ar")
        secondary = mgr.get("secondary_sub_lang", "en")
        fallback = mgr.get("download_any_sub_fallback", False)

        self.sub_primary_combo.blockSignals(True)
        self.sub_secondary_combo.blockSignals(True)
        self.fallback_cb.blockSignals(True)
        self.sub_primary_combo.clear()
        self.sub_secondary_combo.clear()
        languages = self._language_options()
        for name, code in languages:
            self.sub_primary_combo.addItem(name, code)
            self.sub_secondary_combo.addItem(name, code)
        idx_p = self.sub_primary_combo.findData(primary)
        if idx_p != -1:
            self.sub_primary_combo.setCurrentIndex(idx_p)
        else:
            self.sub_primary_combo.setCurrentIndex(0)
        idx_s = self.sub_secondary_combo.findData(secondary)
        if idx_s != -1:
            self.sub_secondary_combo.setCurrentIndex(idx_s)
        else:
            self.sub_secondary_combo.setCurrentIndex(1)
        self.fallback_cb.setChecked(fallback)
        self.sub_primary_combo.blockSignals(False)
        self.sub_secondary_combo.blockSignals(False)
        self.fallback_cb.blockSignals(False)
        self.adjust_subtitle_combos()

    def save_subtitles_settings(self):
        """حفظ إعدادات الترجمة دفعة واحدة"""
        mgr = self.main_app.settings_manager
        mgr.set_many(
            {
                "primary_sub_lang": self.sub_primary_combo.currentData(),
                "secondary_sub_lang": self.sub_secondary_combo.currentData(),
                "download_any_sub_fallback": self.fallback_cb.isChecked(),
            }
        )
        self.adjust_subtitle_combos()

    def adjust_subtitle_combos(self):
        """منع تطابق لغتي الترجمة الأساسية والثانوية."""
        self.sub_primary_combo.blockSignals(True)
        self.sub_secondary_combo.blockSignals(True)
        primary_current = self.sub_primary_combo.currentData()
        secondary_current = self.sub_secondary_combo.currentData()
        languages = [
            (tr("lang_ar_name"), "ar"),
            (tr("lang_en_name"), "en"),
            (tr("lang_fr_name"), "fr"),
            (tr("lang_es_name"), "es"),
            (tr("lang_de_name"), "de"),
            (tr("lang_ru_name"), "ru"),
            (tr("lang_zh_name"), "zh"),
        ]
        self.sub_primary_combo.clear()
        for name, code in languages:
            if code != secondary_current:
                self.sub_primary_combo.addItem(name, code)
        idx = self.sub_primary_combo.findData(primary_current)
        if idx != -1:
            self.sub_primary_combo.setCurrentIndex(idx)
        else:
            self.sub_primary_combo.setCurrentIndex(0)
        self.sub_secondary_combo.clear()
        for name, code in languages:
            if code != primary_current:
                self.sub_secondary_combo.addItem(name, code)
        idx = self.sub_secondary_combo.findData(secondary_current)
        if idx != -1:
            self.sub_secondary_combo.setCurrentIndex(idx)
        else:
            self.sub_secondary_combo.setCurrentIndex(0)
        self.sub_primary_combo.blockSignals(False)
        self.sub_secondary_combo.blockSignals(False)

    def retranslate_ui(self):
        self.sub_primary_label.setText(tr("sub_primary_label"))
        self.sub_secondary_label.setText(tr("sub_secondary_label"))
        self.fallback_lbl.setText(tr("sub_fallback_label"))
        self.fallback_info_icon.setToolTip(tr("sub_fallback_info_tooltip"))
        self.adjust_subtitle_combos()

    def update_icon_colors(self, icon_color):
        self.fallback_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
        )
