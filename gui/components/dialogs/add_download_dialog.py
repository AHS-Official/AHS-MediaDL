"""Standalone workflow for inspecting URLs and preparing media downloads."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStyle,
    QVBoxLayout,
)

from gui.components.dialogs.add_download_input import AddDownloadInputPage
from gui.components.dialogs.advanced_download_dialogs import (
    FormatOptionsDialog,
    PlaylistOptionsDialog,
)
from gui.controllers.inspection_workflow_controller import InspectionWorkflowController
from gui.icons import get_colored_icon
from utils.locales import tr
from utils.media_urls import (
    get_youtube_video_playlist_ids,
    youtube_playlist_url,
    youtube_video_url,
)


class AddDownloadDialog(QDialog):
    """Collect URLs, inspect them inline, and hand options to the download flow."""

    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self.theme_manager = getattr(main_window, "theme_manager", None)
        self._inspection_target = None
        self._quick_options = None
        self._pending_options = {}
        self._last_thumbnail_data = b""
        self._active_options_dialog = None
        self._preview_page = None
        self._preview_target = None
        self._preview_is_playlist = False

        self.inspection_workflow_controller = InspectionWorkflowController(
            main_window.settings_manager,
            inspect_result_callback=self._on_inspect_success,
            inspect_playlist_callback=self._on_playlist_success,
            inspect_error_callback=self._on_inspect_error,
            inspect_thumbnail_callback=self._on_inspect_thumbnail_loaded,
        )

        self.setObjectName("AddDownloadDialog")
        self.setWindowTitle(tr("add_new_download"))
        self.setModal(True)
        self._drag_offset = None
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self._apply_responsive_size()
        self.setLayoutDirection(QApplication.layoutDirection())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(8)

        self.header = QFrame(self)
        self.header.setObjectName("AddDownloadHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(4, 2, 2, 8)
        header_layout.setSpacing(10)

        self.back_button = QPushButton(self.header)
        self.back_button.setObjectName("AddDownloadBack")
        self.back_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowBack)
        )
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setFixedSize(32, 32)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip(tr("btn_back"))
        self.back_button.clicked.connect(
            lambda _checked=False: self.show_input_page()
        )
        self.back_button.hide()
        header_layout.addWidget(self.back_button)

        self.icon_well = QFrame(self.header)
        self.icon_well.setObjectName("AddDownloadIconWell")
        self.icon_well.setFixedSize(40, 40)
        icon_layout = QVBoxLayout(self.icon_well)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        self.icon_label = QLabel(self.icon_well)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.icon_well)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(2)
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
        self.close_button.setIconSize(QSize(16, 16))
        self.close_button.setFixedSize(32, 32)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip(tr("btn_cancel"))
        self.close_button.clicked.connect(self.reject)
        header_layout.addWidget(self.close_button)
        layout.addWidget(self.header)

        self.content_stack = QStackedWidget(self)
        self.content_stack.setObjectName("AddDownloadContentStack")

        self.input_page = AddDownloadInputPage(
            self.theme_manager,
            self.content_stack,
            settings_manager=main_window.settings_manager,
        )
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

    def _apply_responsive_size(self):
        """Choose a balanced vertical proportion clamped to the available screen."""
        target_width = 620
        target_height = 600
        min_width = 550
        min_height = 580

        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            geometry = screen.availableGeometry()
            if geometry.width() > 0 and geometry.height() > 0:
                target_width = min(target_width, max(min_width, geometry.width() - 40))
                target_height = min(
                    target_height, max(min_height, geometry.height() - 60)
                )
                min_width = min(min_width, geometry.width())
                min_height = min(min_height, geometry.height())

        self.setMinimumSize(min_width, min_height)
        self.resize(target_width, target_height)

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
        self.header.setVisible(True)
        self.icon_well.setVisible(True)
        self.subtitle_label.setVisible(True)

    @staticmethod
    def _prepare_single_url(url, parent):
        """Resolve a YouTube video-plus-playlist URL before passing it to yt-dlp."""
        url = str(url or "").strip()
        video_id, playlist_id = get_youtube_video_playlist_ids(url)
        if video_id and playlist_id:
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
                return youtube_video_url(url)
            if box.clickedButton() == playlist_button:
                return youtube_playlist_url(url)
            return None
        return url

    def _clear_preview_page(self):
        if self._preview_page is not None:
            self.content_stack.removeWidget(self._preview_page)
            self._preview_page.deleteLater()
            self._preview_page = None
        self._preview_target = None
        self._preview_is_playlist = False
        self._active_options_dialog = None

    def _show_preview_page(self, page, *, target, is_playlist):
        if self._preview_page is not None and self._preview_page is not page:
            self.content_stack.removeWidget(self._preview_page)
            self._preview_page.deleteLater()

        self._preview_page = page
        self._preview_target = target
        self._preview_is_playlist = bool(is_playlist)
        self._active_options_dialog = page

        if self.content_stack.indexOf(page) < 0:
            self.content_stack.addWidget(page)
        self.content_stack.setCurrentWidget(page)
        self.back_button.show()
        self._set_header_state("results")
        self.input_page.set_busy(False)

        if self.height() < 640:
            screen = self.screen() or QApplication.primaryScreen()
            max_h = screen.availableGeometry().height() - 60 if screen else 680
            self.resize(self.width(), min(680, max_h))

    def _default_output_directory(self, is_audio=False):
        import os

        manager = self.main_window.settings_manager
        if is_audio and manager.get("separate_audio_dir", False):
            audio_dir = manager.get("audio_dir", "")
            if audio_dir:
                return audio_dir
        path_type = manager.get("download_path_type", "downloads")
        custom_path = manager.get("custom_path", "")
        if path_type == "downloads":
            return os.path.join(os.path.expanduser("~"), "Downloads")
        if path_type == "custom" and custom_path:
            return custom_path
        return (
            getattr(self.main_window, "last_save_dir", "")
            or os.path.join(os.path.expanduser("~"), "Downloads")
        )

    def _enqueue_quick_downloads(self, targets, options):
        """Immediately queue one or more URLs and close the dialog without blocking."""
        import os

        manager = self.main_window.settings_manager
        mode = options.get("mode", "video")
        is_audio = mode == "audio"
        quality = options.get("video_quality")

        if is_audio:
            extension = manager.get("audio_container", "mp3")
            format_code = "audio:bestaudio:m4a:128"
            media_type = "audio"
        else:
            extension = manager.get("video_container", "mp4")
            if isinstance(quality, int) and quality > 0:
                format_code = (
                    f"bestvideo[height<={quality}]+bestaudio/"
                    f"best[height<={quality}]/best"
                )
            else:
                format_code = "bestvideo+bestaudio/best"
            media_type = "video"

        directory = self._default_output_directory(is_audio=is_audio)
        os.makedirs(directory, exist_ok=True)

        download_options = {
            "video_container": manager.get("video_container", "mp4"),
            "audio_format": manager.get("audio_container", "mp3"),
            "embed_subtitles": bool(manager.get("embed_subtitles", False)),
            "autoplay_subtitles": bool(manager.get("autoplay_subtitles", False)),
            "external_subtitle_format": manager.get("external_sub_format", "srt"),
            "audio_subtitle_format": manager.get("audio_sub_format", "lrc"),
            "embed_audio_lyrics": bool(manager.get("embed_audio_sub", True)),
            "embed_metadata": bool(options.get("embed_metadata", True)),
            "embed_thumbnail": bool(options.get("embed_thumbnail", True)),
            "subtitle_format": "srt",
            "resolve_metadata_in_queue": True,
        }
        want_subtitles = bool(options.get("download_subtitles", False))
        if want_subtitles:
            download_options["playlist_subtitle_policy"] = {
                "enabled": True,
                "primary_language": manager.get("primary_sub_lang", "ar"),
                "secondary_language": manager.get("secondary_sub_lang", "en"),
                "download_both": False,
                "allow_any_language": bool(
                    manager.get("download_any_sub_fallback", False)
                ),
            }

        jobs = []
        reserved_paths = set()
        for index, raw_url in enumerate(targets, start=1):
            url = str(raw_url or "").strip()
            if not url:
                continue
            placeholder_name = f"download_{index}"
            candidate = os.path.join(directory, f"{placeholder_name}.{extension}")
            counter = 1
            while os.path.exists(candidate) or candidate in reserved_paths:
                candidate = os.path.join(
                    directory, f"{placeholder_name}_{counter}.{extension}"
                )
                counter += 1
            reserved_paths.add(candidate)
            jobs.append(
                {
                    "url": url,
                    "title": url,
                    "format_code": format_code,
                    "save_path": candidate,
                    "media_type": media_type,
                    "duration": "00:00",
                    "thumbnail_url": None,
                    "download_options": dict(download_options),
                    "is_playlist_sub": want_subtitles,
                }
            )

        if jobs:
            self._queue_jobs(jobs)

    def _on_submit(self, urls, options):
        if not urls:
            return

        self.inspection_workflow_controller.cancel_active_workers()
        options = dict(options or {})
        self._pending_options = options

        intent = options.get("intent")
        is_preview = intent == "preview" or options.get("mode") == "scan"
        if is_preview:
            self._quick_options = None
        else:
            self._quick_options = (
                dict(options) if options.get("mode") in ("video", "audio") else None
            )

        use_multi = options.get("input_mode") == "multi" or len(urls) > 1
        if use_multi:
            target = list(urls)
        else:
            target = self._prepare_single_url(urls[0], self)
            if target is None:
                self._quick_options = None
                self.input_page.set_busy(False)
                return

        if not is_preview:
            targets = target if isinstance(target, list) else [target]
            self._enqueue_quick_downloads(targets, options)
            return

        if (
            is_preview
            and self._preview_page is not None
            and self._preview_target == target
        ):
            self._preview_page.apply_initial_download_options(options)
            self._show_preview_page(
                self._preview_page,
                target=target,
                is_playlist=self._preview_is_playlist,
            )
            return

        self._last_thumbnail_data = b""
        self._inspection_target = target
        self.input_page.set_busy(True)
        self.status_label.setText(tr("searching"))
        self.content_stack.setCurrentWidget(self.status_page)
        self.back_button.show()
        self._set_header_state("loading")

        worker = self.inspection_workflow_controller.start_inspection(target)
        if worker is None:
            self.show_input_page(clear_input=False)

    def _on_inspect_success(
        self, title, duration, image_data, _format_list, subtitles=None, extra_info=None
    ):
        self._last_thumbnail_data = image_data or self._last_thumbnail_data
        QTimer.singleShot(
            0,
            lambda: self._open_single_options(
                title,
                duration,
                image_data,
                subtitles or {},
                extra_info or {},
            ),
        )

    def _open_single_options(self, title, duration, image_data, subtitles, extra_info):
        thumbnail_data = image_data or self._last_thumbnail_data
        panel = FormatOptionsDialog(
            self.main_window,
            self._inspection_target,
            title,
            duration,
            thumbnail_data,
            extra_info.get("format_options", []),
            subtitles,
            extra_info,
            parent=self.content_stack,
            embedded=True,
        )
        panel.apply_initial_download_options(self._pending_options)

        if self._quick_options:
            if not self._apply_quick_single_options(panel):
                panel.deleteLater()
                self._active_options_dialog = None
                QMessageBox.warning(
                    self,
                    tr("warning"),
                    tr("add_dialog_quick_format_unavailable"),
                )
                self.show_input_page(clear_input=False)
                return

            panel._submit()
            payload = panel.download_payload
            panel.deleteLater()
            self._active_options_dialog = None
            if payload:
                pixmap = self._pixmap_from_data(thumbnail_data)
                self._queue_jobs([payload], pixmap)
            else:
                self.show_input_page(clear_input=False)
            return

        panel.accepted.connect(
            lambda current=panel, thumb=thumbnail_data: self._on_single_preview_accepted(
                current, thumb
            )
        )
        panel.rejected.connect(lambda: self.show_input_page(clear_input=False))
        self._show_preview_page(
            panel,
            target=self._inspection_target,
            is_playlist=False,
        )

    def _on_single_preview_accepted(self, panel, thumbnail_data):
        if panel.download_payload:
            pixmap = self._pixmap_from_data(thumbnail_data or self._last_thumbnail_data)
            self._queue_jobs([panel.download_payload], pixmap)
        else:
            self.show_input_page(clear_input=False)

    def _apply_quick_single_options(self, dialog):
        options = self._quick_options or {}
        mode = options.get("mode")
        quality = options.get(
            "audio_quality" if mode == "audio" else "video_quality", "best"
        )

        if mode == "video":
            candidates = [
                item
                for item in dialog.format_options
                if item.get("has_video")
                and not item.get("has_audio")
                and item.get("format_id")
            ]
            if quality in ("best", None):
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
                    if eligible:
                        selected = max(eligible)[1]
                    elif heights:
                        selected = min(heights)[1]
                    else:
                        selected = "bestvideo"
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
        panel = PlaylistOptionsDialog(
            self.main_window,
            self._inspection_target,
            title,
            thumbnail_data,
            entries,
            parent=self.content_stack,
            embedded=True,
        )
        panel.apply_initial_download_options(self._pending_options)

        if self._quick_options:
            panel.apply_quick_options(self._quick_options)
            panel._submit()
            payload = panel.download_payload
            is_multi = panel.is_multi_url
            panel.deleteLater()
            self._active_options_dialog = None
            if payload:
                pixmap = self._pixmap_from_data(thumbnail_data)
                self._queue_jobs(
                    payload.get("jobs", []),
                    pixmap,
                    is_playlist=not is_multi,
                )
            else:
                self.show_input_page(clear_input=False)
            return

        panel.accepted.connect(
            lambda current=panel, thumb=thumbnail_data: self._on_playlist_preview_accepted(
                current, thumb
            )
        )
        panel.rejected.connect(lambda: self.show_input_page(clear_input=False))
        self._show_preview_page(
            panel,
            target=self._inspection_target,
            is_playlist=True,
        )

    def _on_playlist_preview_accepted(self, panel, thumbnail_data):
        if panel.download_payload:
            pixmap = self._pixmap_from_data(thumbnail_data or self._last_thumbnail_data)
            self._queue_jobs(
                panel.download_payload.get("jobs", []),
                pixmap,
                is_playlist=not panel.is_multi_url,
            )
        else:
            self.show_input_page(clear_input=False)

    def _on_inspect_error(self, error):
        self.input_page.set_busy(False)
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
        self._clear_preview_page()
        self.accept()

    def show_input_page(self, *, clear_input=False):
        self.inspection_workflow_controller.cancel_active_workers()
        self._quick_options = None
        self._inspection_target = None
        self._active_options_dialog = None
        self.input_page.set_busy(False)
        if clear_input:
            self._clear_preview_page()
            self._pending_options = {}
            self._last_thumbnail_data = b""
            self.input_page.reset_inputs()
        self.content_stack.setCurrentWidget(self.input_page)
        self.back_button.hide()
        self._set_header_state("input")
        self.input_page.url_entry.setFocus()

    def prepare_for_show(self, initial_url=""):
        self.show_input_page(clear_input=True)
        self._apply_responsive_size()
        if initial_url:
            self.input_page.set_initial_url(initial_url)

    def submit_initial_url(self):
        self._on_submit(
            self.input_page._collect_urls(),
            self.input_page.current_options(intent="preview"),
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

        bg_color = "#0f172a" if is_dark else "#f8fafc"
        self.setStyleSheet(
            f"QDialog#AddDownloadDialog {{ background-color: {bg_color}; border: 1px solid {border_color}; }}"
        )
        self.header.setStyleSheet(
            f"QFrame#AddDownloadHeader {{ background: transparent; border: none; border-bottom: 1px solid {border_color}; }}"
        )
        self.icon_well.setStyleSheet(
            f"QFrame#AddDownloadIconWell {{ background-color: {hover}; border: none; border-radius: 10px; }}"
        )
        self.icon_label.setPixmap(
            get_colored_icon("assets/icons/plus.svg", accent).pixmap(QSize(20, 20))
        )
        self.close_button.setIcon(
            get_colored_icon("assets/icons/cancel.svg", subtitle_color)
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

    def mousePressEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.header.geometry().contains(event.position().toPoint())
        ):
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def reject(self):
        self.inspection_workflow_controller.cancel_active_workers()
        super().reject()

    def closeEvent(self, event):
        self.inspection_workflow_controller.cancel_active_workers()
        super().closeEvent(event)
