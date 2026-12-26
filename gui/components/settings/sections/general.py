"""General application preferences section."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from gui.components.buttons import ToggleSwitch
from gui.components.settings.engine_tools import EngineToolsWidget
from gui.components.settings.sections.base import SettingsSectionBase
from gui.icons import get_colored_icon
from utils.locales import UI_LANGUAGE_OPTIONS, tr


class GeneralSettingsSection(SettingsSectionBase):
    reset_requested = Signal()
    restart_check_requested = Signal()

    def __init__(
        self, theme_manager, download_manager, parent=None, settings_manager=None, main_app=None
    ):
        super().__init__(theme_manager, parent, settings_manager=settings_manager, main_app=main_app)
        self.download_manager = download_manager
        self.settings_manager = settings_manager
        self._build_ui()

    def _build_ui(self):
        general_layout = QVBoxLayout(self)
        general_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        general_layout.setSpacing(15)
        general_layout.setContentsMargins(0, 0, 0, 0)
        box_gen, box_gen_layout = self.create_group_box(tr("set_general"))
        lang_layout = QHBoxLayout()
        self.lang_label = QLabel(tr("lang_label"))
        self.lang_combo = QComboBox()
        self.lang_combo.setFixedWidth(180)
        for language_code, translation_key in UI_LANGUAGE_OPTIONS:
            self.lang_combo.addItem(tr(translation_key), language_code)
        lang_layout.addWidget(self.lang_label)
        lang_layout.addWidget(self.lang_combo)
        lang_layout.addStretch()
        box_gen_layout.addLayout(lang_layout)
        # Notifications Row
        noti_layout = QHBoxLayout()
        noti_layout.setContentsMargins(0, 0, 0, 0)
        noti_layout.setSpacing(8)
        self.noti_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.noti_cb.setChecked(True)
        self.noti_lbl = QLabel(tr("enable_notifications"))
        self.noti_lbl.setStyleSheet("background: transparent;")
        noti_layout.addWidget(self.noti_cb)
        noti_layout.addWidget(self.noti_lbl)
        noti_layout.addStretch()
        box_gen_layout.addLayout(noti_layout)

        # Show thumbnails Row
        show_thumbnails_layout = QHBoxLayout()
        show_thumbnails_layout.setContentsMargins(0, 0, 0, 0)
        show_thumbnails_layout.setSpacing(8)
        self.show_thumbnails_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.show_thumbnails_cb.setChecked(True)
        self.show_thumbnails_lbl = QLabel(tr("show_thumbnails_inspect"))
        self.show_thumbnails_lbl.setStyleSheet("background: transparent;")
        show_thumbnails_layout.addWidget(self.show_thumbnails_cb)
        show_thumbnails_layout.addWidget(self.show_thumbnails_lbl)
        show_thumbnails_layout.addStretch()
        box_gen_layout.addLayout(show_thumbnails_layout)
        general_layout.addWidget(box_gen)

        box_bg, box_bg_layout = self.create_group_box(tr("set_background"))

        # 1. Clipboard Monitor Row (on top)
        clipboard_monitor_layout = QHBoxLayout()
        clipboard_monitor_layout.setContentsMargins(0, 0, 0, 0)
        clipboard_monitor_layout.setSpacing(8)

        self.clipboard_monitor_cb = ToggleSwitch(theme_manager=self.theme_manager)
        tooltip_txt = tr("clipboard_monitor_tooltip")
        self.clipboard_monitor_cb.setToolTip(tooltip_txt)

        self.clipboard_monitor_lbl = QLabel(tr("clipboard_monitor_label"))
        self.clipboard_monitor_lbl.setStyleSheet("background: transparent;")

        self.info_lbl = QLabel()
        self.info_lbl.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                14, 14
            )
        )
        self.info_lbl.setToolTip(tooltip_txt)

        clipboard_monitor_layout.addWidget(self.clipboard_monitor_cb)
        clipboard_monitor_layout.addWidget(self.clipboard_monitor_lbl)
        clipboard_monitor_layout.addWidget(self.info_lbl)
        clipboard_monitor_layout.addStretch()
        box_bg_layout.addLayout(clipboard_monitor_layout)

        # 2. Run in background Row (on bottom)
        run_bg_layout = QHBoxLayout()
        run_bg_layout.setContentsMargins(0, 0, 0, 0)
        run_bg_layout.setSpacing(8)

        self.run_bg_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.run_bg_lbl = QLabel(tr("run_in_background_label"))
        self.run_bg_lbl.setStyleSheet("background: transparent;")

        run_bg_layout.addWidget(self.run_bg_cb)
        run_bg_layout.addWidget(self.run_bg_lbl)
        run_bg_layout.addStretch()
        box_bg_layout.addLayout(run_bg_layout)

        general_layout.addWidget(box_bg)

        self.engine_tools_widget = EngineToolsWidget(
            download_manager=self.download_manager,
            theme_manager=self.theme_manager,
            parent=self,
            settings_manager=self.settings_manager,
        )
        general_layout.addWidget(self.engine_tools_widget)

        box_reset, box_reset_layout = self.create_group_box(tr("danger_zone"))
        self.btn_reset_defaults = QPushButton(tr("btn_reset_defaults"))
        self.btn_reset_defaults.setStyleSheet("""
            QPushButton {
                background-color: #ef4444;
                color: #ffffff;
                font-weight: bold;
                border-radius: 8px;
                padding: 8px 15px;
            }
            QPushButton:hover {
                background-color: #dc2626;
            }
        """)
        self.btn_reset_defaults.clicked.connect(self.reset_requested.emit)
        box_reset_layout.addWidget(self.btn_reset_defaults)
        general_layout.addWidget(box_reset)

        self.lang_combo.currentIndexChanged.connect(self.save_general_settings)
        self.noti_cb.toggled.connect(self.save_general_settings)
        self.show_thumbnails_cb.toggled.connect(self.save_general_settings)
        self.run_bg_cb.toggled.connect(self.save_general_settings)
        self.clipboard_monitor_cb.toggled.connect(self.save_general_settings)

    def load_general_settings(self):
        """قراءة الإعدادات المحفوظة من الـ JSON وتطبيقها على الواجهة"""
        self.lang_combo.blockSignals(True)
        self.noti_cb.blockSignals(True)
        self.show_thumbnails_cb.blockSignals(True)
        self.run_bg_cb.blockSignals(True)
        self.clipboard_monitor_cb.blockSignals(True)

        mgr = self.main_app.settings_manager
        if not hasattr(self, "_setting_signal_connected"):
            mgr.setting_changed.connect(
                self._on_setting_changed_externally, Qt.ConnectionType.QueuedConnection
            )
            self._setting_signal_connected = True

        lang = mgr.get("language", "system")
        self.initial_lang = lang
        idx = self.lang_combo.findData(lang)
        if idx != -1:
            self.lang_combo.setCurrentIndex(idx)
        self.noti_cb.setChecked(mgr.get("notifications", True))
        self.show_thumbnails_cb.setChecked(mgr.get("show_thumbnails", True))
        self.run_bg_cb.setChecked(mgr.get("run_in_background", False))
        self.clipboard_monitor_cb.setChecked(mgr.get("clipboard_monitor", True))

        self.lang_combo.blockSignals(False)
        self.noti_cb.blockSignals(False)
        self.show_thumbnails_cb.blockSignals(False)
        self.run_bg_cb.blockSignals(False)
        self.clipboard_monitor_cb.blockSignals(False)


    def _on_setting_changed_externally(self, key, value):
        if key == "clipboard_monitor" and hasattr(self, "clipboard_monitor_cb"):
            self.clipboard_monitor_cb.blockSignals(True)
            self.clipboard_monitor_cb.setChecked(bool(value))
            self.clipboard_monitor_cb.blockSignals(False)


    def save_general_settings(self):
        """حفظ قيم اللغة والإشعارات دفعة واحدة وتحديث اختصار بدء التشغيل فقط عند تغير حالة العمل في الخلفية"""
        mgr = self.main_app.settings_manager
        old_run_bg = mgr.get("run_in_background", False)
        run_bg = self.run_bg_cb.isChecked()

        updates = {
            "language": self.lang_combo.currentData(),
            "notifications": self.noti_cb.isChecked(),
            "show_thumbnails": self.show_thumbnails_cb.isChecked(),
            "run_in_background": run_bg,
            "clipboard_monitor": self.clipboard_monitor_cb.isChecked(),
        }
        mgr.set_many(updates)
        self.restart_check_requested.emit()
        if old_run_bg != run_bg:
            self.main_app.system_controller.update_startup_shortcut(run_bg)


    def retranslate_ui(self):
        self.lang_label.setText(tr("lang_label"))
        self.noti_lbl.setText(tr("enable_notifications"))
        self.show_thumbnails_lbl.setText(tr("show_thumbnails_inspect"))
        self.clipboard_monitor_lbl.setText(tr("clipboard_monitor_label"))
        self.run_bg_lbl.setText(tr("run_in_background_label"))
        self.clipboard_monitor_cb.setToolTip(tr("clipboard_monitor_tooltip"))
        self.info_lbl.setToolTip(tr("clipboard_monitor_tooltip"))
        self.btn_reset_defaults.setText(tr("btn_reset_defaults"))
        for index, (_, translation_key) in enumerate(UI_LANGUAGE_OPTIONS):
            self.lang_combo.setItemText(index, tr(translation_key))
        self.engine_tools_widget.retranslate_ui()

    def update_icon_colors(self, icon_color):
        self.info_lbl.setPixmap(
            get_colored_icon("assets/icons/info.svg", icon_color).pixmap(14, 14)
        )

    def update_accent_colors(self):
        super().update_accent_colors()
        self.engine_tools_widget.update_accent_colors()
