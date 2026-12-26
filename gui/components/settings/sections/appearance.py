"""Appearance and accessibility preferences section."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSlider, QVBoxLayout

from gui.components.settings.sections.base import SettingsSectionBase
from utils.locales import tr


class AppearanceSettingsSection(SettingsSectionBase):
    restart_check_requested = Signal()

    def __init__(self, theme_manager, parent=None, *, settings_manager=None, main_app=None):
        super().__init__(theme_manager, parent, settings_manager=settings_manager, main_app=main_app)
        self._appearance_debounce = QTimer(self)
        self._appearance_debounce.setSingleShot(True)
        self._appearance_debounce.setInterval(400)
        self._appearance_debounce.timeout.connect(self._do_save_appearance)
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

        self.theme_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.accent_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.font_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.scale_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.size_slider.valueChanged.connect(self.save_appearance_settings)

    def load_appearance_settings(self):
        """قراءة الثيم، الخط، السكيل، والحجم من الـ JSON وتطبيقهم على الواجهة"""
        self.theme_combo.blockSignals(True)
        self.accent_combo.blockSignals(True)
        self.font_combo.blockSignals(True)
        self.scale_combo.blockSignals(True)
        self.size_slider.blockSignals(True)

        mgr = self.main_app.settings_manager
        theme = mgr.get("theme", "auto")
        idx_theme = self.theme_combo.findData(theme)
        if idx_theme != -1:
            self.theme_combo.setCurrentIndex(idx_theme)

        accent = mgr.get("accent_theme", "orange")
        idx_accent = self.accent_combo.findData(accent)
        if idx_accent != -1:
            self.accent_combo.setCurrentIndex(idx_accent)

        font_family = mgr.get("font_family", "System Default")
        idx_font = self.font_combo.findData(font_family)
        if idx_font != -1:
            self.font_combo.setCurrentIndex(idx_font)

        scale = mgr.get("scaling", "auto")
        self.initial_scale = scale
        idx_scale = self.scale_combo.findData(scale)
        if idx_scale != -1:
            self.scale_combo.setCurrentIndex(idx_scale)

        font_size = mgr.get("font_size", 12)
        self.size_slider.setValue(font_size)

        self.theme_combo.blockSignals(False)
        self.accent_combo.blockSignals(False)
        self.font_combo.blockSignals(False)
        self.scale_combo.blockSignals(False)
        self.size_slider.blockSignals(False)


    def save_appearance_settings(self):
        """حفظ إعدادات المظهر دفعة واحدة وتطبيقها فوراً"""
        mgr = self.main_app.settings_manager
        mgr.set_many(
            {
                "theme": self.theme_combo.currentData(),
                "accent_theme": self.accent_combo.currentData(),
                "font_family": self.font_combo.currentData(),
                "scaling": self.scale_combo.currentData(),
                "font_size": self.size_slider.value(),
            }
        )
        self.restart_check_requested.emit()
        self._appearance_debounce.start()


    def _do_save_appearance(self):
        mgr = self.main_app.settings_manager
        self.main_app.apply_appearance(
            mgr.get("theme"), mgr.get("font_family"), mgr.get("font_size")
        )


    def retranslate_ui(self):
        self.theme_label.setText(tr("theme_label"))
        self.accent_label.setText(tr("accent_label"))
        self.font_label.setText(tr("font_label"))
        self.size_label.setText(tr("size_label"))
        self.scale_label.setText(tr("scale_label"))
        self.font_combo.setItemText(0, tr("font_system_default"))
        self.theme_combo.setItemText(0, tr("theme_system"))
        self.theme_combo.setItemText(1, tr("theme_light"))
        self.theme_combo.setItemText(2, tr("theme_dark"))
        self.accent_combo.setItemText(0, tr("accent_orange"))
        self.accent_combo.setItemText(1, tr("accent_blue"))
        self.accent_combo.setItemText(2, tr("accent_purple"))
        self.accent_combo.setItemText(3, tr("accent_green"))
        self.scale_combo.setItemText(0, tr("scale_auto"))
