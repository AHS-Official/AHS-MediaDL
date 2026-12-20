import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QFontDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.icons import get_colored_icon
from utils.locales import UI_LANGUAGE_OPTIONS, tr


class SettingsPage(QWidget):
    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self._appearance_debounce = QTimer(self)
        self._appearance_debounce.setSingleShot(True)
        self._appearance_debounce.setInterval(400)  # 400 milliseconds
        self._appearance_debounce.timeout.connect(self._do_save_appearance)
        self._downloads_debounce = QTimer(self)
        self._downloads_debounce.setSingleShot(True)
        self._downloads_debounce.setInterval(400)  # 400 milliseconds
        self._downloads_debounce.timeout.connect(self._do_save_downloads)
        self.initUI()

    def initUI(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(15)
        top_bar = QHBoxLayout()
        self.btn_back = QPushButton()
        self.btn_back.setIcon(
            get_colored_icon(
                "assets/icons/arrow-left.svg", self.main_app.theme_manager.get_theme_color()
            )
        )
        self.btn_back.setIconSize(QSize(20, 20))
        self.btn_back.setFixedSize(35, 35)
        self.btn_back.clicked.connect(lambda: self.main_app.navigation_controller.change_page(0))
        top_bar.addWidget(self.btn_back)
        self.title_lbl = QLabel(tr("settings_title"))
        self.title_lbl.setStyleSheet("font-size: 16px; font-weight: bold;")
        top_bar.addWidget(self.title_lbl)
        self.toast_label = QLabel("")
        self.toast_label.setStyleSheet(
            f"color: {self.main_app.theme_manager.get_accent_hex()}; font-weight: bold; margin-left: 15px;"
        )
        top_bar.addWidget(self.toast_label)
        top_bar.addStretch()
        self.btn_restart = QPushButton(tr("btn_restart"))
        self.btn_restart.setIcon(
            get_colored_icon(
                "assets/icons/restart.svg", self.main_app.theme_manager.get_theme_color()
            )
        )
        self.btn_restart.setIconSize(QSize(16, 16))
        self.btn_restart.setMinimumWidth(140)
        self.btn_restart.setStyleSheet(
            f"background-color: {self.main_app.theme_manager.get_accent_hex()}; color: #ffffff; font-weight: bold; padding: 6px 15px; border-radius: 4px;"
        )
        self.btn_restart.hide()
        self.btn_restart.clicked.connect(self.restart_application)
        top_bar.addWidget(self.btn_restart)
        main_layout.addLayout(top_bar)
        self.settings_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.settings_splitter.setHandleWidth(4)
        self.categories_list = QListWidget()
        self.categories_list.setMinimumWidth(150)
        self.categories_list.setMaximumWidth(300)
        self.categories_list.setStyleSheet("""
            QListWidget { border-right: none; background: transparent; }
            QListWidget::item { padding: 8px 12px; border-radius: 5px; font-size: 13px; }
        """)
        self.item_general = QListWidgetItem(
            get_colored_icon(
                "assets/icons/settings.svg", self.main_app.theme_manager.get_theme_color()
            ),
            tr("set_general"),
        )
        self.item_appearance = QListWidgetItem(
            get_colored_icon(
                "assets/icons/palette.svg", self.main_app.theme_manager.get_theme_color()
            ),
            tr("set_appearance"),
        )
        self.item_downloads = QListWidgetItem(
            get_colored_icon(
                "assets/icons/download.svg", self.main_app.theme_manager.get_theme_color()
            ),
            tr("set_downloads"),
        )
        self.item_subtitles = QListWidgetItem(
            get_colored_icon(
                "assets/icons/globe.svg", self.main_app.theme_manager.get_theme_color()
            ),
            tr("set_subtitles"),
        )
        self.item_output = QListWidgetItem(
            get_colored_icon(
                "assets/icons/package.svg", self.main_app.theme_manager.get_theme_color()
            ),
            tr("set_output_format"),
        )
        self.categories_list.addItem(self.item_general)
        self.categories_list.addItem(self.item_appearance)
        self.categories_list.addItem(self.item_downloads)
        self.categories_list.addItem(self.item_subtitles)
        self.categories_list.addItem(self.item_output)
        self.categories_list.setIconSize(QSize(18, 18))
        self.categories_list.currentRowChanged.connect(self.change_section)
        self.settings_splitter.addWidget(self.categories_list)
        self.sections_stack = QStackedWidget()
        self.settings_splitter.addWidget(self.sections_stack)
        self.settings_splitter.setSizes([180, 500])

        def make_scroll_section(section_widget):
            """Wrap a settings section in a non-horizontal scrolling area."""
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(section_widget)
            return scroll

        from gui.components.settings.sections import (
            AppearanceSettingsSection,
            DownloadsSettingsSection,
            GeneralSettingsSection,
            OutputSettingsSection,
            SubtitlesSettingsSection,
        )

        theme_manager = self.main_app.theme_manager
        self.section_general = GeneralSettingsSection(
            theme_manager, self.main_app.download_manager, parent=self
        )
        self.section_appearance = AppearanceSettingsSection(theme_manager, parent=self)
        self.section_downloads = DownloadsSettingsSection(theme_manager, parent=self)
        self.section_subtitles = SubtitlesSettingsSection(theme_manager, parent=self)
        self.section_output = OutputSettingsSection(theme_manager, parent=self)

        self._scroll_general = make_scroll_section(self.section_general)
        self._scroll_appearance = make_scroll_section(self.section_appearance)
        self._scroll_downloads = make_scroll_section(self.section_downloads)
        self._scroll_subtitles = make_scroll_section(self.section_subtitles)
        self._scroll_output = make_scroll_section(self.section_output)

        # Preserve the public control attributes used by the existing settings logic.
        section_controls = (
            (
                self.section_general,
                (
                    "lang_label",
                    "lang_combo",
                    "noti_cb",
                    "noti_lbl",
                    "show_thumbnails_cb",
                    "show_thumbnails_lbl",
                    "clipboard_monitor_cb",
                    "clipboard_monitor_lbl",
                    "info_lbl",
                    "auto_collect_cb",
                    "auto_collect_lbl",
                    "run_bg_cb",
                    "run_bg_lbl",
                    "engine_tools_widget",
                    "btn_reset_defaults",
                ),
            ),
            (
                self.section_appearance,
                (
                    "theme_label",
                    "theme_combo",
                    "accent_label",
                    "accent_combo",
                    "font_label",
                    "font_combo",
                    "scale_label",
                    "scale_combo",
                    "size_label",
                    "size_slider",
                    "size_val_label",
                ),
            ),
            (
                self.section_downloads,
                (
                    "path_label",
                    "path_combo",
                    "btn_browse_path",
                    "concurrent_label",
                    "concurrent_combo",
                    "concurrent_spin",
                    "speed_label",
                    "speed_combo",
                    "speed_spin",
                    "btn_speed_unit",
                    "quality_fallback_cb",
                    "quality_fallback_lbl",
                    "quality_fallback_info_icon",
                    "mix_label",
                    "mix_combo",
                    "mix_custom_spin",
                    "cookies_src_label",
                    "cookies_src_combo",
                    "cookies_path_layout",
                    "cookies_path_label",
                    "btn_browse_cookies",
                ),
            ),
            (
                self.section_subtitles,
                (
                    "sub_primary_label",
                    "sub_primary_combo",
                    "sub_secondary_label",
                    "sub_secondary_combo",
                    "fallback_cb",
                    "fallback_lbl",
                    "fallback_info_icon",
                ),
            ),
            (
                self.section_output,
                (
                    "video_container_lbl",
                    "video_container_combo",
                    "embed_subtitles_cb",
                    "embed_subtitles_lbl",
                    "embed_subtitles_info_icon",
                    "autoplay_subtitles_cb",
                    "autoplay_subtitles_lbl",
                    "autoplay_info_icon",
                    "external_sub_lbl",
                    "external_sub_combo",
                    "audio_container_lbl",
                    "audio_container_combo",
                    "audio_sub_lbl",
                    "audio_sub_combo",
                ),
            ),
        )
        self.group_box_titles = []
        for section, control_names in section_controls:
            self.group_box_titles.extend(section.group_box_titles)
            for name in control_names:
                setattr(self, name, getattr(section, name))

        self.sections_stack.addWidget(self._scroll_general)
        self.sections_stack.addWidget(self._scroll_appearance)
        self.sections_stack.addWidget(self._scroll_downloads)
        self.sections_stack.addWidget(self._scroll_subtitles)
        self.sections_stack.addWidget(self._scroll_output)

        self.section_general.reset_requested.connect(self.reset_settings_to_defaults)
        self.clipboard_monitor_cb.toggled.connect(self.save_general_settings)
        self.auto_collect_cb.toggled.connect(self.save_general_settings)
        self.section_downloads.settings_changed.connect(self.save_downloads_settings)
        self.section_downloads.browse_path_requested.connect(self.choose_folder_dialog_action)
        self.section_downloads.speed_unit_toggle_requested.connect(self.toggle_speed_unit_action)
        self.section_downloads.browse_cookies_requested.connect(
            self.choose_cookies_file_dialog_action
        )
        self.cookies_src_combo.currentIndexChanged.connect(self.save_downloads_settings)
        self.cookies_src_combo.currentIndexChanged.connect(self.toggle_cookies_widgets_visibility)
        self.path_combo.currentIndexChanged.connect(self.toggle_path_widgets_visibility)
        self.speed_combo.currentIndexChanged.connect(self.toggle_speed_widgets_visibility)
        self.concurrent_combo.currentIndexChanged.connect(self.toggle_concurrent_widgets_visibility)
        self.speed_spin.valueChanged.connect(self.smart_speed_conversion_check)
        self.lang_combo.currentIndexChanged.connect(self.save_general_settings)
        self.noti_cb.toggled.connect(self.save_general_settings)
        self.show_thumbnails_cb.toggled.connect(self.save_general_settings)
        self.run_bg_cb.toggled.connect(self.save_general_settings)
        self.theme_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.accent_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.font_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.scale_combo.currentIndexChanged.connect(self.save_appearance_settings)
        self.size_slider.valueChanged.connect(self.save_appearance_settings)
        self.path_combo.currentIndexChanged.connect(self.save_downloads_settings)
        self.speed_combo.currentIndexChanged.connect(self.save_downloads_settings)
        self.speed_spin.valueChanged.connect(self.save_downloads_settings)
        self.concurrent_combo.currentIndexChanged.connect(self.save_downloads_settings)
        self.concurrent_spin.valueChanged.connect(self.save_downloads_settings)
        self.quality_fallback_cb.toggled.connect(self.save_downloads_settings)
        self.sub_primary_combo.currentIndexChanged.connect(self.save_subtitles_settings)
        self.sub_secondary_combo.currentIndexChanged.connect(self.save_subtitles_settings)
        self.fallback_cb.toggled.connect(self.save_subtitles_settings)
        self.embed_subtitles_cb.toggled.connect(self.toggle_video_sub_widgets)
        self.video_container_combo.currentIndexChanged.connect(self.save_output_settings)
        self.embed_subtitles_cb.toggled.connect(self.save_output_settings)
        self.autoplay_subtitles_cb.toggled.connect(self.save_output_settings)
        self.external_sub_combo.currentIndexChanged.connect(self.save_output_settings)
        self.audio_sub_combo.currentIndexChanged.connect(self.save_output_settings)
        self.audio_container_combo.currentIndexChanged.connect(self.save_output_settings)
        self.load_general_settings()
        self.load_appearance_settings()
        self.load_downloads_settings()
        self.load_subtitles_settings()
        self.load_output_settings()
        main_layout.addWidget(self.settings_splitter, 1)
        self.categories_list.setCurrentRow(0)

    def change_section(self, index):
        """التنقل بين الأقسام الداخلية للإعدادات"""
        self.sections_stack.setCurrentIndex(index)

    def load_general_settings(self):
        """قراءة الإعدادات المحفوظة من الـ JSON وتطبيقها على الواجهة"""
        self.lang_combo.blockSignals(True)
        self.noti_cb.blockSignals(True)
        self.show_thumbnails_cb.blockSignals(True)
        self.run_bg_cb.blockSignals(True)
        self.clipboard_monitor_cb.blockSignals(True)
        if hasattr(self, "auto_collect_cb"):
            self.auto_collect_cb.blockSignals(True)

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
        if hasattr(self, "auto_collect_cb"):
            self.auto_collect_cb.setChecked(mgr.get("auto_collect_links", True))

        self.lang_combo.blockSignals(False)
        self.noti_cb.blockSignals(False)
        self.show_thumbnails_cb.blockSignals(False)
        self.run_bg_cb.blockSignals(False)
        self.clipboard_monitor_cb.blockSignals(False)
        if hasattr(self, "auto_collect_cb"):
            self.auto_collect_cb.blockSignals(False)

    def _on_setting_changed_externally(self, key, value):
        if key == "clipboard_monitor" and hasattr(self, "clipboard_monitor_cb"):
            self.clipboard_monitor_cb.blockSignals(True)
            self.clipboard_monitor_cb.setChecked(bool(value))
            self.clipboard_monitor_cb.blockSignals(False)
        elif key == "auto_collect_links" and hasattr(self, "auto_collect_cb"):
            self.auto_collect_cb.blockSignals(True)
            self.auto_collect_cb.setChecked(bool(value))
            self.auto_collect_cb.blockSignals(False)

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
        if hasattr(self, "auto_collect_cb"):
            updates["auto_collect_links"] = self.auto_collect_cb.isChecked()

        mgr.set_many(updates)
        self.check_restart_required()
        if old_run_bg != run_bg:
            self.main_app.system_controller.update_startup_shortcut(run_bg)

    def choose_font_dialog(self):
        """فتح صندوق اختيار الخطوط الخاص بالويندوز"""
        current_font = self.font()
        ok, font = QFontDialog.getFont(current_font, self, tr("btn_select_font"))
        if ok:
            self.selected_font_family = font.family()
            self.btn_select_font.setText(self.selected_font_family)
            self.save_appearance_settings()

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
        self.check_restart_required()
        self._appearance_debounce.start()

    def _do_save_appearance(self):
        mgr = self.main_app.settings_manager
        self.main_app.apply_appearance(
            mgr.get("theme"), mgr.get("font_family"), mgr.get("font_size")
        )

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

        self.path_combo.blockSignals(False)
        self.speed_combo.blockSignals(False)
        self.speed_spin.blockSignals(False)
        self.concurrent_combo.blockSignals(False)
        self.concurrent_spin.blockSignals(False)
        self.quality_fallback_cb.blockSignals(False)
        self.mix_combo.blockSignals(False)
        self.mix_custom_spin.blockSignals(False)
        self.cookies_src_combo.blockSignals(False)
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

    def check_restart_required(self):
        """مقارنة الإعدادات الحالية بالقيم الابتدائية لتحديد الحاجة لإعادة التشغيل."""
        current_lang = self.lang_combo.currentData()
        current_scale = self.scale_combo.currentData()
        from utils.locales import resolve_lang

        effective_initial = resolve_lang(getattr(self, "initial_lang", "system"))
        effective_current = resolve_lang(current_lang)
        lang_changed = effective_current != effective_initial
        scale_changed = current_scale != getattr(self, "initial_scale", "auto")
        if lang_changed or scale_changed:
            if self.btn_restart.isHidden():
                self.btn_restart.show()
                self.show_toast(tr("toast_restart_required"))
        else:
            self.btn_restart.hide()
            self.toast_label.setText("")

    def show_toast(self, message):
        """عرض إشعار مؤقت يختفي تلقائيًا بعد أربع ثوانٍ."""
        self.toast_label.setText(message)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(
            4000, lambda: self.toast_label.setText("") if not self.btn_restart.isHidden() else None
        )

    def restart_application(self):
        """Delegate to SystemController"""
        self.main_app.system_controller.restart_application()

    def retranslate_ui(self):
        """Dynamically retranslate all labels, buttons, and titles in SettingsPage"""
        if hasattr(self, "title_lbl"):
            self.title_lbl.setText(tr("settings_title"))
        if hasattr(self, "btn_restart"):
            self.btn_restart.setText(tr("btn_restart"))

        if hasattr(self, "item_general"):
            self.item_general.setText(tr("set_general"))
        if hasattr(self, "item_appearance"):
            self.item_appearance.setText(tr("set_appearance"))
        if hasattr(self, "item_downloads"):
            self.item_downloads.setText(tr("set_downloads"))
        if hasattr(self, "item_subtitles"):
            self.item_subtitles.setText(tr("set_subtitles"))
        if hasattr(self, "item_output"):
            self.item_output.setText(tr("set_output_format"))

        if hasattr(self, "lang_label"):
            self.lang_label.setText(tr("lang_label"))
        if hasattr(self, "noti_lbl"):
            self.noti_lbl.setText(tr("enable_notifications"))
        if hasattr(self, "show_thumbnails_lbl"):
            self.show_thumbnails_lbl.setText(tr("show_thumbnails_inspect"))
        if hasattr(self, "clipboard_monitor_lbl"):
            self.clipboard_monitor_lbl.setText(tr("clipboard_monitor_label"))
        if hasattr(self, "run_bg_lbl"):
            self.run_bg_lbl.setText(tr("run_in_background_label"))
        if hasattr(self, "auto_collect_lbl"):
            self.auto_collect_lbl.setText(tr("auto_collect_links_label"))

        if hasattr(self, "theme_label"):
            self.theme_label.setText(tr("theme_label"))
        if hasattr(self, "accent_label"):
            self.accent_label.setText(tr("accent_label"))
        if hasattr(self, "font_label"):
            self.font_label.setText(tr("font_label"))
        if hasattr(self, "size_label"):
            self.size_label.setText(tr("size_label"))
        if hasattr(self, "scale_label"):
            self.scale_label.setText(tr("scale_label"))

        if hasattr(self, "path_label"):
            self.path_label.setText(tr("path_label"))
        if hasattr(self, "btn_browse_path"):
            self._update_browse_button_labels()
        if hasattr(self, "speed_label"):
            self.speed_label.setText(tr("speed_label"))
        if hasattr(self, "concurrent_label"):
            self.concurrent_label.setText(tr("concurrent_label"))
        if hasattr(self, "quality_fallback_lbl"):
            self.quality_fallback_lbl.setText(tr("quality_fallback_label"))

        if hasattr(self, "sub_primary_label"):
            self.sub_primary_label.setText(tr("sub_primary_label"))
        if hasattr(self, "sub_secondary_label"):
            self.sub_secondary_label.setText(tr("sub_secondary_label"))
        if hasattr(self, "external_sub_lbl"):
            self.external_sub_lbl.setText(tr("external_sub_format_label"))

        if hasattr(self, "video_container_lbl"):
            self.video_container_lbl.setText(tr("video_container_label"))
        if hasattr(self, "audio_container_lbl"):
            self.audio_container_lbl.setText(tr("audio_container_label"))

        if hasattr(self, "lang_combo"):
            for index, (_, translation_key) in enumerate(UI_LANGUAGE_OPTIONS):
                self.lang_combo.setItemText(index, tr(translation_key))

        if hasattr(self, "font_combo"):
            self.font_combo.setItemText(0, tr("font_system_default"))
        if hasattr(self, "audio_sub_combo"):
            self.audio_sub_combo.setItemText(0, tr("lrc_format_label"))

        if hasattr(self, "theme_combo"):
            self.theme_combo.setItemText(0, tr("theme_system"))
            self.theme_combo.setItemText(1, tr("theme_light"))
            self.theme_combo.setItemText(2, tr("theme_dark"))

        if hasattr(self, "accent_combo"):
            self.accent_combo.setItemText(0, tr("accent_orange"))
            self.accent_combo.setItemText(1, tr("accent_blue"))
            self.accent_combo.setItemText(2, tr("accent_purple"))
            self.accent_combo.setItemText(3, tr("accent_green"))

        if hasattr(self, "scale_combo"):
            self.scale_combo.setItemText(0, tr("scale_auto"))

        if hasattr(self, "path_combo"):
            self.path_combo.setItemText(0, tr("path_downloads"))
            self.path_combo.setItemText(1, tr("path_always_ask"))
            self.path_combo.setItemText(2, tr("path_custom"))

        if hasattr(self, "speed_combo"):
            self.speed_combo.setItemText(0, tr("speed_unlimited"))
            self.speed_combo.setItemText(4, tr("speed_custom"))

        if hasattr(self, "mix_combo"):
            self.mix_combo.setItemText(5, tr("mix_custom"))

        if hasattr(self, "cookies_src_combo"):
            self.cookies_src_combo.setItemText(0, tr("cookies_none"))
            self.cookies_src_combo.setItemText(8, tr("cookies_custom"))
        if hasattr(self, "engine_tools_widget"):
            self.engine_tools_widget.retranslate_ui()

    def update_icon_colors(self, icon_color):
        self.btn_back.setIcon(get_colored_icon("assets/icons/arrow-left.svg", icon_color))
        self.btn_restart.setIcon(get_colored_icon("assets/icons/restart.svg", icon_color))
        self.item_general.setIcon(get_colored_icon("assets/icons/settings.svg", icon_color))
        self.info_lbl.setPixmap(
            get_colored_icon("assets/icons/info.svg", icon_color).pixmap(14, 14)
        )
        self.item_appearance.setIcon(get_colored_icon("assets/icons/palette.svg", icon_color))
        self.item_downloads.setIcon(get_colored_icon("assets/icons/download.svg", icon_color))
        self.btn_browse_path.setIcon(get_colored_icon("assets/icons/folder-open.svg", icon_color))
        self.btn_browse_cookies.setIcon(get_colored_icon("assets/icons/file-text.svg", icon_color))
        self.item_subtitles.setIcon(get_colored_icon("assets/icons/globe.svg", icon_color))
        self.item_output.setIcon(get_colored_icon("assets/icons/package.svg", icon_color))
        self.fallback_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
        )
        if hasattr(self, "quality_fallback_info_icon") and self.quality_fallback_info_icon:
            self.quality_fallback_info_icon.setPixmap(
                get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
            )
        if hasattr(self, "embed_subtitles_info_icon") and self.embed_subtitles_info_icon:
            self.embed_subtitles_info_icon.setPixmap(
                get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
            )

    def update_accent_colors(self):
        acc = self.main_app.theme_manager.get_accent_hex()

        # تحديث زر إعادة التشغيل والإشعار
        if hasattr(self, "toast_label"):
            self.toast_label.setStyleSheet(f"color: {acc}; font-weight: bold; margin-left: 15px;")
        if hasattr(self, "btn_restart"):
            self.btn_restart.setStyleSheet(
                f"background-color: {acc}; color: #ffffff; font-weight: bold; padding: 6px 15px; border-radius: 4px;"
            )

        # الكود القديم بتاع عناوين المجموعات
        if hasattr(self, "group_box_titles"):
            for title in self.group_box_titles:
                title.setStyleSheet(
                    f"font-size: 13px; font-weight: bold; color: {acc}; margin-bottom: 5px; background: transparent; border: none;"
                )
        if hasattr(self, "engine_tools_widget"):
            self.engine_tools_widget.update_accent_colors()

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
        languages = [
            (tr("lang_ar_name"), "ar"),
            (tr("lang_en_name"), "en"),
            (tr("lang_fr_name"), "fr"),
            (tr("lang_es_name"), "es"),
            (tr("lang_de_name"), "de"),
            (tr("lang_ru_name"), "ru"),
            (tr("lang_zh_name"), "zh"),
        ]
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

    def toggle_video_sub_widgets(self):
        """👁️ Hide/show external format widgets and enable/disable autoplay"""
        is_embedded = self.embed_subtitles_cb.isChecked()
        self.autoplay_subtitles_cb.setEnabled(is_embedded)
        self.autoplay_info_icon.setEnabled(is_embedded)
        self.external_sub_lbl.setVisible(not is_embedded)
        self.external_sub_combo.setVisible(not is_embedded)

    def load_output_settings(self):
        """قراءة تفضيلات صيغة الملف الخارج والترجمات المتقدمة"""
        mgr = self.main_app.settings_manager
        video_container = mgr.get("video_container", "mp4")
        embed_subtitles = mgr.get("embed_subtitles", False)
        autoplay_subtitles = mgr.get("autoplay_subtitles", False)
        external_sub_format = mgr.get("external_sub_format", "srt")
        audio_sub_format = mgr.get("audio_sub_format", "lrc")
        audio_container = mgr.get("audio_container", "mp3")

        self.video_container_combo.blockSignals(True)
        self.embed_subtitles_cb.blockSignals(True)
        self.autoplay_subtitles_cb.blockSignals(True)
        self.external_sub_combo.blockSignals(True)
        self.audio_sub_combo.blockSignals(True)
        self.audio_container_combo.blockSignals(True)
        idx = self.video_container_combo.findData(video_container)
        if idx != -1:
            self.video_container_combo.setCurrentIndex(idx)
        self.embed_subtitles_cb.setChecked(embed_subtitles)
        self.autoplay_subtitles_cb.setChecked(autoplay_subtitles)
        idx = self.external_sub_combo.findData(external_sub_format)
        if idx != -1:
            self.external_sub_combo.setCurrentIndex(idx)
        idx = self.audio_sub_combo.findData(audio_sub_format)
        if idx != -1:
            self.audio_sub_combo.setCurrentIndex(idx)
        idx = self.audio_container_combo.findData(audio_container)
        if idx != -1:
            self.audio_container_combo.setCurrentIndex(idx)
        self.video_container_combo.blockSignals(False)
        self.embed_subtitles_cb.blockSignals(False)
        self.autoplay_subtitles_cb.blockSignals(False)
        self.external_sub_combo.blockSignals(False)
        self.audio_sub_combo.blockSignals(False)
        self.audio_container_combo.blockSignals(False)
        self.toggle_video_sub_widgets()

    def save_output_settings(self):
        """حفظ تفضيلات صيغة الملف الخارج والترجمات المتقدمة دفعة واحدة"""
        mgr = self.main_app.settings_manager
        mgr.set_many(
            {
                "video_container": self.video_container_combo.currentData(),
                "embed_subtitles": self.embed_subtitles_cb.isChecked(),
                "autoplay_subtitles": self.autoplay_subtitles_cb.isChecked(),
                "external_sub_format": self.external_sub_combo.currentData(),
                "audio_sub_format": self.audio_sub_combo.currentData(),
                "audio_container": self.audio_container_combo.currentData(),
            }
        )

    def reset_settings_to_defaults(self):
        confirm = QMessageBox.question(
            self,
            tr("confirm_reset_defaults_title"),
            tr("confirm_reset_defaults_msg"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.main_app.settings_manager.reset_to_defaults()
            default_data = self.main_app.settings_manager.get_all()

            self.load_general_settings()
            self.load_appearance_settings()
            self.load_downloads_settings()
            self.load_subtitles_settings()
            self.load_output_settings()

            self.main_app.apply_appearance(
                default_data["theme"], default_data["font_family"], default_data["font_size"]
            )
            self.main_app.update_app_download_rules(default_data)
            QMessageBox.information(self, tr("settings_title"), tr("toast_restart_required"))
            self.check_restart_required()
