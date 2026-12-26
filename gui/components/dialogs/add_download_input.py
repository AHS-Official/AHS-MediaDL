"""Dedicated single/multiple URL input page for the add-download dialog."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.icons import get_colored_icon
from utils.locales import tr
from utils.media_urls import normalize_media_url, parse_media_urls

QUALITY_CHOICES = (
    ("144p", 144),
    ("240p", 240),
    ("360p", 360),
    ("480p", 480),
    ("720p", 720),
    ("1080p", 1080),
    ("1440p (2K)", 1440),
    ("2160p (4K)", 2160),
)


class AddDownloadInputPage(QWidget):
    """Collect one or many URLs, a single quality choice, and advanced options."""

    submitted = Signal(list, dict)

    def __init__(self, theme_manager=None, parent=None, settings_manager=None):
        super().__init__(parent)
        self.theme_manager = theme_manager
        self.settings_manager = settings_manager
        self.input_mode = "single"
        self._busy = False
        self._build_ui()
        self.update_theme()
        self.retranslate_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        root.addWidget(self.scroll_area, 1)

        content = QWidget(self.scroll_area)
        content.setObjectName("AddDownloadScrollContent")
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(14, 12, 14, 12)
        self.content_layout.setSpacing(10)
        self.scroll_area.setWidget(content)

        self.url_group = QFrame(content)
        self.url_group.setObjectName("AddDownloadUrlGroup")
        url_group_layout = QVBoxLayout(self.url_group)
        url_group_layout.setContentsMargins(14, 14, 14, 14)
        url_group_layout.setSpacing(12)

        self.mode_frame = QFrame(self.url_group)
        self.mode_frame.setObjectName("AddDownloadModeFrame")
        mode_layout = QHBoxLayout(self.mode_frame)
        mode_layout.setContentsMargins(4, 4, 4, 4)
        mode_layout.setSpacing(4)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.single_mode_button = QPushButton(self.mode_frame)
        self.single_mode_button.setObjectName("AddDownloadSingleMode")
        self.single_mode_button.setCheckable(True)
        self.mode_group.addButton(self.single_mode_button)
        self.single_mode_button.clicked.connect(
            lambda _checked=False: self._set_input_mode("single")
        )
        mode_layout.addWidget(self.single_mode_button, 1)

        self.multi_mode_button = QPushButton(self.mode_frame)
        self.multi_mode_button.setObjectName("AddDownloadMultiMode")
        self.multi_mode_button.setCheckable(True)
        self.mode_group.addButton(self.multi_mode_button)
        self.multi_mode_button.clicked.connect(
            lambda _checked=False: self._set_input_mode("multi")
        )
        mode_layout.addWidget(self.multi_mode_button, 1)
        url_group_layout.addWidget(self.mode_frame)

        self.input_stack = QStackedWidget(self.url_group)
        self.input_stack.setObjectName("AddDownloadInputStack")
        self.input_stack.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

        self.single_page = QWidget(self.input_stack)
        self.single_page.setObjectName("AddDownloadSinglePage")
        single_layout = QHBoxLayout(self.single_page)
        single_layout.setContentsMargins(0, 0, 0, 0)
        single_layout.setSpacing(8)

        self.url_entry = QLineEdit(self.single_page)
        self.url_entry.setObjectName("AddDownloadUrlEntry")
        self.url_entry.setClearButtonEnabled(True)
        self.url_entry.setMinimumHeight(42)
        self.url_entry.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.url_entry.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        single_layout.addWidget(self.url_entry, 1)

        self.paste_button = QPushButton(self.single_page)
        self.paste_button.setObjectName("AddDownloadPaste")
        self.paste_button.setFixedSize(42, 42)
        self.paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_button.clicked.connect(self._paste_single)
        single_layout.addWidget(self.paste_button)
        self.input_stack.addWidget(self.single_page)

        self.multi_page = QWidget(self.input_stack)
        self.multi_page.setObjectName("AddDownloadMultiPage")
        multi_layout = QVBoxLayout(self.multi_page)
        multi_layout.setContentsMargins(0, 0, 0, 0)
        multi_layout.setSpacing(8)

        self.multi_hint = QLabel(self.multi_page)
        self.multi_hint.setWordWrap(True)
        self.multi_hint.setObjectName("AddDownloadMultiHint")
        multi_layout.addWidget(self.multi_hint)

        self.multi_text = QPlainTextEdit(self.multi_page)
        self.multi_text.setObjectName("AddDownloadMultiText")
        self.multi_text.setMinimumHeight(96)
        self.multi_text.setMaximumHeight(120)
        self.multi_text.setTabChangesFocus(False)
        self.multi_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.multi_text.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        multi_layout.addWidget(self.multi_text)

        multi_paste_row = QHBoxLayout()
        multi_paste_row.addStretch()
        self.multi_paste_button = QPushButton(self.multi_page)
        self.multi_paste_button.setObjectName("AddDownloadMultiPaste")
        self.multi_paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.multi_paste_button.clicked.connect(self._paste_multiple)
        multi_paste_row.addWidget(self.multi_paste_button)
        multi_layout.addLayout(multi_paste_row)
        self.input_stack.addWidget(self.multi_page)
        url_group_layout.addWidget(self.input_stack)

        self.validation_label = QLabel(self.url_group)
        self.validation_label.setObjectName("AddDownloadValidation")
        self.validation_label.setWordWrap(True)
        self.validation_label.hide()
        url_group_layout.addWidget(self.validation_label)

        self.content_layout.addWidget(self.url_group)

        self.quick_group = QFrame(content)
        self.quick_group.setObjectName("AddDownloadQuickGroup")
        quick_layout = QHBoxLayout(self.quick_group)
        quick_layout.setContentsMargins(12, 10, 12, 10)
        quick_layout.setSpacing(12)

        self.quality_label = QLabel(self.quick_group)
        self.quality_label.setObjectName("AddDownloadQualityLabel")
        quick_layout.addWidget(self.quality_label)

        self.quality_combo = QComboBox(self.quick_group)
        self.quality_combo.setObjectName("AddDownloadQualityCombo")
        self.quality_combo.setMinimumHeight(36)
        self.quality_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        quick_layout.addWidget(self.quality_combo, 1)
        self.content_layout.addWidget(self.quick_group)

        self.advanced_group = QFrame(content)
        self.advanced_group.setObjectName("AddDownloadAdvancedGroup")
        advanced_outer = QVBoxLayout(self.advanced_group)
        advanced_outer.setContentsMargins(0, 0, 0, 0)
        advanced_outer.setSpacing(0)

        self.advanced_toggle = QPushButton(self.advanced_group)
        self.advanced_toggle.setObjectName("AddDownloadAdvancedToggle")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setChecked(False)
        self.advanced_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.advanced_toggle.setMinimumHeight(38)
        self.advanced_toggle.toggled.connect(self._on_advanced_toggled)
        advanced_outer.addWidget(self.advanced_toggle)

        self.advanced_panel = QFrame(self.advanced_group)
        self.advanced_panel.setObjectName("AddDownloadAdvancedPanel")
        advanced_layout = QVBoxLayout(self.advanced_panel)
        advanced_layout.setContentsMargins(14, 10, 14, 12)
        advanced_layout.setSpacing(10)

        self.subtitles_checkbox = QCheckBox(self.advanced_panel)
        self.subtitles_checkbox.setObjectName("AddDownloadSubtitlesCheck")
        self.subtitles_checkbox.setChecked(False)
        advanced_layout.addWidget(self.subtitles_checkbox)

        self.embed_cover_checkbox = QCheckBox(self.advanced_panel)
        self.embed_cover_checkbox.setObjectName("AddDownloadEmbedCoverCheck")
        self.embed_cover_checkbox.setChecked(True)
        advanced_layout.addWidget(self.embed_cover_checkbox)

        self.embed_metadata_checkbox = QCheckBox(self.advanced_panel)
        self.embed_metadata_checkbox.setObjectName("AddDownloadEmbedMetadataCheck")
        self.embed_metadata_checkbox.setChecked(True)
        advanced_layout.addWidget(self.embed_metadata_checkbox)

        self.advanced_panel.hide()
        advanced_outer.addWidget(self.advanced_panel)
        self.content_layout.addWidget(self.advanced_group)
        self.content_layout.addStretch(1)

        self.actions_frame = QFrame(content)
        self.actions_frame.setObjectName("AddDownloadActionBar")
        action_layout = QHBoxLayout(self.actions_frame)
        action_layout.setContentsMargins(0, 4, 0, 2)
        action_layout.setSpacing(10)

        self.download_button = QPushButton(self.actions_frame)
        self.download_button.setObjectName("AddDownloadAction")
        self.download_button.setMinimumHeight(40)
        self.download_button.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.download_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_button.clicked.connect(
            lambda _checked=False: self.submit(intent="download")
        )
        action_layout.addWidget(self.download_button, 1)

        self.preview_button = QPushButton(self.actions_frame)
        self.preview_button.setObjectName("AddDownloadPreviewAction")
        self.preview_button.setMinimumHeight(40)
        self.preview_button.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.preview_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_button.clicked.connect(
            lambda _checked=False: self.submit(intent="preview")
        )
        action_layout.addWidget(self.preview_button, 1)

        self.content_layout.addWidget(self.actions_frame)

        self._populate_quality_choices(use_default_preset=True)
        self._set_input_mode("single")
        self.url_entry.returnPressed.connect(
            lambda: self.submit(intent="download")
        )

    def _default_quality_value(self):
        preset = ""
        getter = getattr(self.settings_manager, "get", None)
        if callable(getter):
            value = getter("default_preset", "1080p")
            if isinstance(value, str):
                preset = value
        preset_map = {
            "144p": 144,
            "240p": 240,
            "360p": 360,
            "480p": 480,
            "720p": 720,
            "1080p": 1080,
            "1440p": 1440,
            "2160p": 2160,
            "best_audio": "audio",
        }
        return preset_map.get(preset, 1080)

    def _populate_quality_choices(self, *, use_default_preset=False):
        current_value = (
            self._default_quality_value()
            if use_default_preset
            else self.quality_combo.currentData()
        )
        self.quality_combo.clear()
        for label, value in QUALITY_CHOICES:
            self.quality_combo.addItem(label, value)
        self.quality_combo.addItem(tr("add_dialog_audio_only"), "audio")

        target_value = current_value if current_value is not None else 1080
        index = self.quality_combo.findData(target_value)
        if index < 0:
            index = self.quality_combo.findData(1080)
        self.quality_combo.setCurrentIndex(max(index, 0))

    def _set_input_mode(self, mode):
        self.input_mode = "multi" if mode == "multi" else "single"
        is_multi = self.input_mode == "multi"
        self.single_page.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Ignored if is_multi else QSizePolicy.Policy.Preferred,
        )
        self.multi_page.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred if is_multi else QSizePolicy.Policy.Ignored,
        )
        self.input_stack.setCurrentIndex(1 if is_multi else 0)
        self.input_stack.updateGeometry()
        self.single_mode_button.setChecked(not is_multi)
        self.multi_mode_button.setChecked(is_multi)
        self.validation_label.hide()

    def _on_advanced_toggled(self, expanded):
        self.advanced_panel.setVisible(bool(expanded))
        self._update_advanced_toggle_icon()

    def _update_advanced_toggle_icon(self):
        icon_name = (
            "assets/icons/collapse.svg"
            if self.advanced_toggle.isChecked()
            else "assets/icons/expand.svg"
        )
        color = "#94a3b8" if self._is_dark() else "#64748b"
        self.advanced_toggle.setIcon(get_colored_icon(icon_name, color))
        self.advanced_toggle.setIconSize(QSize(14, 14))

    def _update_action_buttons(self):
        self.download_button.setText(tr("add_dialog_download_action"))
        self.download_button.setIcon(
            get_colored_icon("assets/icons/download.svg", "#ffffff")
        )
        self.download_button.setIconSize(QSize(16, 16))

        preview_icon_color = "#f8fafc" if self._is_dark() else "#0f172a"
        self.preview_button.setText(tr("add_dialog_preview_action"))
        self.preview_button.setIcon(
            get_colored_icon("assets/icons/eye.svg", preview_icon_color)
        )
        self.preview_button.setIconSize(QSize(16, 16))

        self.download_button.setEnabled(not self._busy)
        self.preview_button.setEnabled(not self._busy)

    def set_busy(self, busy: bool):
        """Enable or disable action buttons without changing their labels."""
        self._busy = bool(busy)
        self.download_button.setEnabled(not self._busy)
        self.preview_button.setEnabled(not self._busy)

    @staticmethod
    def _normalize_url(value):
        return normalize_media_url(value) or ""

    def _collect_urls(self):
        source = (
            self.url_entry.text()
            if self.input_mode == "single"
            else self.multi_text.toPlainText()
        )
        return list(parse_media_urls(source))

    def current_options(self, *, intent="download"):
        selected = self.quality_combo.currentData()
        if selected == "audio":
            mode = "audio"
            video_quality = None
        else:
            mode = "video"
            video_quality = int(selected) if isinstance(selected, int) else 1080
        return {
            "intent": "preview" if intent == "preview" else "download",
            "mode": mode,
            "input_mode": self.input_mode,
            "video_quality": video_quality,
            "audio_quality": "best",
            "download_subtitles": self.subtitles_checkbox.isChecked(),
            "embed_thumbnail": self.embed_cover_checkbox.isChecked(),
            "embed_metadata": self.embed_metadata_checkbox.isChecked(),
        }

    def submit(self, intent="download"):
        urls = self._collect_urls()
        if not urls:
            self.validation_label.setText(tr("add_dialog_input_error"))
            self.validation_label.show()
            return
        self.validation_label.hide()
        self.submitted.emit(urls, self.current_options(intent=intent))

    def _paste_single(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.url_entry.setText(text)

    def _paste_multiple(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.multi_text.setPlainText(text)

    def set_initial_url(self, url):
        self._set_input_mode("single")
        self.url_entry.setText(str(url or "").strip())
        self.url_entry.setFocus()

    def reset_inputs(self):
        self._set_input_mode("single")
        self.url_entry.clear()
        self.multi_text.clear()
        self._populate_quality_choices(use_default_preset=True)
        self.advanced_toggle.setChecked(False)
        self.advanced_panel.hide()
        self.subtitles_checkbox.setChecked(False)
        self.embed_cover_checkbox.setChecked(True)
        self.embed_metadata_checkbox.setChecked(True)
        self.set_busy(False)
        self.validation_label.hide()
        self._update_advanced_toggle_icon()
        self._update_action_buttons()

    def _accent_color(self):
        getter = getattr(self.theme_manager, "get_accent_hex", None)
        return getter() if callable(getter) else "#3584e4"

    def _is_dark(self):
        getter = getattr(self.theme_manager, "is_dark", None)
        if callable(getter):
            return bool(getter())
        getter = getattr(self.theme_manager, "get_actual_theme", None)
        return getter() == "dark" if callable(getter) else True

    def update_theme(self):
        dark = self._is_dark()
        accent = self._accent_color()
        background = "#111827" if dark else "#ffffff"
        surface = "#0b1220" if dark else "#f8fafc"
        border = "#334155" if dark else "#e2e8f0"
        primary = "#f8fafc" if dark else "#0f172a"
        secondary = "#94a3b8" if dark else "#64748b"

        self.scroll_area.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        self.scroll_area.viewport().setStyleSheet("background: transparent;")
        scroll_content = self.scroll_area.widget()
        if scroll_content is not None:
            scroll_content.setStyleSheet(
                "QWidget#AddDownloadScrollContent { background: transparent; border: none; }"
            )

        self.url_group.setStyleSheet(
            f"QFrame#AddDownloadUrlGroup {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; }}"
        )
        self.input_stack.setStyleSheet(
            "QStackedWidget#AddDownloadInputStack { background: transparent; border: none; }"
        )
        self.single_page.setStyleSheet(
            "QWidget#AddDownloadSinglePage { background: transparent; border: none; }"
        )
        self.multi_page.setStyleSheet(
            "QWidget#AddDownloadMultiPage { background: transparent; border: none; }"
        )
        self.mode_frame.setStyleSheet(
            f"QFrame#AddDownloadModeFrame {{ background: {background}; border: 1px solid {border}; border-radius: 9px; }}"
        )
        mode_style = f"""
            QPushButton {{ background: transparent; color: {secondary}; border: none; border-radius: 7px; padding: 6px 18px; font-weight: 600; }}
            QPushButton:checked {{ background: {accent}; color: #ffffff; }}
        """
        self.single_mode_button.setStyleSheet(mode_style)
        self.multi_mode_button.setStyleSheet(mode_style)

        self.url_entry.setStyleSheet(
            f"QLineEdit#AddDownloadUrlEntry {{ background: {background}; color: {primary}; border: 1px solid {border}; border-radius: 9px; padding: 7px 12px; font-size: 13px; }}"
            f"QLineEdit#AddDownloadUrlEntry:focus {{ border: 1px solid {accent}; }}"
        )
        self.multi_text.setStyleSheet(
            f"QPlainTextEdit#AddDownloadMultiText {{ background: {background}; color: {primary}; border: 1px solid {border}; border-radius: 9px; padding: 8px; }}"
            f"QPlainTextEdit#AddDownloadMultiText:focus {{ border: 1px solid {accent}; }}"
        )
        paste_style = (
            f"QPushButton {{ background: {surface}; color: {primary}; border: 1px solid {border}; border-radius: 8px; padding: 6px 10px; }}"
            f"QPushButton:hover {{ background: {accent}; color: #ffffff; border-color: {accent}; }}"
        )
        self.paste_button.setStyleSheet(paste_style)
        self.multi_paste_button.setStyleSheet(paste_style)
        self.paste_button.setIcon(
            get_colored_icon("assets/icons/clipboard.svg", secondary)
        )
        self.paste_button.setIconSize(QSize(18, 18))
        self.multi_paste_button.setIcon(
            get_colored_icon("assets/icons/clipboard.svg", secondary)
        )
        self.multi_paste_button.setIconSize(QSize(16, 16))

        self.quick_group.setStyleSheet(
            f"QFrame#AddDownloadQuickGroup {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; }}"
        )
        self.quality_label.setStyleSheet(
            f"color: {primary}; font-size: 13px; font-weight: 600; background: transparent; border: none;"
        )
        combo_style = (
            f"QComboBox {{ background: {background}; color: {primary}; border: 1px solid {border}; border-radius: 7px; padding: 6px 10px; font-size: 13px; }}"
            f"QComboBox:hover, QComboBox:focus {{ border-color: {accent}; }}"
            f"QComboBox QAbstractItemView {{ background: {background}; color: {primary}; selection-background-color: {accent}; }}"
        )
        self.quality_combo.setStyleSheet(combo_style)

        self.advanced_group.setStyleSheet(
            f"QFrame#AddDownloadAdvancedGroup {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; }}"
        )
        self.advanced_toggle.setStyleSheet(
            f"QPushButton#AddDownloadAdvancedToggle {{ background: transparent; color: {primary}; border: none; border-radius: 10px; padding: 8px 12px; font-size: 12px; font-weight: 600; text-align: left; }}"
            f"QPushButton#AddDownloadAdvancedToggle:hover {{ color: {accent}; }}"
        )
        self.advanced_panel.setStyleSheet(
            f"QFrame#AddDownloadAdvancedPanel {{ background: transparent; border: none; border-top: 1px solid {border}; }}"
        )
        checkbox_style = (
            f"QCheckBox {{ color: {primary}; spacing: 8px; font-size: 12px; background: transparent; }}"
            f"QCheckBox::indicator {{ width: 16px; height: 16px; }}"
            f"QCheckBox::indicator:unchecked {{ border: 1px solid {border}; border-radius: 4px; background: {background}; }}"
            f"QCheckBox::indicator:checked {{ border: 1px solid {accent}; border-radius: 4px; background: {accent}; }}"
        )
        self.subtitles_checkbox.setStyleSheet(checkbox_style)
        self.embed_cover_checkbox.setStyleSheet(checkbox_style)
        self.embed_metadata_checkbox.setStyleSheet(checkbox_style)

        self.multi_hint.setStyleSheet(
            f"color: {secondary}; font-size: 11px; background: transparent; border: none;"
        )
        self.validation_label.setStyleSheet(
            "color: #dc2626; font-size: 11px; background: transparent; border: none;"
        )

        self.actions_frame.setStyleSheet(
            "QFrame#AddDownloadActionBar { background: transparent; border: none; }"
        )
        self.download_button.setStyleSheet(
            f"QPushButton#AddDownloadAction {{ background: {accent}; color: #ffffff; border: none; border-radius: 9px; padding: 9px 18px; font-weight: 700; font-size: 13px; }}"
            f"QPushButton#AddDownloadAction:hover {{ background: {accent}; }}"
            f"QPushButton#AddDownloadAction:disabled {{ background: {border}; color: {secondary}; }}"
        )
        self.preview_button.setStyleSheet(
            f"QPushButton#AddDownloadPreviewAction {{ background: {surface}; color: {primary}; border: 1px solid {border}; border-radius: 9px; padding: 9px 18px; font-weight: 600; font-size: 13px; }}"
            f"QPushButton#AddDownloadPreviewAction:hover {{ border-color: {accent}; }}"
            f"QPushButton#AddDownloadPreviewAction:disabled {{ color: {secondary}; }}"
        )
        self._update_advanced_toggle_icon()
        self._update_action_buttons()

    def retranslate_ui(self):
        self.single_mode_button.setText(tr("add_dialog_single_mode"))
        self.multi_mode_button.setText(tr("add_dialog_multi_mode"))
        self.url_entry.setPlaceholderText(tr("add_dialog_single_placeholder"))
        self.multi_hint.setText(tr("add_dialog_multi_hint"))
        self.paste_button.setToolTip(tr("add_dialog_paste_tooltip"))
        self.paste_button.setAccessibleName(tr("add_dialog_paste_tooltip"))
        self.multi_paste_button.setText(tr("add_dialog_paste_button"))
        self.quality_label.setText(tr("add_dialog_quality_label"))
        self.advanced_toggle.setText(tr("add_dialog_advanced_options"))
        self.subtitles_checkbox.setText(tr("adv_enable_subtitles"))
        self.embed_cover_checkbox.setText(tr("add_dialog_embed_cover_art"))
        self.embed_metadata_checkbox.setText(tr("add_dialog_embed_metadata"))
        self._populate_quality_choices(use_default_preset=False)
        self._update_advanced_toggle_icon()
        self._update_action_buttons()
