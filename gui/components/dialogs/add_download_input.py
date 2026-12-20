"""Dedicated single/multiple URL input page for the add-download dialog."""

import re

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
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.icons import get_colored_icon
from utils.locales import tr


class AddDownloadInputPage(QWidget):
    """Collect one or many URLs and optional quick-download preferences."""

    submitted = Signal(list, dict)

    def __init__(self, theme_manager=None, parent=None):
        super().__init__(parent)
        self.theme_manager = theme_manager
        self.input_mode = "single"
        self._build_ui()
        self.update_theme()
        self.retranslate_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        root.addWidget(scroll, 1)

        content = QWidget(scroll)
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(18, 16, 18, 16)
        self.content_layout.setSpacing(14)
        scroll.setWidget(content)

        self.mode_frame = QFrame(content)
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
        mode_layout.addWidget(self.single_mode_button)

        self.multi_mode_button = QPushButton(self.mode_frame)
        self.multi_mode_button.setObjectName("AddDownloadMultiMode")
        self.multi_mode_button.setCheckable(True)
        self.mode_group.addButton(self.multi_mode_button)
        self.multi_mode_button.clicked.connect(
            lambda _checked=False: self._set_input_mode("multi")
        )
        mode_layout.addWidget(self.multi_mode_button)
        self.content_layout.addWidget(
            self.mode_frame, alignment=Qt.AlignmentFlag.AlignHCenter
        )

        self.input_stack = QStackedWidget(content)
        self.input_stack.setObjectName("AddDownloadInputStack")

        single_page = QWidget(self.input_stack)
        single_layout = QHBoxLayout(single_page)
        single_layout.setContentsMargins(0, 0, 0, 0)
        single_layout.setSpacing(8)

        self.url_entry = QLineEdit(single_page)
        self.url_entry.setObjectName("AddDownloadUrlEntry")
        self.url_entry.setClearButtonEnabled(True)
        self.url_entry.setFixedHeight(42)
        self.url_entry.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        single_layout.addWidget(self.url_entry, 1)

        self.paste_button = QPushButton(single_page)
        self.paste_button.setObjectName("AddDownloadPaste")
        self.paste_button.setFixedSize(42, 42)
        self.paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_button.clicked.connect(self._paste_single)
        single_layout.addWidget(self.paste_button)
        self.input_stack.addWidget(single_page)

        multi_page = QWidget(self.input_stack)
        multi_layout = QVBoxLayout(multi_page)
        multi_layout.setContentsMargins(0, 0, 0, 0)
        multi_layout.setSpacing(8)

        self.multi_hint = QLabel(multi_page)
        self.multi_hint.setWordWrap(True)
        self.multi_hint.setObjectName("AddDownloadMultiHint")
        multi_layout.addWidget(self.multi_hint)

        self.multi_text = QPlainTextEdit(multi_page)
        self.multi_text.setObjectName("AddDownloadMultiText")
        self.multi_text.setMinimumHeight(132)
        self.multi_text.setTabChangesFocus(False)
        self.multi_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.multi_text.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        multi_layout.addWidget(self.multi_text)

        multi_paste_row = QHBoxLayout()
        multi_paste_row.addStretch()
        self.multi_paste_button = QPushButton(multi_page)
        self.multi_paste_button.setObjectName("AddDownloadMultiPaste")
        self.multi_paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.multi_paste_button.clicked.connect(self._paste_multiple)
        multi_paste_row.addWidget(self.multi_paste_button)
        multi_layout.addLayout(multi_paste_row)
        self.input_stack.addWidget(multi_page)
        self.content_layout.addWidget(self.input_stack)

        self.validation_label = QLabel(content)
        self.validation_label.setObjectName("AddDownloadValidation")
        self.validation_label.setWordWrap(True)
        self.validation_label.hide()
        self.content_layout.addWidget(self.validation_label)

        self.quick_group = QFrame(content)
        self.quick_group.setObjectName("AddDownloadQuickGroup")
        quick_layout = QVBoxLayout(self.quick_group)
        quick_layout.setContentsMargins(14, 12, 14, 12)
        quick_layout.setSpacing(10)

        self.quick_title = QLabel(self.quick_group)
        self.quick_title.setObjectName("AddDownloadQuickTitle")
        quick_layout.addWidget(self.quick_title)

        self.quick_description = QLabel(self.quick_group)
        self.quick_description.setObjectName("AddDownloadQuickDescription")
        self.quick_description.setWordWrap(True)
        quick_layout.addWidget(self.quick_description)

        self.video_row = QFrame(self.quick_group)
        self.video_row.setObjectName("AddDownloadQuickRow")
        video_layout = QVBoxLayout(self.video_row)
        video_layout.setContentsMargins(10, 8, 10, 8)
        video_layout.setSpacing(6)
        self.video_switch = QCheckBox(self.video_row)
        self.video_switch.setObjectName("AddDownloadVideoSwitch")
        self.video_switch.toggled.connect(self._on_video_toggled)
        video_layout.addWidget(self.video_switch)
        self.video_quality_combo = QComboBox(self.video_row)
        self.video_quality_combo.setObjectName("AddDownloadVideoQuality")
        self.video_quality_combo.setMinimumHeight(34)
        self.video_quality_combo.setEnabled(False)
        video_layout.addWidget(self.video_quality_combo)
        quick_layout.addWidget(self.video_row)

        self.audio_row = QFrame(self.quick_group)
        self.audio_row.setObjectName("AddDownloadQuickRow")
        audio_layout = QVBoxLayout(self.audio_row)
        audio_layout.setContentsMargins(10, 8, 10, 8)
        audio_layout.setSpacing(6)
        self.audio_switch = QCheckBox(self.audio_row)
        self.audio_switch.setObjectName("AddDownloadAudioSwitch")
        self.audio_switch.toggled.connect(self._on_audio_toggled)
        audio_layout.addWidget(self.audio_switch)
        self.audio_quality_combo = QComboBox(self.audio_row)
        self.audio_quality_combo.setObjectName("AddDownloadAudioQuality")
        self.audio_quality_combo.setMinimumHeight(34)
        self.audio_quality_combo.setEnabled(False)
        audio_layout.addWidget(self.audio_quality_combo)
        quick_layout.addWidget(self.audio_row)

        self.content_layout.addWidget(self.quick_group)
        self.content_layout.addStretch()

        action_bar = QFrame(self)
        action_bar.setObjectName("AddDownloadActionBar")
        action_layout = QHBoxLayout(action_bar)
        action_layout.setContentsMargins(18, 10, 18, 14)
        action_layout.addStretch()
        self.action_button = QPushButton(action_bar)
        self.action_button.setObjectName("AddDownloadAction")
        self.action_button.setMinimumSize(230, 42)
        self.action_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_button.clicked.connect(self.submit)
        action_layout.addWidget(self.action_button)
        action_layout.addStretch()
        root.addWidget(action_bar)

        self._populate_quality_choices()
        self._set_input_mode("single")
        self.url_entry.returnPressed.connect(self.submit)

    def _populate_quality_choices(self):
        video_value = self.video_quality_combo.currentData()
        self.video_quality_combo.clear()
        self.video_quality_combo.addItem(tr("add_dialog_best_quality"), "best")
        self.video_quality_combo.addItem(tr("add_dialog_worst_quality"), "worst")
        for height in (144, 240, 360, 480, 720, 1080):
            self.video_quality_combo.addItem(f"{height}p", height)
        if video_value is not None:
            self.video_quality_combo.setCurrentIndex(
                max(self.video_quality_combo.findData(video_value), 0)
            )

        audio_value = self.audio_quality_combo.currentData()
        self.audio_quality_combo.clear()
        self.audio_quality_combo.addItem(tr("add_dialog_best_quality"), "best")
        self.audio_quality_combo.addItem(tr("add_dialog_worst_quality"), "worst")
        if audio_value is not None:
            self.audio_quality_combo.setCurrentIndex(
                max(self.audio_quality_combo.findData(audio_value), 0)
            )

    def _set_input_mode(self, mode):
        self.input_mode = "multi" if mode == "multi" else "single"
        self.input_stack.setCurrentIndex(1 if self.input_mode == "multi" else 0)
        self.single_mode_button.setChecked(self.input_mode == "single")
        self.multi_mode_button.setChecked(self.input_mode == "multi")
        self.validation_label.hide()

    def _on_video_toggled(self, checked):
        self.video_quality_combo.setEnabled(checked)
        if checked and self.audio_switch.isChecked():
            self.audio_switch.blockSignals(True)
            self.audio_switch.setChecked(False)
            self.audio_switch.blockSignals(False)
            self.audio_quality_combo.setEnabled(False)
        self._update_action_button()

    def _on_audio_toggled(self, checked):
        self.audio_quality_combo.setEnabled(checked)
        if checked and self.video_switch.isChecked():
            self.video_switch.blockSignals(True)
            self.video_switch.setChecked(False)
            self.video_switch.blockSignals(False)
            self.video_quality_combo.setEnabled(False)
        self._update_action_button()

    def _update_action_button(self):
        if self.video_switch.isChecked():
            label = tr("add_dialog_quick_video_action")
            icon_path = "assets/icons/video.svg"
        elif self.audio_switch.isChecked():
            label = tr("add_dialog_quick_audio_action")
            icon_path = "assets/icons/music.svg"
        else:
            label = tr("add_dialog_scan_action")
            icon_path = "assets/icons/search-lens.svg"

        self.action_button.setText(label)
        self.action_button.setIcon(get_colored_icon(icon_path, "#ffffff"))
        self.action_button.setIconSize(QSize(17, 17))

    @staticmethod
    def _normalize_url(value):
        url = str(value or "").strip().strip("<>").strip()
        if not url:
            return ""
        if url.lower().startswith("dl:"):
            url = url[3:].strip()
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url.lstrip("/")
        return url

    def _collect_urls(self):
        source = self.url_entry.text() if self.input_mode == "single" else self.multi_text.toPlainText()
        urls = []
        seen = set()
        for raw_line in str(source or "").splitlines():
            url = self._normalize_url(raw_line)
            if not url or re.search(r"\s", url):
                continue
            key = url.casefold()
            if key in seen:
                continue
            seen.add(key)
            urls.append(url)
        return urls

    def current_options(self):
        if self.video_switch.isChecked():
            mode = "video"
        elif self.audio_switch.isChecked():
            mode = "audio"
        else:
            mode = "scan"
        return {
            "mode": mode,
            "input_mode": self.input_mode,
            "video_quality": self.video_quality_combo.currentData() or "best",
            "audio_quality": self.audio_quality_combo.currentData() or "best",
        }

    def submit(self):
        urls = self._collect_urls()
        if not urls:
            self.validation_label.setText(tr("add_dialog_input_error"))
            self.validation_label.show()
            return
        self.validation_label.hide()
        self.submitted.emit(urls, self.current_options())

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
        self.video_switch.blockSignals(True)
        self.audio_switch.blockSignals(True)
        self.video_switch.setChecked(False)
        self.audio_switch.setChecked(False)
        self.video_switch.blockSignals(False)
        self.audio_switch.blockSignals(False)
        self.video_quality_combo.setEnabled(False)
        self.audio_quality_combo.setEnabled(False)
        self.video_quality_combo.setCurrentIndex(0)
        self.audio_quality_combo.setCurrentIndex(0)
        self._update_action_button()
        self.validation_label.hide()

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

        self.mode_frame.setStyleSheet(
            f"QFrame#AddDownloadModeFrame {{ background: {surface}; border: 1px solid {border}; border-radius: 11px; }}"
        )
        mode_style = f"""
            QPushButton {{ background: transparent; color: {secondary}; border: none; border-radius: 8px; padding: 8px 20px; font-weight: 600; }}
            QPushButton:checked {{ background: {accent}; color: #ffffff; }}
        """
        self.single_mode_button.setStyleSheet(mode_style)
        self.multi_mode_button.setStyleSheet(mode_style)

        self.url_entry.setStyleSheet(
            f"QLineEdit#AddDownloadUrlEntry {{ background: {background}; color: {primary}; border: 1px solid {border}; border-radius: 9px; padding: 8px 12px; font-size: 13px; }}"
            f"QLineEdit#AddDownloadUrlEntry:focus {{ border: 1px solid {accent}; }}"
        )
        self.multi_text.setStyleSheet(
            f"QPlainTextEdit#AddDownloadMultiText {{ background: {background}; color: {primary}; border: 1px solid {border}; border-radius: 9px; padding: 8px; }}"
            f"QPlainTextEdit#AddDownloadMultiText:focus {{ border: 1px solid {accent}; }}"
        )
        paste_style = (
            f"QPushButton {{ background: {surface}; color: {primary}; border: 1px solid {border}; border-radius: 8px; padding: 7px 10px; }}"
            f"QPushButton:hover {{ background: {accent}; color: #ffffff; border-color: {accent}; }}"
        )
        self.paste_button.setStyleSheet(paste_style)
        self.multi_paste_button.setStyleSheet(paste_style)
        self.paste_button.setIcon(get_colored_icon("assets/icons/clipboard.svg", secondary))
        self.paste_button.setIconSize(QSize(18, 18))
        self.multi_paste_button.setIcon(get_colored_icon("assets/icons/clipboard.svg", secondary))
        self.multi_paste_button.setIconSize(QSize(16, 16))

        self.quick_group.setStyleSheet(
            f"QFrame#AddDownloadQuickGroup {{ background: {surface}; border: 1px solid {border}; border-radius: 12px; }}"
        )
        row_style = (
            f"QFrame#AddDownloadQuickRow {{ background: {background}; border: 1px solid {border}; border-radius: 9px; }}"
        )
        self.video_row.setStyleSheet(row_style)
        self.audio_row.setStyleSheet(row_style)
        self.quick_title.setStyleSheet(
            f"color: {primary}; font-size: 13px; font-weight: 700;"
        )
        self.quick_description.setStyleSheet(f"color: {secondary}; font-size: 11px;")
        self.multi_hint.setStyleSheet(f"color: {secondary}; font-size: 11px;")
        self.validation_label.setStyleSheet("color: #dc2626; font-size: 11px;")
        checkbox_style = (
            f"QCheckBox {{ color: {primary}; spacing: 8px; font-size: 12px; }}"
            f"QCheckBox::indicator {{ width: 17px; height: 17px; }}"
            f"QCheckBox::indicator:unchecked {{ border: 1px solid {border}; border-radius: 5px; background: {surface}; }}"
            f"QCheckBox::indicator:checked {{ border: 1px solid {accent}; border-radius: 5px; background: {accent}; }}"
        )
        self.video_switch.setStyleSheet(checkbox_style)
        self.audio_switch.setStyleSheet(checkbox_style)
        combo_style = (
            f"QComboBox {{ background: {surface}; color: {primary}; border: 1px solid {border}; border-radius: 7px; padding: 6px 9px; }}"
            f"QComboBox:hover, QComboBox:focus {{ border-color: {accent}; }}"
            f"QComboBox QAbstractItemView {{ background: {background}; color: {primary}; selection-background-color: {accent}; }}"
        )
        self.video_quality_combo.setStyleSheet(combo_style)
        self.audio_quality_combo.setStyleSheet(combo_style)
        self.action_button.setStyleSheet(
            f"QPushButton#AddDownloadAction {{ background: {accent}; color: #ffffff; border: none; border-radius: 10px; padding: 9px 22px; font-weight: 700; }}"
            f"QPushButton#AddDownloadAction:hover {{ background: {accent}; }}"
            f"QPushButton#AddDownloadAction:pressed {{ background: {accent}; }}"
        )
        self._update_action_button()

    def retranslate_ui(self):
        self.single_mode_button.setText(tr("add_dialog_single_mode"))
        self.multi_mode_button.setText(tr("add_dialog_multi_mode"))
        self.url_entry.setPlaceholderText(tr("add_dialog_single_placeholder"))
        self.multi_hint.setText(tr("add_dialog_multi_hint"))
        self.paste_button.setToolTip(tr("add_dialog_paste_tooltip"))
        self.paste_button.setAccessibleName(tr("add_dialog_paste_tooltip"))
        self.multi_paste_button.setText(tr("add_dialog_paste_button"))
        self.quick_title.setText(tr("add_dialog_quick_title"))
        self.quick_description.setText(tr("add_dialog_quick_description"))
        self.video_switch.setText(tr("add_dialog_quick_video"))
        self.audio_switch.setText(tr("add_dialog_quick_audio"))
        self._populate_quality_choices()
        self._update_action_button()
