"""Standalone add-download workflow; no legacy SearchPage widget is hosted here."""

import re

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStyle,
    QVBoxLayout,
    QHBoxLayout,
)

from gui.components.dialogs.add_download_input import AddDownloadInputPage
from gui.components.dialogs.advanced_download_dialogs import (
    FormatOptionsDialog,
    PlaylistOptionsDialog,
)
from gui.controllers.search_workflow_controller import SearchWorkflowController
from gui.icons import get_colored_icon
from utils.locales import tr


class AddDownloadDialog(QDialog):
    """Collect URLs, inspect them, and hand options to the existing download flow."""

    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self.theme_manager = getattr(main_window, "theme_manager", None)
        self._inspection_generation = 0
        self._inspection_target = None
        self._quick_options = None
        self._last_thumbnail_data = b""
        self._active_options_dialog = None

        self.search_workflow_controller = SearchWorkflowController(
            main_window.settings_manager,
            inspect_result_callback=self._on_inspect_success,
            inspect_playlist_callback=self._on_playlist_success,
            inspect_error_callback=self._on_inspect_error,
            inspect_thumbnail_callback=self._on_inspect_thumbnail_loaded,
            search_results_controller=None,
        )

        self.setObjectName("AddDownloadDialog")
        self.setWindowTitle(tr("add_new_download"))
        self.setModal(True)
        self.resize(940, 700)
        self.setMinimumSize(760, 560)
        self.setLayoutDirection(QApplication.layoutDirection())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 16)
        layout.setSpacing(8)

        self.header = QFrame(self)
        self.header.setObjectName("AddDownloadHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(2, 0, 2, 12)
        header_layout.setSpacing(10)

        self.back_button = QPushButton(self.header)
        self.back_button.setObjectName("AddDownloadBack")
        self.back_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowBack)
        )
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setFixedSize(34, 34)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip(tr("btn_back"))
        self.back_button.clicked.connect(
            lambda _checked=False: self.show_input_page()
        )
        self.back_button.hide()
        header_layout.addWidget(self.back_button)

        self.icon_well = QFrame(self.header)
        self.icon_well.setObjectName("AddDownloadIconWell")
        self.icon_well.setFixedSize(42, 42)
        icon_layout = QVBoxLayout(self.icon_well)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        self.icon_label = QLabel(self.icon_well)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.icon_well)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(3)
        self.title_label = QLabel(tr("add_new_download"), self.header)
        self.title_label.setObjectName("AddDownloadTitle")
        title_layout.addWidget(self.title_label)
        self.subtitle_label = QLabel(tr("add_download_dialog_subtitle"), self.header)
        self.subtitle_label.setObjectName("AddDownloadSubtitle")
        self.subtitle_label.setWordWrap(True)
        title_layout.addWidget(self.subtitle_label)
        header_layout.addLayout(title_layout, 1)

        self.close_button = QPushButton(self.header)
        self.close_button.setObjectName("AddDownloadClose")
        self.close_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarCloseButton)
        )
        self.close_button.setIconSize(QSize(16, 16))
        self.close_button.setFixedSize(34, 34)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip(tr("btn_cancel"))
        self.close_button.clicked.connect(self.reject)
        header_layout.addWidget(self.close_button)
        layout.addWidget(self.header)

        self.content_stack = QStackedWidget(self)
        self.content_stack.setObjectName("AddDownloadContentStack")

        self.input_page = AddDownloadInputPage(self.theme_manager, self.content_stack)
        self.content_stack.addWidget(self.input_page)

        self.status_page = QFrame(self.content_stack)
        self.status_page.setObjectName("AddDownloadStatusPage")
        status_layout = QVBoxLayout(self.status_page)
        status_layout.addStretch()
        self.status_label = QLabel(tr("searching"), self.status_page)
        self.status_label.setObjectName("AddDownloadStatusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)
        status_layout.addStretch()
        self.content_stack.addWidget(self.status_page)

        layout.addWidget(self.content_stack, 1)
        self.input_page.submitted.connect(self._on_submit)

        self.update_theme()
        self.retranslate_ui()

    def _set_header_state(self, state):
        states = {
            "loading": ("add_dialog_inspecting_title", "add_dialog_inspecting_subtitle"),
            "results": ("add_dialog_results_title", "add_dialog_results_subtitle"),
            "input": ("add_new_download", "add_download_dialog_subtitle"),
        }
        self._header_state = state if state in states else "input"
        title_key, subtitle_key = states[self._header_state]
        self.title_label.setText(tr(title_key))
        self.subtitle_label.setText(tr(subtitle_key))
        self.setWindowTitle(tr(title_key))

    @staticmethod
    def _prepare_single_url(url, parent):
        """Normalize the single-video/playlist choice before handing it to yt-dlp."""
        url = str(url or "").strip()
        if "watch?v=" in url and "list=" in url:
            box = QMessageBox(parent)
            box.setWindowTitle(tr("playlist_detected_title"))
            box.setText(tr("playlist_detected_msg"))
            playlist_button = box.addButton(
                tr("btn_all_playlist"), QMessageBox.ButtonRole.ActionRole
            )
            video_button = box.addButton(
                tr("btn_just_video"), QMessageBox.ButtonRole.ActionRole
            )
            box.addButton(tr("msg_cancel"), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() == video_button:
                url = re.sub(r"&list=[^&]+", "", url).split("&")[0]
            elif box.clickedButton() == playlist_button:
                match = re.search(r"list=([^&]+)", url)
                if match and match.group(1).startswith(("PL", "OL", "UL", "UU")):
                    url = f"https://www.youtube.com/playlist?list={match.group(1)}"
            else:
                return None
        elif "youtu.be" in url or "shorts" in url:
            url = url.split("?")[0]
        elif "watch?v=" in url:
            url = url.split("&")[0]
        return url

    def _on_submit(self, urls, options):
        if not urls:
            return

        self._inspection_generation += 1
        self._quick_options = (
            dict(options) if options.get("mode") in ("video", "audio") else None
        )
        self._last_thumbnail_data = b""
        use_multi = options.get("input_mode") == "multi" or len(urls) > 1

        if use_multi:
            target = list(urls)
        else:
            target = self._prepare_single_url(urls[0], self)
            if target is None:
                return

        self._inspection_target = target
        self.status_label.setText(tr("searching"))
        self.content_stack.setCurrentWidget(self.status_page)
        self.back_button.show()
        self._set_header_state("loading")

        worker = self.search_workflow_controller.start_inspection(target)
        if worker is None:
            self.show_input_page(clear_input=False)

    def _on_inspect_success(
        self, title, duration, image_data, format_list, subtitles=None, extra_info=None
    ):
        self._last_thumbnail_data = image_data or self._last_thumbnail_data
        QTimer.singleShot(
            0,
            lambda: self._open_single_options(
                title,
                duration,
                image_data,
                format_list,
                subtitles or {},
                extra_info or {},
            ),
        )

    def _open_single_options(
        self, title, duration, image_data, format_list, subtitles, extra_info
    ):
        thumbnail_data = image_data or self._last_thumbnail_data
        dialog = FormatOptionsDialog(
            self.main_window,
            self._inspection_target,
            title,
            duration,
            thumbnail_data,
            extra_info.get("format_options", []),
            subtitles,
            extra_info,
            parent=self,
        )
        self._active_options_dialog = dialog
        self._set_header_state("results")

        if self._quick_options and not self._apply_quick_single_options(dialog):
            self._active_options_dialog = None
            QMessageBox.warning(
                self,
                tr("warning"),
                tr("add_dialog_quick_format_unavailable"),
            )
            self.show_input_page(clear_input=False)
            return

        if self._quick_options:
            QTimer.singleShot(0, dialog._submit)

        try:
            result = dialog.exec()
        finally:
            self._active_options_dialog = None

        if result == QDialog.DialogCode.Accepted and dialog.download_payload:
            pixmap = self._pixmap_from_data(thumbnail_data)
            self._queue_jobs([dialog.download_payload], pixmap)
        else:
            self.show_input_page(clear_input=False)

    def _apply_quick_single_options(self, dialog):
        options = self._quick_options or {}
        mode = options.get("mode")
        quality = options.get("audio_quality" if mode == "audio" else "video_quality", "best")

        if mode == "video":
            candidates = [
                item
                for item in dialog.format_options
                if item.get("has_video")
                and not item.get("has_audio")
                and item.get("format_id")
            ]
            if quality == "best":
                selected = "bestvideo"
            else:
                heights = []
                for item in candidates:
                    try:
                        height = int(item.get("height") or 0)
                    except (TypeError, ValueError):
                        continue
                    if height:
                        heights.append((height, str(item["format_id"])))
                if quality == "worst":
                    selected = min(heights, default=(0, ""))[1]
                elif isinstance(quality, int):
                    eligible = [item for item in heights if item[0] <= quality]
                    selected = max(eligible, default=(0, ""))[1]
                else:
                    selected = "bestvideo"
                if not selected:
                    return False
            video_index = dialog.video_combo.findData(selected)
            audio_index = dialog.audio_combo.findData("bestaudio")
            if video_index < 0 or audio_index < 0:
                return False
            dialog.video_combo.setCurrentIndex(video_index)
            dialog.audio_combo.setCurrentIndex(audio_index)
            return True

        if mode == "audio":
            candidates = [
                item
                for item in dialog.format_options
                if item.get("has_audio")
                and not item.get("has_video")
                and item.get("format_id")
            ]
            if quality == "best":
                selected = "bestaudio"
            else:
                bitrates = []
                for item in candidates:
                    try:
                        bitrate = float(item.get("abr") or item.get("tbr") or 0)
                    except (TypeError, ValueError):
                        continue
                    if bitrate:
                        bitrates.append((bitrate, str(item["format_id"])))
                if bitrates:
                    selected = (
                        min(bitrates, default=(0, ""))[1]
                        if quality == "worst"
                        else max(bitrates, default=(0, ""))[1]
                    )
                else:
                    selected = ""
                if not selected:
                    return False
            video_index = dialog.video_combo.findData("none")
            audio_index = dialog.audio_combo.findData(selected)
            if video_index < 0 or audio_index < 0:
                return False
            dialog.video_combo.setCurrentIndex(video_index)
            dialog.audio_combo.setCurrentIndex(audio_index)
            return True
        return True

    def _on_playlist_success(self, title, image_data, entries):
        if len(entries) >= 200:
            reply = QMessageBox.warning(
                self,
                tr("warning"),
                tr("playlist_large_warning").format(count=len(entries)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.No:
                self.show_input_page(clear_input=False)
                return

        QTimer.singleShot(
            0,
            lambda: self._open_playlist_options(title, image_data, entries),
        )

    def _open_playlist_options(self, title, image_data, entries):
        thumbnail_data = image_data or self._last_thumbnail_data
        dialog = PlaylistOptionsDialog(
            self.main_window,
            self._inspection_target,
            title,
            thumbnail_data,
            entries,
            parent=self,
        )
        self._active_options_dialog = dialog
        self._set_header_state("results")

        if self._quick_options:
            dialog.apply_quick_options(self._quick_options)
            QTimer.singleShot(0, dialog._submit)

        try:
            result = dialog.exec()
        finally:
            self._active_options_dialog = None

        if result == QDialog.DialogCode.Accepted and dialog.download_payload:
            pixmap = self._pixmap_from_data(thumbnail_data)
            self._queue_jobs(
                dialog.download_payload.get("jobs", []),
                pixmap,
                is_playlist=not dialog.is_multi_url,
            )
        else:
            self.show_input_page(clear_input=False)

    def _on_inspect_error(self, error):
        QMessageBox.warning(self, tr("warning"), str(error))
        self.show_input_page(clear_input=False)

    def _on_inspect_thumbnail_loaded(self, data):
        if not data:
            return
        self._last_thumbnail_data = data
        active_dialog = self._active_options_dialog
        if active_dialog is None or not hasattr(active_dialog, "thumbnail_label"):
            return
        pixmap = self._pixmap_from_data(data)
        if not pixmap.isNull():
            active_dialog.thumbnail_label.setPixmap(
                pixmap.scaled(
                    144,
                    81,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    @staticmethod
    def _pixmap_from_data(data):
        pixmap = QPixmap()
        if data:
            pixmap.loadFromData(data)
        return pixmap

    def _queue_jobs(self, jobs, thumbnail_pixmap=None, is_playlist=False):
        if not jobs:
            self.show_input_page(clear_input=False)
            return

        for job in jobs:
            self.main_window.download_controller.create_download_card(
                url=job["url"],
                title=job["title"],
                format_code=job["format_code"],
                save_path=job["save_path"],
                sub_lang=None,
                is_playlist_sub=job.get("is_playlist_sub", is_playlist),
                media_type=job["media_type"],
                duration=job["duration"],
                thumbnail_pixmap=(
                    thumbnail_pixmap
                    if thumbnail_pixmap is not None and not thumbnail_pixmap.isNull()
                    else None
                ),
                thumbnail_url=job.get("thumbnail_url"),
                download_options=job.get("download_options"),
            )

        self.main_window.page_downloads.check_empty_state()
        self.main_window.download_manager.process_queue()
        self.accept()

    def show_input_page(self, *, clear_input=False):
        self._inspection_generation += 1
        self.search_workflow_controller.cancel_active_workers()
        self._active_options_dialog = None
        self._quick_options = None
        self._inspection_target = None
        self.content_stack.setCurrentWidget(self.input_page)
        self.back_button.hide()
        self._set_header_state("input")
        if clear_input:
            self.input_page.reset_inputs()
        self.input_page.url_entry.setFocus()

    def prepare_for_show(self, initial_url=""):
        self.show_input_page(clear_input=True)
        if initial_url:
            self.input_page.set_initial_url(initial_url)

    def submit_initial_url(self):
        self._on_submit(
            self.input_page._collect_urls(),
            self.input_page.current_options(),
        )

    def accept_download(self):
        self.accept()

    def _accent_color(self):
        if self.theme_manager is not None:
            return self.theme_manager.get_accent_hex()
        return "#3b82f6"

    def update_theme(self):
        manager = self.theme_manager
        is_dark = manager.is_dark() if manager is not None else True
        accent = self._accent_color()
        rgb = tuple(int(accent[index:index + 2], 16) for index in (1, 3, 5))
        title_color = "#f8fafc" if is_dark else "#0f172a"
        subtitle_color = "#94a3b8" if is_dark else "#64748b"
        border_color = "#334155" if is_dark else "#e2e8f0"
        hover = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.14)"

        self.header.setStyleSheet(
            f"QFrame#AddDownloadHeader {{ background: transparent; border: none; border-bottom: 1px solid {border_color}; }}"
        )
        self.icon_well.setStyleSheet(
            f"QFrame#AddDownloadIconWell {{ background-color: {hover}; border: none; border-radius: 10px; }}"
        )
        self.icon_label.setPixmap(
            get_colored_icon("assets/icons/plus.svg", accent).pixmap(QSize(21, 21))
        )
        self.title_label.setStyleSheet(
            f"color: {title_color}; background: transparent; font-size: 16px; font-weight: 700;"
        )
        self.subtitle_label.setStyleSheet(
            f"color: {subtitle_color}; background: transparent; font-size: 11px;"
        )
        self.status_label.setStyleSheet(
            f"color: {subtitle_color}; font-size: 13px; padding: 24px;"
        )
        button_style = f"""
            QPushButton#AddDownloadClose, QPushButton#AddDownloadBack {{
                background: transparent; border: 1px solid transparent;
                border-radius: 8px; padding: 0;
            }}
            QPushButton#AddDownloadClose:hover, QPushButton#AddDownloadBack:hover {{
                background-color: {hover}; border-color: {accent};
            }}
        """
        self.close_button.setStyleSheet(button_style)
        self.back_button.setStyleSheet(button_style)
        self.input_page.update_theme()

    def retranslate_ui(self):
        self.setLayoutDirection(QApplication.layoutDirection())
        self._set_header_state(getattr(self, "_header_state", "input"))
        self.back_button.setToolTip(tr("btn_back"))
        self.close_button.setToolTip(tr("btn_cancel"))
        if self.content_stack.currentWidget() is self.status_page:
            self.status_label.setText(tr("searching"))
        self.input_page.retranslate_ui()

    def reject(self):
        self.search_workflow_controller.cancel_active_workers()
        super().reject()

    def closeEvent(self, event):
        self._inspection_generation += 1
        self.search_workflow_controller.cancel_active_workers()
        super().closeEvent(event)
