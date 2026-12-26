"""Download paths, concurrency, bandwidth and cookie preferences."""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from gui.components.buttons import ToggleSwitch
from gui.components.settings.sections.base import SettingsSectionBase
from gui.icons import get_colored_icon
from gui.workers.download_command_builder import (
    DEFAULT_FILENAME_TEMPLATE,
    is_valid_filename_template,
)
from utils.locales import tr


class DownloadsSettingsSection(SettingsSectionBase):
    settings_changed = Signal()
    browse_path_requested = Signal()
    browse_audio_path_requested = Signal()
    speed_unit_toggle_requested = Signal()
    browse_cookies_requested = Signal()

    def __init__(self, theme_manager, parent=None, *, settings_manager=None, main_app=None):
        super().__init__(theme_manager, parent, settings_manager=settings_manager, main_app=main_app)
        self._downloads_debounce = QTimer(self)
        self._downloads_debounce.setSingleShot(True)
        self._downloads_debounce.setInterval(400)
        self._downloads_debounce.timeout.connect(self._do_save_downloads)
        self._build_ui()

    def _build_ui(self):
        downloads_layout = QVBoxLayout(self)
        downloads_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        downloads_layout.setSpacing(18)
        downloads_layout.setContentsMargins(0, 0, 0, 0)
        box_dl_path, box_dl_path_layout = self.create_group_box(tr("set_downloads"))
        path_layout = QHBoxLayout()
        self.path_label = QLabel(tr("path_label"))
        self.path_combo = QComboBox()
        self.path_combo.addItem(tr("path_downloads"), "downloads")
        self.path_combo.addItem(tr("path_always_ask"), "always_ask")
        self.path_combo.addItem(tr("path_custom"), "custom")
        self.btn_browse_path = QPushButton(tr("btn_browse"))
        self.btn_browse_path.setIconSize(QSize(16, 16))
        self.btn_browse_path.setFixedWidth(150)
        self.btn_browse_path.hide()
        self.btn_browse_path.clicked.connect(self.browse_path_requested.emit)
        path_layout.addWidget(self.path_label)
        path_layout.addWidget(self.path_combo)
        path_layout.addWidget(self.btn_browse_path)
        path_layout.addStretch()
        box_dl_path_layout.addLayout(path_layout)
        concurrent_layout = QHBoxLayout()
        self.concurrent_label = QLabel(tr("concurrent_label"))
        self.concurrent_combo = QComboBox()
        self.concurrent_combo.addItem("1", "1")
        self.concurrent_combo.addItem("3", "3")
        self.concurrent_combo.addItem("5", "5")
        self.concurrent_combo.addItem(tr("concurrent_custom"), "custom")
        self.concurrent_spin = QSpinBox()
        self.concurrent_spin.setRange(1, 20)
        self.concurrent_spin.setValue(3)
        self.concurrent_spin.setFixedWidth(70)
        self.concurrent_spin.hide()
        concurrent_layout.addWidget(self.concurrent_label)
        concurrent_layout.addWidget(self.concurrent_combo)
        concurrent_layout.addWidget(self.concurrent_spin)
        concurrent_layout.addStretch()
        box_dl_path_layout.addLayout(concurrent_layout)
        downloads_layout.addWidget(box_dl_path)

        box_defaults, box_defaults_layout = self.create_group_box(tr("download_defaults"))
        self.separate_audio_dir_cb = QCheckBox(tr("separate_audio_dir_label"))
        box_defaults_layout.addWidget(self.separate_audio_dir_cb)

        audio_dir_layout = QHBoxLayout()
        self.audio_output_dir_label = QLabel(tr("audio_output_dir_label"))
        self.audio_output_dir_input = QLineEdit()
        self.audio_output_dir_input.setReadOnly(True)
        self.btn_browse_audio_dir = QPushButton(tr("btn_browse"))
        self.btn_browse_audio_dir.setIconSize(QSize(16, 16))
        self.btn_browse_audio_dir.setFixedWidth(150)
        self.btn_browse_audio_dir.clicked.connect(self.browse_audio_path_requested.emit)
        audio_dir_layout.addWidget(self.audio_output_dir_label)
        audio_dir_layout.addWidget(self.audio_output_dir_input, 1)
        audio_dir_layout.addWidget(self.btn_browse_audio_dir)
        box_defaults_layout.addLayout(audio_dir_layout)

        template_layout = QHBoxLayout()
        self.filename_template_label = QLabel(tr("filename_template_label"))
        self.filename_template_input = QLineEdit()
        self.filename_template_input.setClearButtonEnabled(True)
        self.filename_template_input.setPlaceholderText(tr("filename_template_placeholder"))
        self.filename_template_input.setToolTip(tr("filename_template_tooltip"))
        template_layout.addWidget(self.filename_template_label)
        template_layout.addWidget(self.filename_template_input, 1)
        box_defaults_layout.addLayout(template_layout)

        self.create_playlist_folder_cb = QCheckBox(tr("default_create_playlist_folder"))
        self.number_playlist_items_cb = QCheckBox(tr("default_number_playlist_items"))
        box_defaults_layout.addWidget(self.create_playlist_folder_cb)
        box_defaults_layout.addWidget(self.number_playlist_items_cb)

        preset_layout = QHBoxLayout()
        self.default_preset_label = QLabel(tr("default_preset_label"))
        self.default_preset_combo = QComboBox()
        self.default_preset_combo.addItem(tr("adv_best_video"), "best_video")
        for height in (1080, 720, 480, 360):
            self.default_preset_combo.addItem(f"{height}p", f"{height}p")
        self.default_preset_combo.addItem(tr("adv_best_audio"), "best_audio")
        preset_layout.addWidget(self.default_preset_label)
        preset_layout.addWidget(self.default_preset_combo)
        preset_layout.addStretch()
        box_defaults_layout.addLayout(preset_layout)

        fragments_layout = QHBoxLayout()
        self.concurrent_fragments_label = QLabel(tr("concurrent_fragments_label"))
        self.concurrent_fragments_spin = QSpinBox()
        self.concurrent_fragments_spin.setRange(1, 16)
        self.concurrent_fragments_spin.setFixedWidth(90)
        fragments_layout.addWidget(self.concurrent_fragments_label)
        fragments_layout.addWidget(self.concurrent_fragments_spin)
        fragments_layout.addStretch()
        box_defaults_layout.addLayout(fragments_layout)
        downloads_layout.addWidget(box_defaults)

        self.separate_audio_dir_cb.toggled.connect(self.settings_changed.emit)
        self.create_playlist_folder_cb.toggled.connect(self.settings_changed.emit)
        self.number_playlist_items_cb.toggled.connect(self.settings_changed.emit)
        self.default_preset_combo.currentIndexChanged.connect(self.settings_changed.emit)
        self.concurrent_fragments_spin.valueChanged.connect(self.settings_changed.emit)

        box_speed, box_speed_layout = self.create_group_box(tr("bandwidth_and_quality"))
        speed_layout = QHBoxLayout()
        self.speed_label = QLabel(tr("speed_label"))
        self.speed_combo = QComboBox()
        self.speed_combo.addItem(tr("speed_unlimited"), "unlimited")
        self.speed_combo.addItem("2 MB/s", "2M")
        self.speed_combo.addItem("1 MB/s", "1M")
        self.speed_combo.addItem("500 KB/s", "500K")
        self.speed_combo.addItem(tr("speed_custom"), "custom")
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(1, 99999)
        self.speed_spin.setValue(100)
        self.speed_spin.setFixedWidth(100)
        self.speed_spin.hide()
        self.btn_speed_unit = QPushButton("KB")
        self.btn_speed_unit.setObjectName("btn_speed_unit")
        self.btn_speed_unit.setFixedWidth(50)
        self.btn_speed_unit.hide()
        self.btn_speed_unit.clicked.connect(self.speed_unit_toggle_requested.emit)
        speed_layout.addWidget(self.speed_label)
        speed_layout.addWidget(self.speed_combo)
        speed_layout.addWidget(self.speed_spin)
        speed_layout.addWidget(self.btn_speed_unit)
        speed_layout.addStretch()
        box_speed_layout.addLayout(speed_layout)
        fallback_quality_layout = QHBoxLayout()
        self.quality_fallback_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.quality_fallback_lbl = QLabel(tr("quality_fallback_label"))
        self.quality_fallback_lbl.setStyleSheet("background: transparent;")
        self.quality_fallback_info_icon = QLabel()
        self.quality_fallback_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                16, 16
            )
        )
        self.quality_fallback_info_icon.setToolTip(tr("quality_fallback_tooltip"))
        fallback_quality_layout.addWidget(self.quality_fallback_cb)
        fallback_quality_layout.addWidget(self.quality_fallback_lbl)
        fallback_quality_layout.addWidget(self.quality_fallback_info_icon)
        fallback_quality_layout.addStretch()
        box_speed_layout.addLayout(fallback_quality_layout)

        mix_limit_layout = QHBoxLayout()
        self.mix_label = QLabel(tr("mix_limit_lbl"))
        self.mix_combo = QComboBox()
        self.mix_combo.addItem("25", 25)
        self.mix_combo.addItem("50", 50)
        self.mix_combo.addItem("100", 100)
        self.mix_combo.addItem("200", 200)
        self.mix_combo.addItem("400", 400)
        self.mix_combo.addItem(tr("mix_custom"), -1)
        self.mix_combo.setFixedWidth(110)
        self.mix_custom_spin = QSpinBox()
        self.mix_custom_spin.setRange(1, 500)
        self.mix_custom_spin.setFixedWidth(80)
        self.mix_custom_spin.hide()

        def on_mix_combo_changed():
            if self.mix_combo.currentData() == -1:
                self.mix_custom_spin.show()
            else:
                self.mix_custom_spin.hide()
            self.settings_changed.emit()

        self.mix_combo.currentIndexChanged.connect(on_mix_combo_changed)
        self.mix_custom_spin.valueChanged.connect(self.settings_changed.emit)

        mix_limit_layout.addWidget(self.mix_label)
        mix_limit_layout.addWidget(self.mix_combo)
        mix_limit_layout.addWidget(self.mix_custom_spin)
        mix_limit_layout.addStretch()
        box_speed_layout.addLayout(mix_limit_layout)
        downloads_layout.addWidget(box_speed)

        box_cookies, box_cookies_layout = self.create_group_box(tr("set_cookies"))
        cookies_src_layout = QHBoxLayout()
        self.cookies_src_label = QLabel(tr("cookies_source_label"))
        self.cookies_src_combo = QComboBox()
        self.cookies_src_combo.addItem(tr("cookies_none"), "none")
        self.cookies_src_combo.addItem("Chrome", "chrome")
        self.cookies_src_combo.addItem("Firefox", "firefox")
        self.cookies_src_combo.addItem("Edge", "edge")
        self.cookies_src_combo.addItem("Brave", "brave")
        self.cookies_src_combo.addItem("Opera", "opera")
        self.cookies_src_combo.addItem("Safari", "safari")
        self.cookies_src_combo.addItem("Vivaldi", "vivaldi")
        self.cookies_src_combo.addItem(tr("cookies_custom"), "custom")
        self.cookies_src_combo.setFixedWidth(180)

        cookies_src_layout.addWidget(self.cookies_src_label)
        cookies_src_layout.addWidget(self.cookies_src_combo)
        cookies_src_layout.addStretch()
        box_cookies_layout.addLayout(cookies_src_layout)

        self.cookies_path_layout = QHBoxLayout()
        self.cookies_path_label = QLabel(tr("cookies_file_label"))
        self.btn_browse_cookies = QPushButton(tr("btn_browse_cookies"))
        self.btn_browse_cookies.setIconSize(QSize(16, 16))
        self.btn_browse_cookies.setFixedWidth(150)
        self.btn_browse_cookies.clicked.connect(self.browse_cookies_requested.emit)

        self.cookies_path_layout.addWidget(self.cookies_path_label)
        self.cookies_path_layout.addWidget(self.btn_browse_cookies)
        self.cookies_path_layout.addStretch()
        box_cookies_layout.addLayout(self.cookies_path_layout)

        downloads_layout.addWidget(box_cookies)

        box_network, box_network_layout = self.create_group_box(tr("advanced_network_options"))
        proxy_layout = QHBoxLayout()
        self.proxy_label = QLabel(tr("proxy_label"))
        self.proxy_input = QLineEdit()
        self.proxy_input.setClearButtonEnabled(True)
        self.proxy_input.setPlaceholderText(tr("proxy_placeholder"))
        proxy_layout.addWidget(self.proxy_label)
        proxy_layout.addWidget(self.proxy_input, 1)
        box_network_layout.addLayout(proxy_layout)

        args_layout = QHBoxLayout()
        self.custom_ytdlp_args_label = QLabel(tr("custom_ytdlp_args_label"))
        self.custom_ytdlp_args_input = QLineEdit()
        self.custom_ytdlp_args_input.setClearButtonEnabled(True)
        self.custom_ytdlp_args_input.setPlaceholderText(tr("custom_ytdlp_args_placeholder"))
        args_layout.addWidget(self.custom_ytdlp_args_label)
        args_layout.addWidget(self.custom_ytdlp_args_input, 1)
        box_network_layout.addLayout(args_layout)
        downloads_layout.addWidget(box_network)

        self.settings_changed.connect(self.save_downloads_settings)
        self.speed_unit_toggle_requested.connect(self.toggle_speed_unit_action)
        self.path_combo.currentIndexChanged.connect(self.toggle_path_widgets_visibility)
        self.path_combo.currentIndexChanged.connect(self.settings_changed.emit)
        self.speed_combo.currentIndexChanged.connect(self.toggle_speed_widgets_visibility)
        self.speed_combo.currentIndexChanged.connect(self.settings_changed.emit)
        self.speed_spin.valueChanged.connect(self.smart_speed_conversion_check)
        self.speed_spin.valueChanged.connect(self.settings_changed.emit)
        self.concurrent_combo.currentIndexChanged.connect(self.toggle_concurrent_widgets_visibility)
        self.concurrent_combo.currentIndexChanged.connect(self.settings_changed.emit)
        self.concurrent_spin.valueChanged.connect(self.settings_changed.emit)
        self.cookies_src_combo.currentIndexChanged.connect(self.toggle_cookies_widgets_visibility)
        self.cookies_src_combo.currentIndexChanged.connect(self.settings_changed.emit)
        self.separate_audio_dir_cb.toggled.connect(self.toggle_audio_path_widgets_visibility)
        self.quality_fallback_cb.toggled.connect(self.settings_changed.emit)
        self.proxy_input.editingFinished.connect(self.settings_changed.emit)
        self.custom_ytdlp_args_input.editingFinished.connect(self.settings_changed.emit)
        self.filename_template_input.editingFinished.connect(self.settings_changed.emit)

    def toggle_path_widgets_visibility(self):
        """إظهار زر التصفح فقط لو تم اختيار مخصص"""
        is_custom = self.path_combo.currentData() == "custom"
        self.btn_browse_path.setVisible(is_custom)


    def toggle_speed_widgets_visibility(self):
        """إظهار الـ SpinBox وزر الوحدة فقط لو تم اختيار مخصص للسرعة"""
        is_custom = self.speed_combo.currentData() == "custom"
        self.speed_spin.setVisible(is_custom)
        self.btn_speed_unit.setVisible(is_custom)


    def toggle_concurrent_widgets_visibility(self):
        """إظهار الـ SpinBox المخصص للتحميلات المتزامنة"""
        is_custom = self.concurrent_combo.currentData() == "custom"
        self.concurrent_spin.setVisible(is_custom)


    def choose_folder_dialog_action(self):
        """دالة فتح الفايل دايلاوج وتحديث اسم الزرار (مبدئية للجزء الأول)"""
        from PySide6.QtWidgets import QFileDialog

        folder = QFileDialog.getExistingDirectory(
            self, tr("path_custom"), self.main_app.last_save_dir
        )
        if folder:
            self.custom_selected_path = folder
            self._update_browse_button_labels()
            self.save_downloads_settings()


    def choose_audio_folder_dialog_action(self):
        """Choose the dedicated destination folder for audio downloads."""
        from PySide6.QtWidgets import QFileDialog

        current = self.audio_output_dir_input.text().strip()
        folder = QFileDialog.getExistingDirectory(
            self, tr("audio_output_dir_label"), current or os.path.expanduser("~/Music")
        )
        if folder:
            self.audio_output_dir_input.setText(folder)
            self.audio_output_dir_input.setToolTip(folder)
            self.btn_browse_audio_dir.setToolTip(folder)
            self.save_downloads_settings()


    def toggle_audio_path_widgets_visibility(self):
        """Enable the audio destination controls only when split output is active."""
        enabled = self.separate_audio_dir_cb.isChecked()
        self.audio_output_dir_input.setEnabled(enabled)
        self.btn_browse_audio_dir.setEnabled(enabled)


    def toggle_speed_unit_action(self):
        """التبديل اللحظي لعنوان زرار الوحدة بين KB و MB عند الضغط عليه"""
        current_unit = self.btn_speed_unit.text()
        self.btn_speed_unit.setText("MB" if current_unit == "KB" else "KB")
        self.smart_speed_conversion_check(self.speed_spin.value())


    def smart_speed_conversion_check(self, value):
        """تحويل قيم الحجم تلقائيًا عند تغيير الوحدة."""
        if self.btn_speed_unit.text() == "KB" and value >= 1024:
            self.speed_spin.blockSignals(True)
            self.speed_spin.setValue(value / 1024)
            self.btn_speed_unit.setText("MB")
            self.speed_spin.blockSignals(False)


    def load_downloads_settings(self):
        """قراءة إعدادات التنزيلات المحفوظة وتطبيقها على عناصر الواجهة بدقة"""
        self.path_combo.blockSignals(True)
        self.speed_combo.blockSignals(True)
        self.speed_spin.blockSignals(True)
        self.concurrent_combo.blockSignals(True)
        self.concurrent_spin.blockSignals(True)
        self.quality_fallback_cb.blockSignals(True)
        self.mix_combo.blockSignals(True)
        self.mix_custom_spin.blockSignals(True)
        self.cookies_src_combo.blockSignals(True)
        self.separate_audio_dir_cb.blockSignals(True)
        self.create_playlist_folder_cb.blockSignals(True)
        self.number_playlist_items_cb.blockSignals(True)
        self.default_preset_combo.blockSignals(True)
        self.concurrent_fragments_spin.blockSignals(True)

        mgr = self.main_app.settings_manager
        path_type = mgr.get("download_path_type", "downloads")
        idx = self.path_combo.findData(path_type)
        if idx != -1:
            self.path_combo.setCurrentIndex(idx)
        self.custom_selected_path = mgr.get("custom_path", "")
        speed_type = mgr.get("speed_limit_type", "unlimited")
        idx = self.speed_combo.findData(speed_type)
        if idx != -1:
            self.speed_combo.setCurrentIndex(idx)
        self.speed_spin.setValue(mgr.get("custom_speed_value", 100))
        self.btn_speed_unit.setText(mgr.get("custom_speed_unit", "KB"))
        concurrent_type = mgr.get("concurrent_type", "3")
        idx = self.concurrent_combo.findData(concurrent_type)
        if idx != -1:
            self.concurrent_combo.setCurrentIndex(idx)
        self.concurrent_spin.setValue(mgr.get("custom_concurrent_value", 3))
        self.quality_fallback_cb.setChecked(mgr.get("quality_fallback", True))
        limit_val = mgr.get("mix_playlist_limit", 50)
        std_opts = [25, 50, 100, 200, 400]
        if limit_val in std_opts:
            idx = self.mix_combo.findData(limit_val)
            if idx != -1:
                self.mix_combo.setCurrentIndex(idx)
            self.mix_custom_spin.hide()
        else:
            idx = self.mix_combo.findData(-1)
            if idx != -1:
                self.mix_combo.setCurrentIndex(idx)
            self.mix_custom_spin.setValue(limit_val)
            self.mix_custom_spin.show()

        cookies_type = mgr.get("cookies_type", "none")
        idx = self.cookies_src_combo.findData(cookies_type)
        if idx != -1:
            self.cookies_src_combo.setCurrentIndex(idx)
        self.custom_cookies_selected_path = mgr.get("custom_cookies_path", "")
        self.proxy_input.setText(mgr.get("proxy", ""))
        self.custom_ytdlp_args_input.setText(mgr.get("custom_ytdlp_args", ""))
        self.separate_audio_dir_cb.setChecked(mgr.get("separate_audio_dir", False))
        audio_dir = mgr.get("audio_dir", "")
        self.audio_output_dir_input.setText(audio_dir)
        self.audio_output_dir_input.setToolTip(audio_dir)
        self.btn_browse_audio_dir.setToolTip(audio_dir)
        self.filename_template_input.setText(
            mgr.get("filename_template", "%(title)s.%(ext)s")
        )
        self.create_playlist_folder_cb.setChecked(mgr.get("create_playlist_folder", True))
        self.number_playlist_items_cb.setChecked(mgr.get("number_playlist_items", True))
        preset_index = self.default_preset_combo.findData(
            mgr.get("default_preset", "best_video")
        )
        self.default_preset_combo.setCurrentIndex(max(0, preset_index))
        self.concurrent_fragments_spin.setValue(
            max(1, min(16, int(mgr.get("concurrent_fragments", 4))))
        )

        self.path_combo.blockSignals(False)
        self.speed_combo.blockSignals(False)
        self.speed_spin.blockSignals(False)
        self.concurrent_combo.blockSignals(False)
        self.concurrent_spin.blockSignals(False)
        self.quality_fallback_cb.blockSignals(False)
        self.mix_combo.blockSignals(False)
        self.mix_custom_spin.blockSignals(False)
        self.cookies_src_combo.blockSignals(False)
        self.separate_audio_dir_cb.blockSignals(False)
        self.create_playlist_folder_cb.blockSignals(False)
        self.number_playlist_items_cb.blockSignals(False)
        self.default_preset_combo.blockSignals(False)
        self.concurrent_fragments_spin.blockSignals(False)
        self.toggle_audio_path_widgets_visibility()
        self.toggle_path_widgets_visibility()
        self.toggle_speed_widgets_visibility()
        self.toggle_concurrent_widgets_visibility()
        self.toggle_cookies_widgets_visibility()
        self._update_browse_button_labels()


    def _update_browse_button_labels(self):
        folder_path = getattr(self, "custom_selected_path", "")
        cookies_path = getattr(self, "custom_cookies_selected_path", "")

        self.btn_browse_path.setText(
            (os.path.basename(os.path.normpath(folder_path)) or folder_path)
            if folder_path
            else tr("btn_browse")
        )
        self.btn_browse_path.setToolTip(folder_path)
        self.btn_browse_cookies.setText(
            (os.path.basename(os.path.normpath(cookies_path)) or cookies_path)
            if cookies_path
            else tr("btn_browse_cookies")
        )
        self.btn_browse_cookies.setToolTip(cookies_path)


    def _do_save_downloads(self):
        """حفظ إعدادات التنزيلات دفعة واحدة في عملية كتابة واحدة"""
        mgr = self.main_app.settings_manager
        filename_template = (
            self.filename_template_input.text().strip() or DEFAULT_FILENAME_TEMPLATE
        )
        if not is_valid_filename_template(filename_template):
            QMessageBox.warning(
                self, tr("settings_title"), tr("filename_template_invalid")
            )
            self.filename_template_input.setText(
                mgr.get("filename_template", DEFAULT_FILENAME_TEMPLATE)
            )
            return
        mix_data = self.mix_combo.currentData()
        mix_limit = self.mix_custom_spin.value() if mix_data == -1 else mix_data
        mgr.set_many(
            {
                "download_path_type": self.path_combo.currentData(),
                "custom_path": getattr(self, "custom_selected_path", ""),
                "speed_limit_type": self.speed_combo.currentData(),
                "custom_speed_value": self.speed_spin.value(),
                "custom_speed_unit": self.btn_speed_unit.text(),
                "concurrent_type": self.concurrent_combo.currentData(),
                "custom_concurrent_value": self.concurrent_spin.value(),
                "quality_fallback": self.quality_fallback_cb.isChecked(),
                "mix_playlist_limit": mix_limit,
                "cookies_type": self.cookies_src_combo.currentData(),
                "custom_cookies_path": getattr(self, "custom_cookies_selected_path", ""),
                "proxy": self.proxy_input.text().strip(),
                "custom_ytdlp_args": self.custom_ytdlp_args_input.text().strip(),
                "separate_audio_dir": self.separate_audio_dir_cb.isChecked(),
                "audio_dir": self.audio_output_dir_input.text().strip(),
                "filename_template": filename_template,
                "concurrent_fragments": self.concurrent_fragments_spin.value(),
                "default_preset": self.default_preset_combo.currentData(),
                "create_playlist_folder": self.create_playlist_folder_cb.isChecked(),
                "number_playlist_items": self.number_playlist_items_cb.isChecked(),
            }
        )
        self.main_app.update_app_download_rules(mgr.get_all())


    def save_downloads_settings(self):
        self._downloads_debounce.start()


    def toggle_cookies_widgets_visibility(self):
        is_custom = self.cookies_src_combo.currentData() == "custom"
        self.cookies_path_label.setVisible(is_custom)
        self.btn_browse_cookies.setVisible(is_custom)


    def choose_cookies_file_dialog_action(self):
        file_filter = f"{tr('text_files_filter')} (*.txt);;{tr('all_files_filter')} (*)"
        file_path, _ = QFileDialog.getOpenFileName(self, tr("select_cookies_file"), "", file_filter)
        if file_path:
            self.custom_cookies_selected_path = file_path
            self._update_browse_button_labels()
            self.save_downloads_settings()


    def retranslate_ui(self):
        self.path_label.setText(tr("path_label"))
        self._update_browse_button_labels()
        self.speed_label.setText(tr("speed_label"))
        self.concurrent_label.setText(tr("concurrent_label"))
        self.quality_fallback_lbl.setText(tr("quality_fallback_label"))
        self.separate_audio_dir_cb.setText(tr("separate_audio_dir_label"))
        self.audio_output_dir_label.setText(tr("audio_output_dir_label"))
        self.filename_template_label.setText(tr("filename_template_label"))
        self.filename_template_input.setPlaceholderText(tr("filename_template_placeholder"))
        self.filename_template_input.setToolTip(tr("filename_template_tooltip"))
        self.create_playlist_folder_cb.setText(tr("default_create_playlist_folder"))
        self.number_playlist_items_cb.setText(tr("default_number_playlist_items"))
        self.default_preset_label.setText(tr("default_preset_label"))
        self.default_preset_combo.setItemText(0, tr("adv_best_video"))
        self.default_preset_combo.setItemText(
            self.default_preset_combo.count() - 1, tr("adv_best_audio")
        )
        self.concurrent_fragments_label.setText(tr("concurrent_fragments_label"))
        self.proxy_label.setText(tr("proxy_label"))
        self.proxy_input.setPlaceholderText(tr("proxy_placeholder"))
        self.custom_ytdlp_args_label.setText(tr("custom_ytdlp_args_label"))
        self.custom_ytdlp_args_input.setPlaceholderText(tr("custom_ytdlp_args_placeholder"))
        self.cookies_src_label.setText(tr("cookies_source_label"))
        self.cookies_path_label.setText(tr("cookies_file_label"))
        self.btn_browse_cookies.setText(tr("btn_browse_cookies"))
        self.path_combo.setItemText(0, tr("path_downloads"))
        self.path_combo.setItemText(1, tr("path_always_ask"))
        self.path_combo.setItemText(2, tr("path_custom"))
        self.speed_combo.setItemText(0, tr("speed_unlimited"))
        self.speed_combo.setItemText(4, tr("speed_custom"))
        self.mix_combo.setItemText(5, tr("mix_custom"))
        self.cookies_src_combo.setItemText(0, tr("cookies_none"))
        self.cookies_src_combo.setItemText(8, tr("cookies_custom"))
        self._update_browse_button_labels()

    def update_icon_colors(self, icon_color):
        self.btn_browse_path.setIcon(
            get_colored_icon("assets/icons/folder-open.svg", icon_color)
        )
        self.btn_browse_cookies.setIcon(
            get_colored_icon("assets/icons/file-text.svg", icon_color)
        )
        self.quality_fallback_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
        )
