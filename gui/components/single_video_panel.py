"""Single-video preview panel and download options."""

import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QCheckBox, QFrame,
    QPushButton, QLineEdit, QFileDialog, QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize, pyqtSignal
from PyQt6.QtGui import QPixmap, QFont

from gui.components.common import ResponsiveImage, get_relative_time, format_views
from gui.components.format_preferences import FormatPreferencesMixin
from gui.components.quality_tiles import QualityGridWidget
from gui.icons import get_colored_icon
from utils.formatting import clean_and_shorten_title
from utils.subtitles import get_full_language_name
from utils.locales import tr


class SingleVideoPanel(QWidget, FormatPreferencesMixin):
    """
    البطاقة الشاملة العصرية لمعاينة الفيديو الواحد وخيارات التنزيل (Modern Video Hero Card).
    تجمع تفاصيل الفيديو، أزرار التبديل بين الفيديو والموسيقى، شبكة كروت الجودات،
    خيارات الترجمة، مسار الحفظ، وأزرار الإجراءات في إطار أنيق وموحد.
    """
    download_requested = pyqtSignal()
    cancel_requested = pyqtSignal()

    def __init__(self, main_app, parent=None, is_dialog=False):
        super().__init__(parent)
        self.main_app = main_app
        self.is_dialog = is_dialog
        self.thumbnail_url = None
        self.clean_title = "video"
        self._format_list = []
        self._current_selected_format = None
        self._initUI()
        self._load_remember_state()

    def _initUI(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ── The Unified Hero Card Frame ───────────────────────────────────────
        self.hero_card = QFrame(self)
        self.hero_card.setObjectName("MediaHeroCard")
        self.hero_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.info_card = self.hero_card  # For backward-compatibility
        self.settings_card = self.hero_card  # For backward-compatibility
        card_layout = QVBoxLayout(self.hero_card)
        card_layout.setContentsMargins(22, 16, 22, 16)
        card_layout.setSpacing(12)

        # ── 1. Top Header: Thumbnail (Left) + Video Information (Right) ───────
        header_widget = QWidget(self.hero_card)
        header_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(16)

        # Thumbnail with duration overlay on the LEFT (200x112, 16:9 ratio)
        self.thumb_label = ResponsiveImage(min_height=112, theme_manager=self.main_app.theme_manager)
        self.thumb_label.setFixedSize(200, 112)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(self.thumb_label, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        # Video info on the RIGHT
        info_side_layout = QVBoxLayout()
        info_side_layout.setContentsMargins(0, 0, 0, 0)
        info_side_layout.setSpacing(4)

        # Title: standard QLabel with wordWrap + Rename button
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)

        self.title_label = QLabel('', self.hero_card)
        self.title_label.setWordWrap(True)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignTop)
        title_font = QFont()
        title_font.setPointSize(11)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setMaximumHeight(44)
        title_row.addWidget(self.title_label, stretch=1)

        self.btn_rename = QPushButton(self.hero_card)
        self.btn_rename.setObjectName("btn_rename_title")
        self.btn_rename.setFixedSize(28, 28)
        self.btn_rename.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rename.setToolTip(tr("rename_btn_tooltip"))
        self.btn_rename.setIcon(get_colored_icon("assets/icons/edit.svg", self.main_app.theme_manager.get_theme_color()))
        self.btn_rename.setIconSize(QSize(15, 15))
        self.btn_rename.clicked.connect(self._on_rename_clicked)
        title_row.addWidget(self.btn_rename, alignment=Qt.AlignmentFlag.AlignTop)

        info_side_layout.addLayout(title_row)

        # Meta row: Uploader, views, upload date
        self.meta_row = QHBoxLayout()
        self.meta_row.setContentsMargins(0, 0, 0, 0)
        self.meta_row.setSpacing(6)

        meta_font = QFont()
        meta_font.setPointSize(9)

        self.channel_icon_lbl = QLabel(self.hero_card)
        self.channel_icon_lbl.setFixedSize(14, 14)
        self.channel_label = QLabel('', self.hero_card)
        self.channel_label.setFont(meta_font)
        self.meta_row.addWidget(self.channel_icon_lbl)
        self.meta_row.addWidget(self.channel_label)

        self.views_sep_lbl = QLabel('•', self.hero_card)
        self.views_sep_lbl.setFont(meta_font)
        self.views_icon_lbl = QLabel(self.hero_card)
        self.views_icon_lbl.setFixedSize(14, 14)
        self.views_label = QLabel('', self.hero_card)
        self.views_label.setFont(meta_font)
        self.meta_row.addWidget(self.views_sep_lbl)
        self.meta_row.addWidget(self.views_icon_lbl)
        self.meta_row.addWidget(self.views_label)

        self.date_sep_lbl = QLabel('•', self.hero_card)
        self.date_sep_lbl.setFont(meta_font)
        self.date_icon_lbl = QLabel(self.hero_card)
        self.date_icon_lbl.setFixedSize(14, 14)
        self.date_label = QLabel('', self.hero_card)
        self.date_label.setFont(meta_font)
        self.meta_row.addWidget(self.date_sep_lbl)
        self.meta_row.addWidget(self.date_icon_lbl)
        self.meta_row.addWidget(self.date_label)

        # Dummy hidden label for backwards compatibility
        self.meta_label = QLabel('', self.hero_card)
        self.meta_label.hide()

        self.meta_row.addStretch()
        info_side_layout.addLayout(self.meta_row)
        info_side_layout.addStretch()

        # Selected Quality Summary Badge (Compact pill shape)
        self.badge_frame = QFrame(self.hero_card)
        self.badge_frame.setObjectName("QualitySummaryBadge")
        self.badge_frame.setFixedHeight(28)
        badge_layout = QHBoxLayout(self.badge_frame)
        badge_layout.setContentsMargins(10, 0, 12, 0)
        badge_layout.setSpacing(6)

        self.badge_icon_lbl = QLabel(self.badge_frame)
        self.badge_icon_lbl.setFixedSize(14, 14)
        badge_layout.addWidget(self.badge_icon_lbl)

        self.quality_badge_lbl = QLabel(self.badge_frame)
        self.quality_badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_font = QFont()
        badge_font.setPointSize(9)
        badge_font.setBold(True)
        self.quality_badge_lbl.setFont(badge_font)
        badge_layout.addWidget(self.quality_badge_lbl)

        badge_hlayout = QHBoxLayout()
        badge_hlayout.setContentsMargins(0, 0, 0, 0)
        badge_hlayout.addWidget(self.badge_frame)
        badge_hlayout.addStretch()
        info_side_layout.addLayout(badge_hlayout)

        header_layout.addLayout(info_side_layout, stretch=1)

        self.duration_label = QLabel('', self.hero_card)
        self.duration_label.hide()

        card_layout.addWidget(header_widget)

        # ── Top Divider ───────────────────────────────────────────────────────
        self.divider_top = QFrame(self.hero_card)
        self.divider_top.setFrameShape(QFrame.Shape.HLine)
        self.divider_top.setFrameShadow(QFrame.Shadow.Plain)
        self.divider_top.setFixedHeight(1)
        card_layout.addWidget(self.divider_top)

        # ── 2. Segmented Switcher (Video vs Music) ───────────────────────────
        self.tab_container = QFrame(self.hero_card)
        self.tab_container.setObjectName("SegmentedTabContainer")
        self.tab_container.setFixedHeight(38)
        tab_layout = QHBoxLayout(self.tab_container)
        tab_layout.setContentsMargins(3, 3, 3, 3)
        tab_layout.setSpacing(6)

        self.tab_video_btn = QPushButton(tr('tab_video'), self.tab_container)
        self.tab_video_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_video_btn.setCheckable(True)
        self.tab_video_btn.setChecked(True)
        self.tab_video_btn.setFixedHeight(30)
        self.tab_video_btn.setIconSize(QSize(16, 16))
        self.tab_video_btn.clicked.connect(lambda: self._on_tab_changed("video"))
        tab_layout.addWidget(self.tab_video_btn)

        self.tab_audio_btn = QPushButton(tr('tab_music'), self.tab_container)
        self.tab_audio_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_audio_btn.setCheckable(True)
        self.tab_audio_btn.setFixedHeight(30)
        self.tab_audio_btn.setIconSize(QSize(16, 16))
        self.tab_audio_btn.clicked.connect(lambda: self._on_tab_changed("audio"))
        tab_layout.addWidget(self.tab_audio_btn)

        card_layout.addWidget(self.tab_container)

        # ── 3. Quality Tiles Section ──────────────────────────────────────────
        quality_header_layout = QHBoxLayout()
        quality_header_layout.setContentsMargins(0, 0, 0, 0)
        quality_header_layout.setSpacing(8)

        self.quality_header_icon = QLabel(self.hero_card)
        self.quality_header_icon.setFixedSize(16, 16)
        quality_header_layout.addWidget(self.quality_header_icon)

        self.quality_section_header = QLabel(tr('choose_video_quality'), self.hero_card)
        q_hdr_font = QFont()
        q_hdr_font.setPointSize(10)
        q_hdr_font.setBold(True)
        self.quality_section_header.setFont(q_hdr_font)
        quality_header_layout.addWidget(self.quality_section_header)
        quality_header_layout.addStretch()

        card_layout.addLayout(quality_header_layout)

        self.quality_grid = QualityGridWidget(self.hero_card, theme_manager=self.main_app.theme_manager)
        self.quality_grid.quality_selected.connect(self._on_quality_tile_selected)
        card_layout.addWidget(self.quality_grid)

        # Hidden underlying QComboBox for backwards compatibility (NEVER shown)
        self.format_combo = QComboBox(self.hero_card)
        self.format_combo.addItem(tr("waiting_url"), "")
        self.format_combo.setEnabled(False)
        self.format_combo.hide()
        self.format_combo.currentIndexChanged.connect(self._on_format_combo_index_changed)
        card_layout.addWidget(self.format_combo)

        # ── 4. Subtitle Section (Clean Header + Full width Combobox) ──────────
        self.sub_section = QFrame(self.hero_card)
        self.sub_section.setObjectName("SubtitleSection")
        sub_layout = QVBoxLayout(self.sub_section)
        sub_layout.setContentsMargins(0, 0, 0, 0)
        sub_layout.setSpacing(6)

        sub_header_layout = QHBoxLayout()
        sub_header_layout.setContentsMargins(0, 0, 0, 0)
        sub_header_layout.setSpacing(8)

        self.sub_header_icon = QLabel(self.sub_section)
        self.sub_header_icon.setFixedSize(16, 16)
        sub_header_layout.addWidget(self.sub_header_icon)

        self.sub_header_lbl = QLabel(tr('subtitles_header'), self.sub_section)
        sub_hdr_font = QFont()
        sub_hdr_font.setPointSize(10)
        sub_hdr_font.setBold(True)
        self.sub_header_lbl.setFont(sub_hdr_font)
        sub_header_layout.addWidget(self.sub_header_lbl)
        sub_header_layout.addStretch()

        sub_layout.addLayout(sub_header_layout)

        self.sub_combo = QComboBox(self.sub_section)
        self.sub_combo.setFixedHeight(34)
        self.sub_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sub_combo.setIconSize(QSize(16, 16))
        self.sub_combo.currentIndexChanged.connect(self._on_sub_combo_changed)
        sub_layout.addWidget(self.sub_combo)

        # Backward compatibility dummy checkbox
        self.sub_cb = QCheckBox(self.sub_section)
        self.sub_cb.hide()

        card_layout.addWidget(self.sub_section)

        # ── 5. Download Folder Section (Two Rows: Header row + Path Input & Button)
        self.folder_section = QFrame(self.hero_card)
        self.folder_section.setObjectName("FolderSection")
        folder_layout = QVBoxLayout(self.folder_section)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder_layout.setSpacing(6)

        folder_header_layout = QHBoxLayout()
        folder_header_layout.setContentsMargins(0, 0, 0, 0)
        folder_header_layout.setSpacing(8)

        self.folder_header_icon = QLabel(self.folder_section)
        self.folder_header_icon.setFixedSize(16, 16)
        folder_header_layout.addWidget(self.folder_header_icon)

        self.folder_header_lbl = QLabel(tr('save_directory_label'), self.folder_section)
        f_hdr_font = QFont()
        f_hdr_font.setPointSize(10)
        f_hdr_font.setBold(True)
        self.folder_header_lbl.setFont(f_hdr_font)
        folder_header_layout.addWidget(self.folder_header_lbl)
        folder_header_layout.addStretch()

        folder_layout.addLayout(folder_header_layout)

        folder_row = QHBoxLayout()
        folder_row.setContentsMargins(0, 0, 0, 0)
        folder_row.setSpacing(10)

        self.folder_path_input = QLineEdit(self.folder_section)
        self.folder_path_input.setReadOnly(True)
        self.folder_path_input.setFixedHeight(34)
        folder_row.addWidget(self.folder_path_input, stretch=1)

        self.folder_change_btn = QPushButton(tr('btn_change_folder'), self.folder_section)
        self.folder_change_btn.setObjectName("FolderChangeBtn")
        self.folder_change_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folder_change_btn.setFixedHeight(34)
        self.folder_change_btn.setIconSize(QSize(16, 16))
        self.folder_change_btn.clicked.connect(self._on_change_folder_clicked)
        folder_row.addWidget(self.folder_change_btn)

        folder_layout.addLayout(folder_row)
        card_layout.addWidget(self.folder_section)

        # ── Bottom Divider ────────────────────────────────────────────────────
        self.divider_bottom = QFrame(self.hero_card)
        self.divider_bottom.setFrameShape(QFrame.Shape.HLine)
        self.divider_bottom.setFrameShadow(QFrame.Shadow.Plain)
        self.divider_bottom.setFixedHeight(1)
        card_layout.addWidget(self.divider_bottom)

        # ── 6. Bottom Controls: Remember Choice + Cancel + Download Now ───────
        controls_layout = QHBoxLayout()
        controls_layout.setContentsMargins(0, 4, 0, 0)
        controls_layout.setSpacing(14)

        self.remember_choice_cb = QCheckBox(tr("remember_my_choice"), self.hero_card)
        self.remember_choice_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remember_choice_cb.toggled.connect(self.on_remember_choice_toggled)
        controls_layout.addWidget(self.remember_choice_cb)

        controls_layout.addStretch()

        self.cancel_btn = QPushButton(tr('btn_cancel'), self.hero_card)
        self.cancel_btn.setObjectName("btn_cancel_hero")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setFixedHeight(38)
        self.cancel_btn.setIconSize(QSize(16, 16))
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)
        controls_layout.addWidget(self.cancel_btn)

        self.download_btn = QPushButton(tr('start_download'), self.hero_card)
        self.download_btn.setObjectName("btn_download_hero")
        self.download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_btn.setFixedHeight(38)
        self.download_btn.setIconSize(QSize(18, 18))
        self.download_btn.clicked.connect(self._on_download_clicked)
        controls_layout.addWidget(self.download_btn)

        card_layout.addLayout(controls_layout)
        root_layout.addWidget(self.hero_card)

        self.update_theme()

    def _load_remember_state(self):
        remember_checked = self.main_app.settings_manager.get("remember_format_choice", False)
        self.remember_choice_cb.setChecked(remember_checked)

    def _on_tab_changed(self, mode: str):
        is_dark = (self.main_app.theme_manager.get_actual_theme() == "dark")
        text_primary = "#f1f5f9" if is_dark else "#0f172a"
        if mode == "video":
            self.tab_video_btn.setChecked(True)
            self.tab_audio_btn.setChecked(False)
            self.quality_section_header.setText(tr('choose_video_quality'))
            self.quality_header_icon.setPixmap(get_colored_icon("assets/icons/clapperboard.svg", text_primary).pixmap(16, 16))
        else:
            self.tab_video_btn.setChecked(False)
            self.tab_audio_btn.setChecked(True)
            self.quality_section_header.setText(tr('choose_audio_quality'))
            self.quality_header_icon.setPixmap(get_colored_icon("assets/icons/music.svg", text_primary).pixmap(16, 16))
        self.quality_grid.set_mode(mode)
        self._apply_tab_styles()

    def _on_quality_tile_selected(self, global_idx, fmt_info):
        self._current_selected_format = fmt_info
        from gui.components.quality_tiles import parse_format_title, parse_format_size
        title_name = parse_format_title(fmt_info)
        size_str = parse_format_size(fmt_info)
        badge_prefix = tr('selected_quality_badge')
        accent = self.main_app.theme_manager.get_accent_hex()
        self.badge_icon_lbl.setPixmap(get_colored_icon("assets/icons/sparkles.svg", accent).pixmap(14, 14))
        self.badge_icon_lbl.show()
        if size_str and size_str != tr("size_unknown") and "Unknown" not in size_str:
            badge_text = f"{badge_prefix} {title_name} (~{size_str})"
        else:
            badge_text = f"{badge_prefix} {title_name}"
        self.quality_badge_lbl.setText(badge_text)

        # Sync underlying format_combo
        if 0 <= global_idx < self.format_combo.count():
            if self.format_combo.currentIndex() != global_idx:
                self.format_combo.blockSignals(True)
                self.format_combo.setCurrentIndex(global_idx)
                self.format_combo.blockSignals(False)
                self.save_format_preference()

    def _on_format_combo_index_changed(self, idx):
        if idx >= 0:
            code = self.format_combo.itemData(idx)
            if code:
                self.quality_grid.select_by_format_code(str(code))
                self.save_format_preference()

    def _on_change_folder_clicked(self):
        current_dir = self.main_app.last_save_dir or os.path.join(os.path.expanduser("~"), "Downloads")
        new_dir = QFileDialog.getExistingDirectory(self, tr("dialog_save_media_as"), current_dir)
        if new_dir:
            self.main_app.last_save_dir = new_dir
            self.folder_path_input.setText(new_dir)
            self.folder_path_input.setToolTip(new_dir)
            if hasattr(self.main_app, 'save_settings'):
                self.main_app.save_settings(new_dir)

    def _on_download_clicked(self):
        self.download_requested.emit()

    def _on_rename_clicked(self):
        from PyQt6.QtWidgets import QInputDialog, QLineEdit
        current_title = self.title_label.text().strip() or self.clean_title
        new_title, ok = QInputDialog.getText(
            self,
            tr("rename_dialog_title"),
            tr("rename_dialog_prompt"),
            QLineEdit.EchoMode.Normal,
            current_title
        )
        if ok and new_title.strip():
            cleaned_text = new_title.strip()
            self.title_label.setText(cleaned_text)
            self.title_label.setToolTip(cleaned_text)
            self.clean_title = clean_and_shorten_title(cleaned_text)
            if hasattr(self.main_app, 'page_search'):
                self.main_app.page_search.clean_title = self.clean_title

    def _on_cancel_clicked(self):
        self.cancel_requested.emit()

    def populate(self, title, duration_secs, image_data, format_list, subtitles_dict, extra_info=None):
        self.thumbnail_url = (extra_info or {}).get("thumbnail_url")
        self.clean_title = clean_and_shorten_title(title)
        self._format_list = format_list

        self.title_label.setText(title)
        self.title_label.setToolTip(title)

        is_dark = (self.main_app.theme_manager.get_actual_theme() == "dark")
        sec_color = "#94a3b8" if is_dark else "#64748b"

        if extra_info:
            uploader = extra_info.get('uploader', '')
            view_count = extra_info.get('view_count')
            upload_date = extra_info.get('upload_date', '')

            if uploader:
                self.channel_icon_lbl.setPixmap(get_colored_icon("assets/icons/user.svg", sec_color).pixmap(14, 14))
                self.channel_label.setText(uploader)
                self.channel_icon_lbl.show()
                self.channel_label.show()
            else:
                self.channel_icon_lbl.hide()
                self.channel_label.hide()

            views_str = format_views(view_count)
            date_str = get_relative_time(upload_date)

            if views_str:
                self.views_sep_lbl.setVisible(bool(uploader))
                self.views_icon_lbl.setPixmap(get_colored_icon("assets/icons/eye.svg", sec_color).pixmap(14, 14))
                self.views_label.setText(views_str)
                self.views_icon_lbl.show()
                self.views_label.show()
            else:
                self.views_sep_lbl.hide()
                self.views_icon_lbl.hide()
                self.views_label.hide()

            if date_str:
                self.date_sep_lbl.setVisible(bool(uploader or views_str))
                self.date_icon_lbl.setPixmap(get_colored_icon("assets/icons/calendar.svg", sec_color).pixmap(14, 14))
                self.date_label.setText(date_str)
                self.date_icon_lbl.show()
                self.date_label.show()
            else:
                self.date_sep_lbl.hide()
                self.date_icon_lbl.hide()
                self.date_label.hide()
        else:
            self.channel_icon_lbl.hide()
            self.channel_label.hide()
            self.views_sep_lbl.hide()
            self.views_icon_lbl.hide()
            self.views_label.hide()
            self.date_sep_lbl.hide()
            self.date_icon_lbl.hide()
            self.date_label.hide()

        m, s = divmod(duration_secs or 0, 60)
        h, m = divmod(m, 60)
        self.duration_str = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
        self.thumb_label.set_duration_text(self.duration_str)

        if image_data:
            pixmap = QPixmap()
            if pixmap.loadFromData(image_data):
                self.thumb_label.setPixmap(pixmap)
                self.thumb_label._pixmap = pixmap
                self.thumb_label.show()

        # Populate underlying combo for backwards compatibility
        self.format_combo.blockSignals(True)
        self.format_combo.clear()
        for item in format_list:
            if item.get('type') == 'separator':
                self.format_combo.insertSeparator(self.format_combo.count())
            else:
                self.format_combo.addItem(item.get('label', ''), item.get('format_code', ''))
        self.format_combo.hide()
        self.format_combo.setEnabled(True)
        self.format_combo.blockSignals(False)

        # Populate quality grid
        self.quality_grid.set_formats(format_list)

        # Populate subtitles
        self._populate_subtitles(subtitles_dict)

        # Update download path section
        mgr = self.main_app.settings_manager
        dl_type = mgr.get("download_path_type", "downloads")
        if dl_type == "always_ask":
            self.folder_section.hide()
        else:
            self.folder_section.show()
            current_dir = self.main_app.last_save_dir or mgr.get("custom_path") or os.path.join(os.path.expanduser("~"), "Downloads")
            self.folder_path_input.setText(current_dir)
            self.folder_path_input.setToolTip(current_dir)

        # Auto select saved format preference
        self.auto_select_saved_format()

        # Reset tab to video
        self._on_tab_changed("video")

        self.download_btn.setEnabled(True)
        self.sub_section.show()
        self.hero_card.show()
        self.show()
        self.update_theme()

    def show_placeholder(self, title="", pixmap=None, extra_info=None):
        self.thumbnail_url = (extra_info or {}).get("thumbnail_url")
        if title:
            self.clean_title = clean_and_shorten_title(title)
            self.title_label.setText(title)
            self.title_label.setToolTip(title)

        if pixmap and not pixmap.isNull():
            self.thumb_label.setPixmap(pixmap)
            self.thumb_label._pixmap = pixmap
            self.thumb_label.show()
        else:
            self.thumb_label.show_loading()

        is_dark = (self.main_app.theme_manager.get_actual_theme() == "dark")
        sec_color = "#94a3b8" if is_dark else "#64748b"

        if extra_info:
            uploader = extra_info.get('uploader', '')
            if uploader:
                self.channel_icon_lbl.setPixmap(get_colored_icon("assets/icons/user.svg", sec_color).pixmap(14, 14))
                self.channel_label.setText(uploader)
                self.channel_icon_lbl.show()
                self.channel_label.show()
            views_str = extra_info.get('view_count', '')
            if views_str:
                self.views_sep_lbl.setVisible(bool(uploader))
                self.views_icon_lbl.setPixmap(get_colored_icon("assets/icons/eye.svg", sec_color).pixmap(14, 14))
                self.views_label.setText(str(views_str))
                self.views_icon_lbl.show()
                self.views_label.show()
            dur = extra_info.get('duration')
            if dur:
                m, s = divmod(dur or 0, 60)
                h, m = divmod(m, 60)
                self.duration_str = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
                self.thumb_label.set_duration_text(self.duration_str)

        accent = self.main_app.theme_manager.get_accent_hex()
        self.badge_icon_lbl.setPixmap(get_colored_icon("assets/icons/hourglass.svg", accent).pixmap(14, 14))
        self.badge_icon_lbl.show()
        self.quality_badge_lbl.setText(tr("search_loading_formats"))
        self.download_btn.setEnabled(False)

        # Subtitles placeholder state
        self.sub_combo.blockSignals(True)
        self.sub_combo.clear()
        hour_icon = get_colored_icon("assets/icons/hourglass.svg", "#94a3b8")
        self.sub_combo.addItem(hour_icon, tr("fetching_subtitles"), "")
        self.sub_combo.setEnabled(False)
        self.sub_cb.setEnabled(False)
        self.sub_cb.setChecked(False)
        self.sub_combo.blockSignals(False)
        self.sub_section.show()

        # Update download path section
        mgr = self.main_app.settings_manager
        dl_type = mgr.get("download_path_type", "downloads")
        if dl_type == "always_ask":
            self.folder_section.hide()
        else:
            self.folder_section.show()
            current_dir = self.main_app.last_save_dir or mgr.get("custom_path") or os.path.join(os.path.expanduser("~"), "Downloads")
            self.folder_path_input.setText(current_dir)
            self.folder_path_input.setToolTip(current_dir)

        self._on_tab_changed("video")
        self.quality_grid.show_skeleton(4)
        self.quality_grid.show()
        self.hero_card.show()
        self.show()
        self.update_theme()

    def _populate_subtitles(self, subtitles_dict):
        self.sub_combo.blockSignals(True)
        self.sub_combo.clear()

        if not subtitles_dict:
            self._disable_subs()
            self.sub_combo.blockSignals(False)
            return

        filtered = {
            lang: info for lang, info in subtitles_dict.items()
            if "live_chat" not in lang.lower() and "chat" not in lang.lower()
        }
        if not filtered:
            self._disable_subs()
            self.sub_combo.blockSignals(False)
            return

        primary_lang = self.main_app.settings_manager.get("primary_sub_lang", "ar")
        secondary_lang = self.main_app.settings_manager.get("secondary_sub_lang", "en")

        def get_lang_priority(lang_code):
            base = lang_code.split('-')[0].lower()
            if base == primary_lang.lower():
                return 0
            elif base == secondary_lang.lower():
                return 1
            return 2

        manual_subs, original_auto_subs, other_auto_subs = [], [], []
        for lang_code, s_info in filtered.items():
            is_orig = "-orig" in lang_code.lower() or "-original" in lang_code.lower()
            stype = s_info.get('type', 'Manual') if isinstance(s_info, dict) else 'Manual'
            if stype == 'Manual':
                manual_subs.append((lang_code, s_info))
            elif stype == 'Auto' and is_orig:
                original_auto_subs.append((lang_code, s_info))
            else:
                other_auto_subs.append((lang_code, s_info))

        top_group = manual_subs if manual_subs else original_auto_subs
        bottom_group = (original_auto_subs + other_auto_subs) if manual_subs else other_auto_subs
        top_group.sort(key=lambda x: get_lang_priority(x[0]))
        bottom_group.sort(key=lambda x: get_lang_priority(x[0]))

        # First option: None
        cancel_icon = get_colored_icon("assets/icons/cancel.svg", "#ef4444")
        self.sub_combo.addItem(cancel_icon, tr('none_subtitle'), "")

        globe_icon = get_colored_icon("assets/icons/globe.svg", "#3b82f6")
        best_match_idx = -1
        all_subs = top_group + bottom_group
        for idx, (lang_code, s_info) in enumerate(all_subs, start=1):
            is_orig = "-orig" in lang_code.lower() or "-original" in lang_code.lower()
            type_val = s_info.get('type', 'Manual') if isinstance(s_info, dict) else 'Manual'
            code_val = s_info.get('code', lang_code) if isinstance(s_info, dict) else lang_code
            type_tag = tr("manual_tag") if type_val == 'Manual' else tr("auto_tag")
            if is_orig:
                type_str = f"{tr('original_tag')} - {type_tag}"
            else:
                type_str = type_tag
            lang_name = get_full_language_name(lang_code)
            label = f"{lang_name} ({type_str})"
            self.sub_combo.addItem(globe_icon, label, code_val)

            base = lang_code.split('-')[0].lower()
            if best_match_idx == -1 and base == primary_lang.lower():
                best_match_idx = idx

        # Auto select preferred language or top item
        if best_match_idx != -1:
            self.sub_combo.setCurrentIndex(best_match_idx)
            self.sub_cb.setChecked(True)
        elif self.sub_combo.count() > 1:
            self.sub_combo.setCurrentIndex(1)
            self.sub_cb.setChecked(True)
        else:
            self.sub_combo.setCurrentIndex(0)
            self.sub_cb.setChecked(False)

        self.sub_combo.setEnabled(True)
        self.sub_combo.show()
        self.sub_combo.blockSignals(False)

    def _disable_subs(self):
        self.sub_combo.blockSignals(True)
        self.sub_combo.clear()
        cancel_icon = get_colored_icon("assets/icons/cancel.svg", "#ef4444")
        self.sub_combo.addItem(cancel_icon, tr('no_subtitles_found'), "")
        self.sub_combo.setEnabled(False)
        self.sub_cb.setChecked(False)
        self.sub_combo.blockSignals(False)

    def _on_sub_combo_changed(self, idx):
        if idx >= 0:
            data = self.sub_combo.itemData(idx)
            has_sub = bool(data)
            self.sub_cb.setChecked(has_sub)

    def toggle_sub_combo(self, checked):
        pass

    def _apply_tab_styles(self):
        is_dark = (self.main_app.theme_manager.get_actual_theme() == "dark")
        bg_container = "#080e1b" if is_dark else "#f1f5f9"
        border_container = "#1e293b" if is_dark else "#e2e8f0"
        self.tab_container.setStyleSheet(f"""
            QFrame#SegmentedTabContainer {{
                background-color: {bg_container};
                border: 1px solid {border_container};
                border-radius: 12px;
            }}
        """)
        active_style = f"""
            QPushButton {{
                background-color: {'#152238' if is_dark else '#ffffff'};
                color: {'#ffffff' if is_dark else '#0f172a'};
                border: 1px solid {'#334155' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                font-weight: bold;
                padding: 4px 14px;
            }}
        """
        inactive_style = f"""
            QPushButton {{
                background: transparent;
                color: {'#94a3b8' if is_dark else '#64748b'};
                border: none;
                border-radius: 8px;
                font-weight: 500;
                padding: 4px 14px;
            }}
            QPushButton:hover {{
                color: {'#ffffff' if is_dark else '#0f172a'};
            }}
        """
        self.tab_video_btn.setStyleSheet(active_style if self.tab_video_btn.isChecked() else inactive_style)
        self.tab_audio_btn.setStyleSheet(active_style if self.tab_audio_btn.isChecked() else inactive_style)

        text_active = "#ffffff" if is_dark else "#0f172a"
        text_inactive = "#94a3b8" if is_dark else "#64748b"
        self.tab_video_btn.setIcon(get_colored_icon("assets/icons/video.svg", text_active if self.tab_video_btn.isChecked() else text_inactive))
        self.tab_audio_btn.setIcon(get_colored_icon("assets/icons/music.svg", text_active if self.tab_audio_btn.isChecked() else text_inactive))

    def update_theme(self):
        is_dark = self.main_app.theme_manager.is_dark()
        accent = self.main_app.theme_manager.get_accent_hex()
        _acc_dict = self.main_app.theme_manager.get_accent_palette()
        accent_gradient = _acc_dict["accent"]
        accent_gradient_hover = _acc_dict["accent_hover"]

        bg_card = "#0d1527" if is_dark else "#ffffff"
        border_card = "rgba(51, 65, 85, 0.6)" if is_dark else "#cbd5e1"
        if getattr(self, 'is_dialog', False):
            self.hero_card.setStyleSheet("""
                QFrame#MediaHeroCard {
                    background-color: transparent;
                    border: none;
                }
            """)
        else:
            self.hero_card.setStyleSheet(f"""
                QFrame#MediaHeroCard {{
                    background-color: {bg_card};
                    border: 1.5px solid {border_card};
                    border-radius: 16px;
                }}
            """)

        self.badge_frame.setStyleSheet(f"""
            QFrame#QualitySummaryBadge {{
                background-color: rgba(249, 115, 22, 0.12);
                border: 1px solid {accent};
                border-radius: 14px;
            }}
        """)
        self.quality_badge_lbl.setStyleSheet(f"color: {accent}; font-weight: bold;")

        divider_color = "#243249" if is_dark else "#e2e8f0"
        divider_style = f"background-color: {divider_color}; border: none;"
        self.divider_top.setStyleSheet(divider_style)
        self.divider_bottom.setStyleSheet(divider_style)

        rename_border = "rgba(51, 65, 85, 0.7)" if is_dark else "#cbd5e1"
        rename_hover_bg = "rgba(59, 130, 246, 0.15)"
        self.btn_rename.setStyleSheet(f"""
            QPushButton#btn_rename_title {{
                background-color: transparent;
                border: 1px solid {rename_border};
                border-radius: 6px;
                padding: 2px;
            }}
            QPushButton#btn_rename_title:hover {{
                background-color: {rename_hover_bg};
                border-color: {accent};
            }}
        """)
        self.btn_rename.setIcon(get_colored_icon("assets/icons/edit.svg", "#94a3b8" if is_dark else "#64748b"))

        self._apply_tab_styles()

        self.sub_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {'#080e1b' if is_dark else '#f8fafc'};
                color: {'#f1f5f9' if is_dark else '#0f172a'};
                border: 1px solid {'#1e293b' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                padding: 6px 14px;
                font-size: 13px;
            }}
            QComboBox:hover {{
                border-color: {'#334155' if is_dark else '#94a3b8'};
            }}
            QComboBox:disabled {{
                background-color: {'#060a14' if is_dark else '#f1f5f9'};
                color: {'#475569' if is_dark else '#94a3b8'};
                border-color: {'#151f30' if is_dark else '#e2e8f0'};
            }}
            QComboBox QAbstractItemView {{
                background-color: {'#0d1527' if is_dark else '#ffffff'};
                color: {'#f1f5f9' if is_dark else '#0f172a'};
                border: 1px solid {'#1e293b' if is_dark else '#cbd5e1'};
                selection-background-color: {'#1e293b' if is_dark else '#e2e8f0'};
                selection-color: {'#ffffff' if is_dark else '#0f172a'};
            }}
        """)

        self.folder_path_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {'#080e1b' if is_dark else '#f8fafc'};
                color: {'#94a3b8' if is_dark else '#475569'};
                border: 1px solid {'#1e293b' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                padding: 6px 14px;
                font-size: 13px;
            }}
        """)
        self.folder_change_btn.setStyleSheet(f"""
            QPushButton#FolderChangeBtn {{
                background-color: {'#152238' if is_dark else '#e2e8f0'};
                color: {'#f8fafc' if is_dark else '#1e293b'};
                border: 1px solid {'#1e293b' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                padding: 6px 18px;
                font-weight: 600;
                font-size: 13px;
            }}
            QPushButton#FolderChangeBtn:hover {{
                background-color: {'#1e293b' if is_dark else '#cbd5e1'};
                border-color: {'#334155' if is_dark else '#94a3b8'};
            }}
        """)

        self.cancel_btn.setStyleSheet(f"""
            QPushButton#btn_cancel_hero {{
                background: transparent;
                color: {'#94a3b8' if is_dark else '#64748b'};
                border: 1.5px solid {'#334155' if is_dark else '#cbd5e1'};
                border-radius: 19px;
                padding: 6px 24px;
                font-weight: 600;
                font-size: 13px;
            }}
            QPushButton#btn_cancel_hero:hover {{
                background: {'rgba(51, 65, 85, 0.3)' if is_dark else '#f1f5f9'};
                color: {'#ffffff' if is_dark else '#0f172a'};
                border-color: {'#64748b' if is_dark else '#94a3b8'};
            }}
        """)

        self.download_btn.setStyleSheet(f"""
            QPushButton#btn_download_hero {{
                background: {accent_gradient};
                color: #ffffff;
                border: 1px solid transparent;
                border-radius: 19px;
                padding: 6px 28px;
                font-weight: bold;
                font-size: 13px;
            }}
            QPushButton#btn_download_hero:hover {{
                background: {accent_gradient_hover};
            }}
            QPushButton#btn_download_hero:disabled {{
                background: {'#334155' if is_dark else '#cbd5e1'};
                color: {'#64748b' if is_dark else '#94a3b8'};
            }}
        """)

        text_primary = "#f1f5f9" if is_dark else "#0f172a"
        text_secondary = "#94a3b8" if is_dark else "#64748b"
        self.title_label.setStyleSheet(f"color: {text_primary};")
        self.channel_label.setStyleSheet(f"color: {text_secondary}; font-weight: bold; font-size: 12px;")
        self.views_sep_lbl.setStyleSheet(f"color: {text_secondary}; font-weight: bold;")
        self.views_label.setStyleSheet(f"color: {text_secondary}; font-size: 11px;")
        self.date_sep_lbl.setStyleSheet(f"color: {text_secondary}; font-weight: bold;")
        self.date_label.setStyleSheet(f"color: {text_secondary}; font-size: 11px;")
        self.meta_label.setStyleSheet(f"color: {text_secondary}; font-size: 11px;")
        self.quality_section_header.setStyleSheet(f"color: {text_primary};")
        self.sub_header_lbl.setStyleSheet(f"color: {text_primary};")
        self.folder_header_lbl.setStyleSheet(f"color: {text_primary};")
        self.remember_choice_cb.setStyleSheet(f"color: {text_secondary}; font-size: 12px;")

        # Tint icons
        self.sub_header_icon.setPixmap(get_colored_icon("assets/icons/subtitles.svg", text_primary).pixmap(16, 16))
        self.folder_header_icon.setPixmap(get_colored_icon("assets/icons/folder.svg", text_primary).pixmap(16, 16))
        self.folder_change_btn.setIcon(get_colored_icon("assets/icons/folder-open.svg", text_primary))
        self.cancel_btn.setIcon(get_colored_icon("assets/icons/cancel.svg", text_secondary))
        self.download_btn.setIcon(get_colored_icon("assets/icons/download.svg", "#ffffff"))

        mode = getattr(self.quality_grid, 'mode', 'video')
        q_icon = "assets/icons/clapperboard.svg" if mode == "video" else "assets/icons/music.svg"
        self.quality_header_icon.setPixmap(get_colored_icon(q_icon, text_primary).pixmap(16, 16))

        if hasattr(self, 'quality_grid') and hasattr(self.quality_grid, 'update_theme'):
            self.quality_grid.update_theme()

        if self.channel_label.isVisible():
            self.channel_icon_lbl.setPixmap(get_colored_icon("assets/icons/user.svg", text_secondary).pixmap(14, 14))
        if self.views_label.isVisible():
            self.views_icon_lbl.setPixmap(get_colored_icon("assets/icons/eye.svg", text_secondary).pixmap(14, 14))
        if self.date_label.isVisible():
            self.date_icon_lbl.setPixmap(get_colored_icon("assets/icons/calendar.svg", text_secondary).pixmap(14, 14))

    def get_selected_sub_lang(self):
        if hasattr(self, 'sub_combo') and self.sub_combo.isEnabled():
            code = self.sub_combo.currentData()
            if code:
                return code
        if hasattr(self, 'sub_cb') and self.sub_cb.isChecked():
            return self.sub_combo.currentData()
        return None

    def reset(self):
        self.title_label.setText("")
        self.title_label.setToolTip("")
        self.channel_icon_lbl.hide()
        self.channel_label.setText("")
        self.channel_label.hide()
        self.views_sep_lbl.hide()
        self.views_icon_lbl.hide()
        self.views_label.setText("")
        self.views_label.hide()
        self.date_sep_lbl.hide()
        self.date_icon_lbl.hide()
        self.date_label.setText("")
        self.date_label.hide()
        self.meta_label.setText("")
        self.meta_label.hide()
        self.duration_label.setText("")
        self.thumb_label.hide()
        self.thumb_label.clear()
        self.badge_icon_lbl.clear()
        self.quality_badge_lbl.setText("")
        self.format_combo.clear()
        self.format_combo.addItem(tr("waiting_url"), "")
        self.format_combo.setEnabled(False)
        self.sub_cb.hide()
        self.sub_combo.hide()
        self.hero_card.hide()
        self.hide()
