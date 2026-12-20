"""Subtitle language and fallback preferences section."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout

from gui.components.buttons import ToggleSwitch
from gui.components.settings.sections.base import SettingsSectionBase
from gui.icons import get_colored_icon
from utils.locales import tr


class SubtitlesSettingsSection(SettingsSectionBase):
    def __init__(self, theme_manager, parent=None):
        super().__init__(theme_manager, parent)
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
