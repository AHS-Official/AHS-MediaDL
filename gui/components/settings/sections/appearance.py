"""Appearance and accessibility preferences section."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSlider, QVBoxLayout

from gui.components.settings.sections.base import SettingsSectionBase
from utils.locales import tr


class AppearanceSettingsSection(SettingsSectionBase):
    def __init__(self, theme_manager, parent=None):
        super().__init__(theme_manager, parent)
        self._build_ui()

    def _build_ui(self):
        appearance_layout = QVBoxLayout(self)
        appearance_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        appearance_layout.setSpacing(15)
        appearance_layout.setContentsMargins(0, 0, 0, 0)
        box_theme, box_theme_layout = self.create_group_box(tr("set_appearance"))
        theme_layout = QHBoxLayout()
        self.theme_label = QLabel(tr("theme_label"))
        self.theme_combo = QComboBox()
        self.theme_combo.setFixedWidth(180)
        self.theme_combo.addItem(tr("theme_system"), "auto")
        self.theme_combo.addItem(tr("theme_light"), "light")
        self.theme_combo.addItem(tr("theme_dark"), "dark")
        theme_layout.addWidget(self.theme_label)
        theme_layout.addWidget(self.theme_combo)
        theme_layout.addStretch()
        box_theme_layout.addLayout(theme_layout)

        accent_layout = QHBoxLayout()
        self.accent_label = QLabel(tr("accent_label"))
        self.accent_combo = QComboBox()
        self.accent_combo.setFixedWidth(180)
        self.accent_combo.addItem(tr("accent_orange"), "orange")
        self.accent_combo.addItem(tr("accent_blue"), "blue")
        self.accent_combo.addItem(tr("accent_purple"), "purple")
        self.accent_combo.addItem(tr("accent_green"), "green")
        accent_layout.addWidget(self.accent_label)
        accent_layout.addWidget(self.accent_combo)
        accent_layout.addStretch()
        box_theme_layout.addLayout(accent_layout)
        font_layout = QHBoxLayout()
        self.font_label = QLabel(tr("font_label"))
        self.font_combo = QComboBox()
        self.font_combo.setFixedWidth(180)
        self.font_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.font_combo.setMinimumContentsLength(10)
        self.font_combo.view().setMinimumWidth(300)
        self.font_combo.addItem(tr("font_system_default"), "System Default")
        system_fonts = sorted(QFontDatabase.families())
        for f_name in system_fonts:
            if not f_name.startswith("@"):
                self.font_combo.addItem(f_name, f_name)
        font_layout.addWidget(self.font_label)
        font_layout.addWidget(self.font_combo)
        font_layout.addStretch()
        box_theme_layout.addLayout(font_layout)
        appearance_layout.addWidget(box_theme)
        box_scale, box_scale_layout = self.create_group_box(tr("scale_and_size"))
        scale_layout = QHBoxLayout()
        self.scale_label = QLabel(tr("scale_label"))
        self.scale_combo = QComboBox()
        self.scale_combo.setFixedWidth(180)
        self.scale_combo.addItem(tr("scale_auto"), "auto")
        self.scale_combo.addItem("100%", "1.0")
        self.scale_combo.addItem("125%", "1.25")
        self.scale_combo.addItem("150%", "1.5")
        self.scale_combo.addItem("175%", "1.75")
        self.scale_combo.addItem("200%", "2.0")
        scale_layout.addWidget(self.scale_label)
        scale_layout.addWidget(self.scale_combo)
        scale_layout.addStretch()
        box_scale_layout.addLayout(scale_layout)
        size_layout = QHBoxLayout()
        self.size_label = QLabel(tr("size_label"))
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(8, 30)
        self.size_slider.setFixedWidth(130)
        self.size_val_label = QLabel("12 px")
        self.size_val_label.setFixedWidth(45)
        self.size_slider.valueChanged.connect(lambda v: self.size_val_label.setText(f"{v} px"))
        size_layout.addWidget(self.size_label)
        size_layout.addWidget(self.size_slider)
        size_layout.addWidget(self.size_val_label)
        size_layout.addStretch()
        box_scale_layout.addLayout(size_layout)
        appearance_layout.addWidget(box_scale)
