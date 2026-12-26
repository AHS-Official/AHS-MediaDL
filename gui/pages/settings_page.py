from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QFontDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.icons import get_colored_icon
from utils.locales import UI_LANGUAGE_OPTIONS, tr
from utils.theme import hex_to_rgb


class SettingsPage(QWidget):
    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self.initUI()

    def initUI(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(15)
        top_bar = QHBoxLayout()
        self.btn_back = QPushButton()
        self.btn_back.setObjectName("SettingsBackButton")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_back_button_icon()
        self.btn_back.setIconSize(QSize(20, 20))
        self.btn_back.setFixedSize(35, 35)
        self.btn_back.setToolTip(tr("btn_back"))
        self.btn_back.hide()
        self.btn_back.clicked.connect(self.handle_back_navigation)
        top_bar.addWidget(self.btn_back)
        self.title_lbl = QLabel(tr("settings_title"))
        self.title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; background: transparent; border: none;")
        self.title_lbl.hide()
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
        # Settings overview and section details share one embedded stack.
        self.settings_content_stack = QStackedWidget(self)
        self.overview_scroll = QScrollArea(self)
        self.overview_scroll.setWidgetResizable(True)
        self.overview_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.overview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sections_stack = QStackedWidget(self)
        self.current_section_index = None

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
            theme_manager,
            self.main_app.download_manager,
            parent=self,
            settings_manager=self.main_app.settings_manager,
            main_app=self.main_app,
        )
        self.section_appearance = AppearanceSettingsSection(
            theme_manager,
            parent=self,
            settings_manager=self.main_app.settings_manager,
            main_app=self.main_app,
        )
        self.section_general.restart_check_requested.connect(self.check_restart_required)
        self.section_appearance.restart_check_requested.connect(self.check_restart_required)
        self.section_downloads = DownloadsSettingsSection(
            theme_manager,
            parent=self,
            settings_manager=self.main_app.settings_manager,
            main_app=self.main_app,
        )
        self.section_subtitles = SubtitlesSettingsSection(
            theme_manager,
            parent=self,
            settings_manager=self.main_app.settings_manager,
            main_app=self.main_app,
        )
        self.section_output = OutputSettingsSection(
            theme_manager,
            parent=self,
            settings_manager=self.main_app.settings_manager,
            main_app=self.main_app,
        )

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
                    "separate_audio_dir_cb",
                    "audio_output_dir_label",
                    "audio_output_dir_input",
                    "btn_browse_audio_dir",
                    "filename_template_label",
                    "filename_template_input",
                    "create_playlist_folder_cb",
                    "number_playlist_items_cb",
                    "default_preset_label",
                    "default_preset_combo",
                    "concurrent_fragments_label",
                    "concurrent_fragments_spin",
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
                    "proxy_label",
                    "proxy_input",
                    "custom_ytdlp_args_label",
                    "custom_ytdlp_args_input",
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
                    "embed_audio_lyrics_cb",
                    "embed_audio_lyrics_lbl",
                    "embed_audio_lyrics_info_icon",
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

        self.settings_content_stack.addWidget(self.overview_scroll)
        self.settings_content_stack.addWidget(self.sections_stack)
        self._build_settings_overview()

        self.section_general.reset_requested.connect(self.reset_settings_to_defaults)
        self.section_downloads.browse_path_requested.connect(self.choose_folder_dialog_action)
        self.section_downloads.browse_audio_path_requested.connect(self.choose_audio_folder_dialog_action)
        self.section_downloads.browse_cookies_requested.connect(
            self.choose_cookies_file_dialog_action
        )
        self.load_general_settings()
        self.load_appearance_settings()
        self.load_downloads_settings()
        self.load_subtitles_settings()
        self.load_output_settings()
        main_layout.addWidget(self.settings_content_stack, 1)
        self.settings_content_stack.setCurrentWidget(self.overview_scroll)
        self._update_settings_cards_style()

    def _build_settings_overview(self):
        """Build the compact two-column settings category overview."""
        self._settings_card_definitions = (
            ("general", "set_general", "settings_general_description", "assets/icons/settings.svg"),
            ("appearance", "set_appearance", "settings_appearance_description", "assets/icons/palette.svg"),
            ("downloads", "set_downloads", "settings_downloads_description", "assets/icons/download.svg"),
            ("subtitles", "set_subtitles", "settings_subtitles_description", "assets/icons/globe.svg"),
            ("output", "set_output_format", "settings_output_description", "assets/icons/package.svg"),
        )
        self.settings_cards = {}
        self.settings_card_icons = {}
        self.settings_card_titles = {}
        self.settings_card_descriptions = {}
        self.settings_card_arrows = {}

        overview = QWidget(self.overview_scroll)
        overview_layout = QVBoxLayout(overview)
        overview_layout.setContentsMargins(16, 18, 16, 18)
        overview_layout.setSpacing(16)

        self.settings_cards_grid = QGridLayout()
        self.settings_cards_grid.setContentsMargins(0, 0, 0, 0)
        self.settings_cards_grid.setHorizontalSpacing(14)
        self.settings_cards_grid.setVerticalSpacing(14)
        self.settings_cards_grid.setColumnStretch(0, 1)
        self.settings_cards_grid.setColumnStretch(1, 1)

        for index, (key, title_key, description_key, icon_path) in enumerate(
            self._settings_card_definitions
        ):
            card = QPushButton(overview)
            card.setObjectName("SettingsCategoryCard")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setMinimumHeight(104)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            card.setToolTip(tr(title_key))

            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(14, 12, 14, 12)
            card_layout.setSpacing(12)

            icon_well = QFrame(card)
            icon_well.setObjectName("SettingsCardIconWell")
            icon_well.setFixedSize(48, 48)
            icon_layout = QVBoxLayout(icon_well)
            icon_layout.setContentsMargins(0, 0, 0, 0)
            icon_label = QLabel(icon_well)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_label.setPixmap(
                get_colored_icon(
                    icon_path, self.main_app.theme_manager.get_accent_hex()
                ).pixmap(QSize(22, 22))
            )
            icon_layout.addWidget(icon_label)
            card_layout.addWidget(icon_well)

            text_container = QWidget(card)
            text_container.setObjectName("SettingsCardText")
            text_layout = QVBoxLayout(text_container)
            text_layout.setContentsMargins(0, 0, 0, 0)
            text_layout.setSpacing(4)

            title_label = QLabel(tr(title_key), text_container)
            title_label.setObjectName("SettingsCardTitle")
            title_label.setAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter)
            title_font = title_label.font()
            title_font.setBold(True)
            title_font.setPointSize(max(11, title_font.pointSize()))
            title_label.setFont(title_font)
            text_layout.addWidget(title_label)

            description_label = QLabel(tr(description_key), text_container)
            description_label.setObjectName("SettingsCardDescription")
            description_label.setWordWrap(True)
            description_label.setAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignTop)
            text_layout.addWidget(description_label)

            card_layout.addWidget(text_container, 1)

            arrow_label = QLabel(
                "›" if self.layoutDirection() == Qt.LayoutDirection.RightToLeft else "‹",
                card,
            )
            arrow_label.setObjectName("SettingsCardArrow")
            arrow_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            arrow_label.setFixedWidth(18)
            card_layout.addWidget(arrow_label)

            card.clicked.connect(
                lambda checked=False, section_index=index: self.change_section(section_index)
            )
            self.settings_cards[key] = card
            self.settings_card_icons[key] = (icon_label, icon_path)
            self.settings_card_titles[key] = title_label
            self.settings_card_descriptions[key] = description_label
            self.settings_card_arrows[key] = arrow_label
            self.settings_cards_grid.addWidget(card, index // 2, index % 2)

        overview_layout.addLayout(self.settings_cards_grid)

        self.settings_reset_panel = QFrame(overview)
        self.settings_reset_panel.setObjectName("SettingsResetPanel")
        reset_layout = QHBoxLayout(self.settings_reset_panel)
        reset_layout.setContentsMargins(16, 12, 16, 12)
        reset_layout.setSpacing(14)

        reset_text = QWidget(self.settings_reset_panel)
        reset_text.setObjectName("SettingsResetText")
        reset_text_layout = QVBoxLayout(reset_text)
        reset_text_layout.setContentsMargins(0, 0, 0, 0)
        reset_text_layout.setSpacing(4)

        self.settings_reset_title = QLabel(tr("btn_reset_defaults"), reset_text)
        self.settings_reset_title.setObjectName("SettingsResetTitle")
        reset_title_font = self.settings_reset_title.font()
        reset_title_font.setBold(True)
        self.settings_reset_title.setFont(reset_title_font)
        reset_text_layout.addWidget(self.settings_reset_title)

        self.settings_reset_description = QLabel(
            tr("settings_reset_description"), reset_text
        )
        self.settings_reset_description.setObjectName("SettingsResetDescription")
        self.settings_reset_description.setWordWrap(True)
        reset_text_layout.addWidget(self.settings_reset_description)

        reset_layout.addWidget(reset_text, 1)
        self.btn_reset_overview = QPushButton(tr("btn_reset_defaults"), self.settings_reset_panel)
        self.btn_reset_overview.setObjectName("SettingsResetButton")
        self.btn_reset_overview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_overview.setMinimumWidth(108)
        self.btn_reset_overview.setMinimumHeight(36)
        self.btn_reset_overview.clicked.connect(self.reset_settings_to_defaults)
        reset_layout.addWidget(self.btn_reset_overview)

        overview_layout.addWidget(self.settings_reset_panel)
        overview_layout.addStretch(1)
        self.overview_scroll.setWidget(overview)

    def _update_settings_cards_style(self):
        """Apply current theme and accent colors to the settings overview cards."""
        if not hasattr(self, "settings_cards"):
            return

        is_dark = self.main_app.theme_manager.is_dark()
        accent = self.main_app.theme_manager.get_accent_hex()
        rgb = hex_to_rgb(accent)
        card_bg = "#2f2f32" if is_dark else "#ffffff"
        card_hover = "#38383c" if is_dark else "#f8fafc"
        card_pressed = "#27272a" if is_dark else "#f1f5f9"
        border = "#3b3b40" if is_dark else "#e2e8f0"
        text_color = "#f8fafc" if is_dark else "#0f172a"
        muted_color = "#a1a1aa" if is_dark else "#64748b"
        icon_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.14)"
        reset_bg = "#262629" if is_dark else "#ffffff"

        self.btn_back.setStyleSheet(f"""
            QPushButton#SettingsBackButton {{
                background: transparent;
                border: 1px solid transparent;
                border-radius: 9px;
                padding: 0;
            }}
            QPushButton#SettingsBackButton:hover {{
                background-color: {icon_bg};
                border-color: {accent};
            }}
            QPushButton#SettingsBackButton:pressed {{
                background-color: {card_pressed};
                border-color: {accent};
            }}
        """)

        for key, card in self.settings_cards.items():
            card.setStyleSheet(f"""
                QPushButton#SettingsCategoryCard {{
                    background-color: {card_bg};
                    color: {text_color};
                    border: 1px solid {border};
                    border-radius: 12px;
                    text-align: left;
                    padding: 0;
                }}
                QPushButton#SettingsCategoryCard:hover {{
                    background-color: {card_hover};
                    border-color: {accent};
                }}
                QPushButton#SettingsCategoryCard:pressed {{
                    background-color: {card_pressed};
                    border-color: {accent};
                }}
                QPushButton#SettingsCategoryCard:focus {{
                    border-color: {accent};
                    outline: none;
                }}
                QWidget#SettingsCardText {{
                    background: transparent;
                    border: none;
                }}
                QPushButton#SettingsCategoryCard QLabel {{
                    background: transparent;
                    border: none;
                }}
            """)
            icon_label, _icon_path = self.settings_card_icons[key]
            icon_label.parentWidget().setStyleSheet(
                f"QFrame#SettingsCardIconWell {{ background-color: {icon_bg}; border: none; border-radius: 9px; }}"
            )
            self.settings_card_titles[key].setStyleSheet(
                f"color: {text_color}; background: transparent; font-size: 14px; font-weight: 700;"
            )
            self.settings_card_descriptions[key].setStyleSheet(
                f"color: {muted_color}; background: transparent; font-size: 11px;"
            )
            self.settings_card_arrows[key].setStyleSheet(
                f"color: {muted_color}; background: transparent; font-size: 20px; font-weight: 400;"
            )

        self.settings_reset_panel.setStyleSheet(f"""
            QFrame#SettingsResetPanel {{
                background-color: {reset_bg};
                border: 1px solid {border};
                border-radius: 11px;
            }}
            QWidget#SettingsResetText {{
                background: transparent;
                border: none;
            }}
            QFrame#SettingsResetPanel QLabel {{
                background: transparent;
                border: none;
            }}
            QLabel#SettingsResetTitle {{
                color: {text_color};
                background: transparent;
                font-weight: 700;
                font-size: 13px;
            }}
            QLabel#SettingsResetDescription {{
                color: {muted_color};
                background: transparent;
                font-size: 11px;
            }}
        """)
        self.btn_reset_overview.setStyleSheet(f"""
            QPushButton#SettingsResetButton {{
                background-color: {"#512b2d" if is_dark else "#fee2e2"};
                color: {"#fca5a5" if is_dark else "#b91c1c"};
                border: none;
                border-radius: 8px;
                padding: 6px 14px;
                font-weight: 700;
            }}
            QPushButton#SettingsResetButton:hover {{
                background-color: {"#653437" if is_dark else "#fecaca"};
            }}
            QPushButton#SettingsResetButton:pressed {{
                background-color: {"#3f2123" if is_dark else "#fca5a5"};
            }}
            QPushButton#SettingsResetButton:focus {{
                border: 1px solid {"#fca5a5" if is_dark else "#dc2626"};
                outline: none;
            }}
        """)

    def _update_back_button_icon(self):
        """Use a theme-aware back arrow icon visible in both light and dark modes."""
        from PySide6.QtGui import QIcon, QTransform

        icon_color = self.main_app.theme_manager.get_theme_color()
        pixmap = get_colored_icon("assets/icons/arrow-left.svg", icon_color).pixmap(QSize(20, 20))
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            pixmap = pixmap.transformed(QTransform().scale(-1, 1))
        self.btn_back.setIcon(QIcon(pixmap))

    def handle_back_navigation(self):
        """Return from a settings section to the overview, or leave settings."""
        if self.settings_content_stack.currentWidget() is self.sections_stack:
            self.settings_content_stack.setCurrentWidget(self.overview_scroll)
            self.current_section_index = None
            self.title_lbl.setText(tr("settings_title"))
            self.btn_back.hide()
            self.title_lbl.hide()
            self._update_back_button_icon()
            return
        self.main_app.navigation_controller.change_page(1)

    def change_section(self, index):
        """Open one settings section while preserving the existing section widgets."""
        if index < 0 or index >= len(self._settings_card_definitions):
            return
        self.current_section_index = index
        self.sections_stack.setCurrentIndex(index)
        self.settings_content_stack.setCurrentWidget(self.sections_stack)
        _key, title_key, _description_key, _icon_path = self._settings_card_definitions[index]
        self.title_lbl.setText(tr(title_key))
        self.btn_back.show()
        self.title_lbl.show()
        self._update_back_button_icon()

    def load_general_settings(self):
        return self.section_general.load_general_settings()

    def _on_setting_changed_externally(self, key, value):
        return self.section_general._on_setting_changed_externally(key, value)

    def save_general_settings(self):
        return self.section_general.save_general_settings()

    def choose_font_dialog(self):
        """فتح صندوق اختيار الخطوط الخاص بالويندوز"""
        current_font = self.font()
        ok, font = QFontDialog.getFont(current_font, self, tr("btn_select_font"))
        if ok:
            self.selected_font_family = font.family()
            self.btn_select_font.setText(self.selected_font_family)
            self.save_appearance_settings()

    def load_appearance_settings(self):
        return self.section_appearance.load_appearance_settings()

    def save_appearance_settings(self):
        return self.section_appearance.save_appearance_settings()

    def _do_save_appearance(self):
        return self.section_appearance._do_save_appearance()

    def toggle_path_widgets_visibility(self):
        return self.section_downloads.toggle_path_widgets_visibility()

    def toggle_speed_widgets_visibility(self):
        return self.section_downloads.toggle_speed_widgets_visibility()

    def toggle_concurrent_widgets_visibility(self):
        return self.section_downloads.toggle_concurrent_widgets_visibility()

    def choose_folder_dialog_action(self):
        return self.section_downloads.choose_folder_dialog_action()

    def choose_audio_folder_dialog_action(self):
        return self.section_downloads.choose_audio_folder_dialog_action()

    def toggle_audio_path_widgets_visibility(self):
        return self.section_downloads.toggle_audio_path_widgets_visibility()

    def toggle_speed_unit_action(self):
        return self.section_downloads.toggle_speed_unit_action()

    def smart_speed_conversion_check(self, value):
        return self.section_downloads.smart_speed_conversion_check(value)

    def load_downloads_settings(self):
        return self.section_downloads.load_downloads_settings()

    def _update_browse_button_labels(self):
        return self.section_downloads._update_browse_button_labels()

    def _do_save_downloads(self):
        return self.section_downloads._do_save_downloads()

    def save_downloads_settings(self):
        return self.section_downloads.save_downloads_settings()

    def toggle_cookies_widgets_visibility(self):
        return self.section_downloads.toggle_cookies_widgets_visibility()

    def choose_cookies_file_dialog_action(self):
        return self.section_downloads.choose_cookies_file_dialog_action()

    def check_restart_required(self):
        """مقارنة الإعدادات الحالية بالقيم الابتدائية لتحديد الحاجة لإعادة التشغيل."""
        current_lang = self.lang_combo.currentData()
        current_scale = self.scale_combo.currentData()
        from utils.locales import resolve_lang

        effective_initial = resolve_lang(
            getattr(self.section_general, "initial_lang", "system")
        )
        effective_current = resolve_lang(current_lang)
        lang_changed = effective_current != effective_initial
        scale_changed = current_scale != getattr(self.section_appearance, "initial_scale", "auto")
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
            if self.current_section_index is None:
                self.title_lbl.setText(tr("settings_title"))
            else:
                _key, title_key, _description_key, _icon_path = self._settings_card_definitions[
                    self.current_section_index
                ]
                self.title_lbl.setText(tr(title_key))
        if hasattr(self, "btn_restart"):
            self.btn_restart.setText(tr("btn_restart"))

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
        if hasattr(self, "separate_audio_dir_cb"):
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
        if hasattr(self, "proxy_label"):
            self.proxy_label.setText(tr("proxy_label"))
            self.proxy_input.setPlaceholderText(tr("proxy_placeholder"))
        if hasattr(self, "custom_ytdlp_args_label"):
            self.custom_ytdlp_args_label.setText(tr("custom_ytdlp_args_label"))
            self.custom_ytdlp_args_input.setPlaceholderText(tr("custom_ytdlp_args_placeholder"))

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
        if hasattr(self, "embed_audio_lyrics_lbl"):
            self.embed_audio_lyrics_lbl.setText(tr("embed_audio_lyrics_label"))
            self.embed_audio_lyrics_info_icon.setToolTip(tr("embed_audio_lyrics_tooltip"))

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

        for key, title_key, description_key, _icon_path in self._settings_card_definitions:
            self.settings_card_titles[key].setText(tr(title_key))
            self.settings_card_descriptions[key].setText(tr(description_key))
            self.settings_cards[key].setToolTip(tr(title_key))
            self.settings_card_arrows[key].setText(
                "›" if self.layoutDirection() == Qt.LayoutDirection.RightToLeft else "‹"
            )
        self.settings_reset_title.setText(tr("btn_reset_defaults"))
        self.settings_reset_description.setText(tr("settings_reset_description"))
        self.btn_reset_overview.setText(tr("btn_reset_defaults"))
        self._update_back_button_icon()

    def update_icon_colors(self, icon_color):
        self._update_back_button_icon()
        self.btn_restart.setIcon(get_colored_icon("assets/icons/restart.svg", icon_color))
        for _key, (icon_label, icon_path) in self.settings_card_icons.items():
            icon_label.setPixmap(
                get_colored_icon(
                    icon_path, self.main_app.theme_manager.get_accent_hex()
                ).pixmap(QSize(22, 22))
            )
        self.info_lbl.setPixmap(
            get_colored_icon("assets/icons/info.svg", icon_color).pixmap(14, 14)
        )
        self.btn_browse_path.setIcon(get_colored_icon("assets/icons/folder-open.svg", icon_color))
        self.btn_browse_cookies.setIcon(get_colored_icon("assets/icons/file-text.svg", icon_color))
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
        if hasattr(self, "embed_audio_lyrics_info_icon") and self.embed_audio_lyrics_info_icon:
            self.embed_audio_lyrics_info_icon.setPixmap(
                get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
            )

    def update_accent_colors(self):
        acc = self.main_app.theme_manager.get_accent_hex()
        self._update_settings_cards_style()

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
        return self.section_subtitles.load_subtitles_settings()

    def save_subtitles_settings(self):
        return self.section_subtitles.save_subtitles_settings()

    def adjust_subtitle_combos(self):
        return self.section_subtitles.adjust_subtitle_combos()

    def toggle_video_sub_widgets(self):
        return self.section_output.toggle_video_sub_widgets()

    def load_output_settings(self):
        return self.section_output.load_output_settings()

    def save_output_settings(self):
        return self.section_output.save_output_settings()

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
