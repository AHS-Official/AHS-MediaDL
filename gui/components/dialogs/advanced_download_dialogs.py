"""Advanced, per-download format and playlist option dialogs."""

import os

from PySide6.QtCore import QSize, Qt, QThreadPool
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from utils.formatting import clean_and_shorten_title, format_bytes
from utils.locales import tr
from utils.subtitles import (
    build_subtitle_catalog,
    get_full_language_name,
    resolve_best_subtitle,
    resolve_preferred_subtitle_tracks,
)


class _OptionsDialog(QDialog):
    """Shared themed shell used by the single-video and playlist dialogs."""

    def __init__(self, main_app, title, image_data=b"", parent=None, *, embedded=False):
        super().__init__(parent)
        self.main_app = main_app
        self.embedded = bool(embedded)
        self.media_title = title or tr("unknown_title")
        if self.embedded:
            self.setModal(False)
            self.setWindowFlags(Qt.WindowType.Widget)
            self.setMinimumSize(0, 0)
        else:
            self.setModal(True)
            self.setWindowFlags(
                self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint
            )
            self.setMinimumSize(720, 560)
            self.resize(780, 680)
        self.setLayoutDirection(main_app.layoutDirection())
        self.setWindowTitle(self.media_title)
        self._apply_theme()

        root = QVBoxLayout(self)
        if self.embedded:
            root.setContentsMargins(6, 6, 6, 6)
            root.setSpacing(10)
        else:
            root.setContentsMargins(22, 18, 22, 18)
            root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(14)
        self.thumbnail_label = QLabel(self)
        self.thumbnail_label.setFixedSize(144, 81)
        self.thumbnail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumbnail_label.setStyleSheet("border-radius: 8px;")
        pixmap = QPixmap()
        if image_data:
            pixmap.loadFromData(image_data)
        if not pixmap.isNull():
            self.thumbnail_label.setPixmap(
                pixmap.scaled(
                    144,
                    81,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        header.addWidget(self.thumbnail_label)

        title_column = QVBoxLayout()
        title_column.setSpacing(5)
        self.title_label = QLabel(self.media_title)
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.subtitle_label = QLabel("")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setObjectName("OptionsDialogSubtitle")
        title_column.addWidget(self.title_label)
        title_column.addWidget(self.subtitle_label)
        title_column.addStretch()
        header.addLayout(title_column, 1)
        root.addLayout(header)

        self.tabs = QTabWidget(self)
        root.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        footer.addStretch()
        self.cancel_button = QPushButton(
            tr("btn_back") if self.embedded else tr("btn_cancel"), self
        )
        self.start_button = QPushButton(
            tr("add_dialog_download_action") if self.embedded else tr("start_download"),
            self,
        )
        self.start_button.setObjectName("PrimaryAction")
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.start_button)
        root.addLayout(footer)
        self.cancel_button.clicked.connect(self.reject)

    def _apply_theme(self):
        manager = getattr(self.main_app, "theme_manager", None)
        dark = manager.is_dark() if manager is not None else True
        accent = manager.get_accent_hex() if manager is not None else "#3584e4"
        background = "#101827" if dark else "#ffffff"
        panel = "#172235" if dark else "#f8fafc"
        border = "#2a3a50" if dark else "#dbe3ec"
        text = "#f1f5f9" if dark else "#0f172a"
        secondary = "#9caec3" if dark else "#64748b"
        self.setStyleSheet(
            f"""
            QDialog {{ background: {background}; color: {text}; }}
            QLabel {{ color: {text}; }}
            QLabel#OptionsDialogSubtitle {{ color: {secondary}; font-size: 11px; }}
            QTabWidget::pane {{ border: 1px solid {border}; border-radius: 9px; }}
            QTabBar::tab {{
                padding: 9px 17px; margin: 2px; border-radius: 7px;
                color: {secondary}; font-weight: 600;
            }}
            QTabBar::tab:selected {{ color: {text}; background: {panel}; }}
            QLineEdit, QComboBox, QListWidget {{
                background: {panel}; color: {text}; border: 1px solid {border};
                border-radius: 7px; padding: 7px;
            }}
            QListWidget::item {{ padding: 6px; }}
            QListWidget::item:selected {{ background: {accent}; color: white; }}
            QPushButton {{
                background: {panel}; color: {text}; border: 1px solid {border};
                border-radius: 7px; padding: 8px 15px; font-weight: 600;
            }}
            QPushButton:hover {{ border-color: {accent}; }}
            QPushButton#PrimaryAction {{
                background: {accent}; color: white; border: 1px solid {accent};
            }}
            QCheckBox {{ spacing: 8px; }}
            """
        )

    def _default_output_directory(self, is_audio=False):
        manager = self.main_app.settings_manager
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
            getattr(self.main_app, "last_save_dir", "")
            or os.path.join(os.path.expanduser("~"), "Downloads")
        )

    def _folder_row(self, line_edit, parent):
        row = QHBoxLayout()
        row.addWidget(line_edit, 1)
        browse = QPushButton(tr("adv_browse"), parent)
        browse.clicked.connect(
            lambda: self._browse_directory(line_edit, parent)
        )
        row.addWidget(browse)
        return row

    @staticmethod
    def _browse_directory(line_edit, parent):
        directory = QFileDialog.getExistingDirectory(
            parent, tr("select_folder"), line_edit.text()
        )
        if directory:
            line_edit.setText(directory)

    @staticmethod
    def _unique_path(directory, filename, reserved_paths=None):
        base_name, extension = os.path.splitext(filename)
        candidate = os.path.join(directory, filename)
        counter = 1
        if reserved_paths is None:
            reserved_paths = set()
        while os.path.exists(candidate) or candidate in reserved_paths:
            candidate = os.path.join(directory, f"{base_name}_{counter}{extension}")
            counter += 1
        return candidate

    @staticmethod
    def _format_duration(duration):
        try:
            seconds = max(0, int(duration or 0))
        except (TypeError, ValueError):
            return ""
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"

    def _warn(self, message):
        QMessageBox.warning(self, tr("warning"), message)

    def _mark_output_directory_manual(self, *_args):
        if not getattr(self, "_updating_output_directory", False):
            self._output_directory_manual = True

    def _sync_auto_output_directory(self, *_args):
        if not hasattr(self, "output_directory") or getattr(self, "_output_directory_manual", False):
            return
        is_audio = False
        if hasattr(self, "video_combo") and hasattr(self, "audio_combo"):
            is_audio = (
                self.video_combo.currentData() == "none"
                and self.audio_combo.currentData() != "none"
            )
        elif hasattr(self, "preset_combo") and not getattr(self, "is_multi_url", False):
            selected = self.preset_combo.currentData() or {}
            is_audio = selected.get("mode") == "audio"
        self._updating_output_directory = True
        self.output_directory.setText(self._default_output_directory(is_audio=is_audio))
        self._updating_output_directory = False

    def _playlist_target_directory(self, is_audio, fallback_directory):
        manager = self.main_app.settings_manager
        if not is_audio or not manager.get("separate_audio_dir", False):
            return fallback_directory
        audio_directory = manager.get("audio_dir", "") or fallback_directory
        if self.create_playlist_folder.isChecked():
            folder_name = clean_and_shorten_title(
                self.folder_name.text().strip() or self.media_title
            )
            audio_directory = os.path.join(audio_directory, folder_name)
        os.makedirs(audio_directory, exist_ok=True)
        return audio_directory


class FormatOptionsDialog(_OptionsDialog):
    """Three-tab format dialog for one inspected video."""

    def __init__(
        self,
        main_app,
        url,
        title,
        duration,
        image_data,
        format_options,
        subtitles,
        extra_info=None,
        parent=None,
        *,
        embedded=False,
    ):
        super().__init__(main_app, title, image_data, parent, embedded=embedded)
        self.url = url
        self.duration = duration
        self.format_options = format_options or []
        self.subtitles = subtitles or {}
        self.extra_info = extra_info or {}
        self.download_payload = None
        self._subtitle_checks = []

        meta = [self.extra_info.get("uploader", "")]
        duration_text = self._format_duration(duration)
        if duration_text:
            meta.append(duration_text)
        self.subtitle_label.setText(" · ".join(part for part in meta if part))

        self._build_general_tab()
        self._build_subtitles_tab()
        self._build_advanced_tab()
        self.start_button.clicked.connect(self._submit)

    def _build_general_tab(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        form.setVerticalSpacing(14)

        self.video_combo = QComboBox(page)
        self.video_combo.addItem(tr("adv_auto_best"), "bestvideo")
        self.video_combo.addItem(tr("adv_none"), "none")
        self._video_format_by_id = {}
        for item in self.format_options:
            if not item.get("has_video") or item.get("has_audio"):
                continue
            format_id = str(item.get("format_id", ""))
            if not format_id:
                continue
            label = self._format_option_label(item, "video")
            self.video_combo.addItem(label, format_id)
            self._video_format_by_id[format_id] = item

        self.audio_combo = QComboBox(page)
        self.audio_combo.addItem(tr("adv_auto_best"), "bestaudio")
        self.audio_combo.addItem(tr("adv_none"), "none")
        self._audio_format_by_id = {}
        for item in self.format_options:
            if not item.get("has_audio") or item.get("has_video"):
                continue
            format_id = str(item.get("format_id", ""))
            if not format_id:
                continue
            label = self._format_option_label(item, "audio")
            self.audio_combo.addItem(label, format_id)
            self._audio_format_by_id[format_id] = item

        self._apply_default_quality_preset()
        form.addRow(tr("adv_video_stream"), self.video_combo)
        form.addRow(tr("adv_audio_stream"), self.audio_combo)
        layout.addLayout(form)

        folder_label = QLabel(tr("save_directory_label"), page)
        layout.addWidget(folder_label)
        initial_audio = (
            self.video_combo.currentData() == "none"
            and self.audio_combo.currentData() != "none"
        )
        self._output_directory_manual = False
        self._updating_output_directory = False
        self.output_directory = QLineEdit(
            self._default_output_directory(is_audio=initial_audio), page
        )
        self.output_directory.textChanged.connect(self._mark_output_directory_manual)
        self.video_combo.currentIndexChanged.connect(self._sync_auto_output_directory)
        self.audio_combo.currentIndexChanged.connect(self._sync_auto_output_directory)
        layout.addLayout(self._folder_row(self.output_directory, page))
        layout.addStretch()
        self.tabs.addTab(page, tr("adv_tab_general"))

    def _apply_default_quality_preset(self):
        """Apply the saved default quality to the stream selectors when available."""
        preset = self.main_app.settings_manager.get("default_preset", "best_video")
        if preset == "best_audio":
            none_index = self.video_combo.findData("none")
            best_audio_index = self.audio_combo.findData("bestaudio")
            if none_index >= 0:
                self.video_combo.setCurrentIndex(none_index)
            if best_audio_index >= 0:
                self.audio_combo.setCurrentIndex(best_audio_index)
            return

        height_limits = {"1080p": 1080, "720p": 720, "480p": 480, "360p": 360}
        limit = height_limits.get(preset)
        if limit is None:
            return
        candidates = [
            (int(item.get("height") or 0), str(item.get("format_id") or ""))
            for item in self.format_options
            if item.get("has_video")
            and not item.get("has_audio")
            and int(item.get("height") or 0) <= limit
            and item.get("format_id")
        ]
        if candidates:
            _height, format_id = max(candidates, key=lambda pair: pair[0])
            index = self.video_combo.findData(format_id)
            if index >= 0:
                self.video_combo.setCurrentIndex(index)

    @staticmethod
    def _format_option_label(item, kind):
        ext = str(item.get("ext") or "").upper()
        size = item.get("filesize")
        size_label = format_bytes(size) if size else tr("size_unknown")
        note = str(item.get("format_note") or "")
        if kind == "video":
            resolution = item.get("resolution")
            if not resolution or resolution == "unknown":
                height = item.get("height")
                resolution = f"{height}p" if height else "Video"
            codec = str(item.get("vcodec") or "").split(".")[0]
            bitrate = item.get("tbr")
            fps = item.get("fps")
            details = [
                resolution,
                ext,
                codec if codec and codec != "none" else "",
                f"{round(bitrate)} kbps"
                if isinstance(bitrate, (int, float)) and bitrate
                else "",
                size_label,
                note,
                f"{fps:g} FPS" if isinstance(fps, (int, float)) and fps else "",
            ]
            return " · ".join(value for value in details if value) + f" · [{item['format_id']}]"

        codec = str(item.get("acodec") or "").split(".")[0]
        abr = item.get("abr")
        bitrate = f"{round(abr)} kbps" if isinstance(abr, (int, float)) and abr else ""
        details = [
            ext,
            codec if codec and codec != "none" else "",
            bitrate,
            size_label,
            note,
        ]
        return " · ".join(value for value in details if value) + f" · [{item['format_id']}]"

    def _recommended_tracks(self):
        primary = self.main_app.settings_manager.get("primary_sub_lang", "ar")
        secondary = self.main_app.settings_manager.get("secondary_sub_lang", "en")
        fallback = self.main_app.settings_manager.get("download_any_sub_fallback", False)
        language, kind = resolve_best_subtitle(
            self.subtitles, primary, secondary, fallback
        )
        if language:
            return [{"language": language, "kind": "auto" if "auto" in kind else "manual"}]
        return []

    def _build_subtitles_tab(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)
        self.subtitles_enabled = QCheckBox(tr("adv_enable_subtitles"), page)
        self.recommended_tracks = self._recommended_tracks()
        self.subtitles_enabled.setChecked(bool(self.recommended_tracks))
        layout.addWidget(self.subtitles_enabled)

        actions = QHBoxLayout()
        self.select_recommended_button = QPushButton(tr("adv_select_recommended"), page)
        self.clear_subtitles_button = QPushButton(tr("adv_clear_selection"), page)
        actions.addWidget(self.select_recommended_button)
        actions.addWidget(self.clear_subtitles_button)
        actions.addStretch()
        layout.addLayout(actions)

        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget(scroll)
        rows = QVBoxLayout(content)
        rows.setContentsMargins(6, 6, 6, 6)
        rows.setSpacing(8)

        ordered = sorted(
            self.subtitles.items(),
            key=lambda pair: (
                0 if pair[1].get("type") == "Manual" else 1,
                pair[0].lower(),
            ),
        )
        for language, details in ordered:
            if "live_chat" in language.lower() or "chat" in language.lower():
                continue
            kind = "auto" if details.get("type") == "Auto" else "manual"
            type_label = tr("auto_tag") if kind == "auto" else tr("manual_tag")
            if "-orig" in language.lower() or "-original" in language.lower():
                type_label = f"{tr('original_tag')} · {type_label}"
            checkbox = QCheckBox(
                f"{get_full_language_name(language)} ({type_label})", content
            )
            checkbox.setProperty("subtitle_language", language)
            checkbox.setProperty("subtitle_kind", kind)
            checkbox.setChecked(
                any(
                    track["language"] == language and track["kind"] == kind
                    for track in self.recommended_tracks
                )
            )
            self._subtitle_checks.append(checkbox)
            rows.addWidget(checkbox)
        rows.addStretch()
        if not self._subtitle_checks:
            rows.addWidget(QLabel(tr("no_subtitles_found"), content))
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        self.subtitles_enabled.toggled.connect(self._set_subtitle_controls_enabled)
        self.select_recommended_button.clicked.connect(self._select_recommended)
        self.clear_subtitles_button.clicked.connect(self._clear_subtitles)
        self._set_subtitle_controls_enabled(self.subtitles_enabled.isChecked())
        self.tabs.addTab(page, tr("adv_tab_subtitles"))

    def _set_subtitle_controls_enabled(self, enabled):
        for checkbox in self._subtitle_checks:
            checkbox.setEnabled(enabled)
        self.select_recommended_button.setEnabled(enabled)
        self.clear_subtitles_button.setEnabled(enabled)

    def _select_recommended(self):
        for checkbox in self._subtitle_checks:
            language = checkbox.property("subtitle_language")
            kind = checkbox.property("subtitle_kind")
            checkbox.setChecked(
                any(
                    track["language"] == language and track["kind"] == kind
                    for track in self.recommended_tracks
                )
            )
        self.subtitles_enabled.setChecked(bool(self.recommended_tracks))

    def _clear_subtitles(self):
        for checkbox in self._subtitle_checks:
            checkbox.setChecked(False)
        self.subtitles_enabled.setChecked(False)

    def _build_advanced_tab(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        form.setVerticalSpacing(13)

        manager = self.main_app.settings_manager
        self.video_container = QComboBox(page)
        self.video_container.addItem("MP4", "mp4")
        self.video_container.addItem("MKV", "mkv")
        self.video_container.setCurrentIndex(
            max(0, self.video_container.findData(manager.get("video_container", "mp4")))
        )

        self.audio_container = QComboBox(page)
        for label, value in (("MP3", "mp3"), ("M4A", "m4a"), ("OPUS", "opus")):
            self.audio_container.addItem(label, value)
        current_audio = manager.get("audio_container", "mp3")
        self.audio_container.setCurrentIndex(
            max(0, self.audio_container.findData(current_audio))
        )

        self.embed_subtitles = QCheckBox(tr("adv_embed_subtitles"), page)
        self.embed_subtitles.setChecked(manager.get("embed_subtitles", False))
        self.external_subtitle_format = QComboBox(page)
        for value in ("srt", "vtt", "ass"):
            self.external_subtitle_format.addItem(value.upper(), value)
        self.external_subtitle_format.setCurrentIndex(
            max(
                0,
                self.external_subtitle_format.findData(
                    manager.get("external_sub_format", "srt")
                ),
            )
        )

        self.audio_subtitle_format = QComboBox(page)
        for label, value in (
            (tr("lrc_format_label"), "lrc"),
            ("SRT", "srt"),
            ("VTT", "vtt"),
            ("ASS", "ass"),
        ):
            self.audio_subtitle_format.addItem(label, value)
        self.audio_subtitle_format.setCurrentIndex(
            max(0, self.audio_subtitle_format.findData(manager.get("audio_sub_format", "lrc")))
        )

        self.embed_audio_lyrics = QCheckBox(tr("adv_embed_audio_lyrics"), page)
        self.embed_audio_lyrics.setChecked(manager.get("embed_audio_sub", True))
        self.autoplay_subtitles = QCheckBox(tr("adv_autoplay_subtitles"), page)
        self.autoplay_subtitles.setChecked(manager.get("autoplay_subtitles", False))
        self.embed_metadata = QCheckBox(tr("adv_embed_metadata"), page)
        self.embed_metadata.setChecked(True)
        self.embed_thumbnail = QCheckBox(tr("adv_embed_thumbnail"), page)
        self.embed_thumbnail.setChecked(True)

        form.addRow(tr("adv_video_container"), self.video_container)
        form.addRow(tr("adv_audio_container"), self.audio_container)
        form.addRow(self.embed_subtitles)
        form.addRow(tr("adv_external_subtitle_format"), self.external_subtitle_format)
        form.addRow(tr("adv_audio_lyrics_format"), self.audio_subtitle_format)
        form.addRow(self.embed_audio_lyrics)
        form.addRow(self.autoplay_subtitles)
        form.addRow(self.embed_metadata)
        form.addRow(self.embed_thumbnail)
        layout.addLayout(form)
        layout.addStretch()
        self.tabs.addTab(page, tr("adv_tab_advanced"))

    def _selected_subtitle_tracks(self):
        if not self.subtitles_enabled.isChecked():
            return []
        tracks = []
        for checkbox in self._subtitle_checks:
            if checkbox.isChecked():
                tracks.append(
                    {
                        "language": checkbox.property("subtitle_language"),
                        "kind": checkbox.property("subtitle_kind"),
                    }
                )
        return tracks

    def apply_initial_download_options(self, options):
        """Apply subtitle, cover art, and metadata toggles from the input page."""
        if not options:
            return
        if "download_subtitles" in options:
            enabled = bool(options["download_subtitles"])
            self.subtitles_enabled.setChecked(enabled)
            if enabled and self.recommended_tracks:
                self._select_recommended()
        if "embed_metadata" in options:
            self.embed_metadata.setChecked(bool(options["embed_metadata"]))
        if "embed_thumbnail" in options:
            self.embed_thumbnail.setChecked(bool(options["embed_thumbnail"]))

    def _submit(self):
        video_choice = self.video_combo.currentData()
        audio_choice = self.audio_combo.currentData()
        if video_choice == "none" and audio_choice == "none":
            self._warn(tr("adv_choose_stream_warning"))
            self.tabs.setCurrentIndex(0)
            return

        is_audio = video_choice == "none"
        if is_audio:
            audio_format_info = self._audio_format_by_id.get(str(audio_choice), {})
            source_ext = audio_format_info.get("ext") or self.audio_container.currentData()
            bitrate = audio_format_info.get("abr") or 128
            format_code = (
                f"audio:{audio_choice}:{source_ext}:{round(bitrate)}"
                if audio_choice != "bestaudio"
                else f"audio:bestaudio:{source_ext}:128"
            )
            extension = self.audio_container.currentData()
        else:
            if audio_choice == "none":
                format_code = str(video_choice)
            else:
                format_code = f"{video_choice}+{audio_choice}/best"
            extension = self.video_container.currentData()

        directory = self.output_directory.text().strip()
        if not directory:
            self._warn(tr("adv_choose_folder_warning"))
            self.tabs.setCurrentIndex(0)
            return
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as error:
            self._warn(str(error))
            return

        filename = clean_and_shorten_title(self.media_title) + f".{extension}"
        save_path = self._unique_path(directory, filename)
        options = {
            "subtitle_tracks": self._selected_subtitle_tracks(),
            "subtitle_format": "srt",
            "video_container": self.video_container.currentData(),
            "audio_format": self.audio_container.currentData(),
            "embed_subtitles": self.embed_subtitles.isChecked(),
            "autoplay_subtitles": self.autoplay_subtitles.isChecked(),
            "external_subtitle_format": self.external_subtitle_format.currentData(),
            "audio_subtitle_format": self.audio_subtitle_format.currentData(),
            "embed_audio_lyrics": self.embed_audio_lyrics.isChecked(),
            "embed_metadata": self.embed_metadata.isChecked(),
            "embed_thumbnail": self.embed_thumbnail.isChecked(),
        }
        self.download_payload = {
            "url": self.url,
            "title": self.media_title,
            "format_code": format_code,
            "save_path": save_path,
            "download_options": options,
            "media_type": "audio" if is_audio else "video",
            "duration": self._format_duration(self.duration) or "00:00",
            "thumbnail_url": self.extra_info.get("thumbnail_url"),
        }
        self.accept()


class PlaylistOptionsDialog(_OptionsDialog):
    """Three-tab playlist dialog with per-item selection and shared settings."""

    FORMAT_PRESETS = [
        ("adv_best_video", "bestvideo+bestaudio/best", "video"),
        ("1080p", "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best", "video"),
        ("720p", "bestvideo[height<=720]+bestaudio/best[height<=720]/best", "video"),
        ("480p", "bestvideo[height<=480]+bestaudio/best[height<=480]/best", "video"),
        ("360p", "bestvideo[height<=360]+bestaudio/best[height<=360]/best", "video"),
        ("adv_best_audio", "audio:bestaudio:m4a:128", "audio"),
    ]

    def __init__(
        self,
        main_app,
        url,
        title,
        image_data,
        entries,
        extra_info=None,
        parent=None,
        *,
        embedded=False,
    ):
        super().__init__(main_app, title, image_data, parent, embedded=embedded)
        self.url = url
        self.entries = list(entries or [])
        self.extra_info = extra_info or {}
        self._quick_options = None
        self._quick_mode = None
        self.is_multi_url = any(entry.get("multi_url_item") for entry in self.entries)
        self._multi_item_widgets = {}
        self._multi_quality_heights = (None, 4320, 2160, 1440, 1080, 720, 480, 360, 240, 144)
        self._multi_quality_sync = False
        self.downloaded_count = 0
        self._thumbnail_runnables = {}
        self._thumbnail_queue = []
        self._thumbnail_limit = 4
        meta = [tr("adv_playlist_items_count").format(count=len(self.entries))]
        self.subtitle_label.setText(" · ".join(meta))

        self._build_items_tab()
        self._build_subtitles_tab()
        self._build_advanced_tab()
        self.start_button.clicked.connect(self._submit)

    def apply_quick_options(self, options):
        """Apply the input-page quick choice to playlist or multi-URL options."""
        self._quick_options = dict(options or {})
        mode = self._quick_options.get("mode")
        quality = self._quick_options.get(
            "audio_quality" if mode == "audio" else "video_quality",
            "best",
        )

        if self.is_multi_url:
            self._quick_mode = mode
            if mode == "video":
                requested_height = (
                    144 if quality == "worst"
                    else quality if isinstance(quality, int)
                    else None
                )
                quality_index = self.global_quality_combo.findData(requested_height)
                if quality_index >= 0:
                    self.global_quality_combo.setCurrentIndex(quality_index)
            return

        if mode == "audio":
            format_code = (
                "audio:worstaudio:m4a:128"
                if quality == "worst"
                else "audio:bestaudio:m4a:128"
            )
            label = tr("add_dialog_quick_audio_action")
        else:
            if quality == "worst":
                format_code = "worstvideo+worstaudio/worst"
                label = tr("add_dialog_worst_quality")
            elif isinstance(quality, int):
                format_code = (
                    f"bestvideo[height<={quality}]+bestaudio/"
                    f"best[height<={quality}]/best"
                )
                label = f"{quality}p"
            else:
                format_code = "bestvideo+bestaudio/best"
                label = tr("add_dialog_quick_video_action")

        preset = {"format_code": format_code, "mode": mode}
        self.preset_combo.addItem(label, preset)
        self.preset_combo.setCurrentIndex(self.preset_combo.count() - 1)

    def _build_items_tab(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)

        actions = QHBoxLayout()
        self.selected_count_label = QLabel("", page)
        self.select_all_button = QPushButton(tr("select_all"), page)
        self.deselect_all_button = QPushButton(tr("deselect_all"), page)
        actions.addWidget(self.selected_count_label)
        actions.addStretch()
        actions.addWidget(self.select_all_button)
        actions.addWidget(self.deselect_all_button)
        layout.addLayout(actions)

        self.preset_combo = QComboBox(page)
        for key, code, mode in self.FORMAT_PRESETS:
            label = tr(key) if key.startswith("adv_") else key
            self.preset_combo.addItem(label, {"format_code": code, "mode": mode})
        default_preset = self.main_app.settings_manager.get("default_preset", "best_video")
        preset_keys = ["best_video", "1080p", "720p", "480p", "360p", "best_audio"]
        default_index = preset_keys.index(default_preset) if default_preset in preset_keys else 0
        self.preset_combo.setCurrentIndex(default_index)
        self.preset_combo.currentIndexChanged.connect(self._sync_auto_output_directory)
        layout.addWidget(self.preset_combo)

        if self.is_multi_url:
            self.preset_combo.hide()
            multi_controls = QHBoxLayout()
            self.platform_filter = QComboBox(page)
            self.platform_filter.addItem(tr("multi_platform_all"), "")
            platform_names = sorted({
                str(entry.get("platform_name") or tr("multi_platform_unknown"))
                for entry in self.entries
            })
            for platform_name in platform_names:
                self.platform_filter.addItem(platform_name, platform_name)
            self.platform_filter.currentIndexChanged.connect(
                self._apply_multi_platform_filter
            )
            self.global_quality_combo = QComboBox(page)
            for height in self._multi_quality_heights:
                label = tr("adv_auto_best") if height is None else f"{height}p"
                self.global_quality_combo.addItem(label, height)
            self.global_quality_combo.currentIndexChanged.connect(
                self._on_multi_global_quality_changed
            )
            multi_controls.addWidget(QLabel(tr("multi_platform_filter"), page))
            multi_controls.addWidget(self.platform_filter, 1)
            multi_controls.addWidget(QLabel(tr("multi_quality"), page))
            multi_controls.addWidget(self.global_quality_combo, 1)
            layout.addLayout(multi_controls)

        self.items_list = QListWidget(page)
        self.items_list.setUniformItemSizes(not self.is_multi_url)
        self.items_list.setIconSize(QSize(80, 45))
        for index, entry in enumerate(self.entries, start=1):
            label = entry.get("title") or entry.get("url") or tr("unknown_title")
            uploader = entry.get("uploader") or ""
            duration = self._format_duration(entry.get("duration"))
            details = " · ".join(value for value in (uploader, duration) if value)
            original_index = entry.get("original_index") or index
            try:
                original_index = int(original_index)
            except (TypeError, ValueError):
                original_index = index

            if not self.is_multi_url:
                text = f"{original_index:02d}. {label}"
                if details:
                    text += f"\n{details}"
                item = QListWidgetItem(text, self.items_list)
                item.setSizeHint(QSize(0, 68))
                item.setData(Qt.ItemDataRole.UserRole, index - 1)
                item.setFlags(
                    item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                item.setCheckState(Qt.CheckState.Checked)
                continue

            item = QListWidgetItem(self.items_list)
            item.setData(Qt.ItemDataRole.UserRole, index - 1)
            item.setSizeHint(QSize(0, 82))
            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            format_options = entry.get("format_options") or []
            has_video = any(option.get("has_video") for option in format_options)
            has_audio = any(option.get("has_audio") for option in format_options)
            available = bool(entry.get("scan_success", True) and (has_video or has_audio))
            if not available:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setCheckState(Qt.CheckState.Unchecked)
            else:
                item.setCheckState(Qt.CheckState.Checked)

            row = QWidget(self.items_list)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(4, 3, 4, 3)
            row_layout.setSpacing(9)
            check = QCheckBox(row)
            check.setChecked(available)
            check.setEnabled(available)
            check.toggled.connect(
                lambda checked, row_index=index - 1:
                    self._set_multi_item_selected(row_index, checked)
            )
            row_layout.addWidget(check)

            thumb = QLabel(row)
            thumb.setFixedSize(80, 45)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setText("—")
            thumb.setObjectName("MultiURLThumbnail")
            row_layout.addWidget(thumb)

            text_column = QVBoxLayout()
            text_column.setContentsMargins(0, 0, 0, 0)
            text_column.setSpacing(3)
            title_label = QLabel(f"{original_index:02d}. {label}", row)
            title_label.setWordWrap(True)
            title_label.setToolTip(str(entry.get("url") or ""))
            text_column.addWidget(title_label)
            meta_parts = [
                str(entry.get("platform_name") or tr("multi_platform_unknown")),
                str(uploader),
                duration,
            ]
            meta_parts = [part for part in meta_parts if part]
            meta_label = QLabel(" · ".join(meta_parts), row)
            meta_label.setObjectName("MultiURLMetadata")
            meta_label.setWordWrap(True)
            text_column.addWidget(meta_label)
            if not available:
                error = str(entry.get("scan_error") or tr("multi_scan_error"))
                error_label = QLabel(error[:180], row)
                error_label.setObjectName("MultiURLError")
                error_label.setWordWrap(True)
                text_column.addWidget(error_label)
            row_layout.addLayout(text_column, 1)

            quality_combo = QComboBox(row)
            quality_combo.setMinimumWidth(92)
            if has_video:
                for height in self._multi_quality_heights:
                    option_label = tr("adv_auto_best") if height is None else f"{height}p"
                    quality_combo.addItem(option_label, height)
                quality_combo.currentIndexChanged.connect(
                    lambda _index, row_index=index - 1:
                        self._on_multi_item_quality_changed(row_index)
                )
            else:
                quality_combo.addItem(tr("multi_audio_only"), None)
                quality_combo.setEnabled(False)
            row_layout.addWidget(quality_combo)
            self._multi_item_widgets[index - 1] = {
                "quality": quality_combo,
                "thumbnail": thumb,
                "check": check,
            }
            self.items_list.setItemWidget(item, row)

        if self.is_multi_url:
            default_heights = {
                "1080p": 1080,
                "720p": 720,
                "480p": 480,
                "360p": 360,
            }
            default_height = default_heights.get(
                self.main_app.settings_manager.get("default_preset", "best_video")
            )
            if default_height is not None:
                default_index = self.global_quality_combo.findData(default_height)
                if default_index >= 0:
                    self.global_quality_combo.setCurrentIndex(default_index)

        layout.addWidget(self.items_list, 1)
        self.select_all_button.clicked.connect(
            lambda: self._set_all_items(Qt.CheckState.Checked)
        )
        self.deselect_all_button.clicked.connect(
            lambda: self._set_all_items(Qt.CheckState.Unchecked)
        )
        self.items_list.itemChanged.connect(self._update_selected_count)
        self._update_selected_count()
        self.tabs.addTab(page, tr("adv_tab_items"))
        if self.main_app.settings_manager.get("show_thumbnails", True):
            self._thumbnail_queue = list(range(len(self.entries)))
            self._start_next_playlist_thumbnails()

    def _start_next_playlist_thumbnails(self):
        from gui.workers.thumbnail_worker import ThumbnailRunnable

        while self._thumbnail_queue and len(self._thumbnail_runnables) < self._thumbnail_limit:
            index = self._thumbnail_queue.pop(0)
            entry = self.entries[index]
            thumbnail = entry.get("thumbnail") or entry.get("id")
            if not thumbnail:
                continue
            runnable = ThumbnailRunnable(index, thumbnail)
            runnable.signals.thumb_loaded.connect(self._on_playlist_item_thumbnail_loaded)
            runnable.signals.thumb_finished.connect(self._on_playlist_item_thumbnail_finished)
            self._thumbnail_runnables[index] = runnable
            QThreadPool.globalInstance().start(runnable)

    def _on_playlist_item_thumbnail_loaded(self, index, data):
        if not data or not 0 <= index < self.items_list.count():
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return
        icon_pixmap = pixmap.scaled(
            80,
            45,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        if self.is_multi_url:
            widgets = self._multi_item_widgets.get(index)
            if widgets and widgets.get("thumbnail"):
                widgets["thumbnail"].setPixmap(icon_pixmap)
                widgets["thumbnail"].setText("")
        else:
            self.items_list.item(index).setIcon(QIcon(icon_pixmap))

    def _on_playlist_item_thumbnail_finished(self, index):
        self._thumbnail_runnables.pop(index, None)
        self._start_next_playlist_thumbnails()

    def _set_all_items(self, state):
        self.items_list.blockSignals(True)
        for index in range(self.items_list.count()):
            item = self.items_list.item(index)
            if not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
                continue
            item.setCheckState(state)
            widgets = self._multi_item_widgets.get(index)
            check = widgets.get("check") if widgets else None
            if check is not None:
                check.blockSignals(True)
                check.setChecked(state == Qt.CheckState.Checked)
                check.blockSignals(False)
        self.items_list.blockSignals(False)
        self._update_selected_count()

    def _set_multi_item_selected(self, item_index, selected):
        if not 0 <= item_index < self.items_list.count():
            return
        item = self.items_list.item(item_index)
        if not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
            return
        item.setCheckState(
            Qt.CheckState.Checked if selected else Qt.CheckState.Unchecked
        )
        self._update_selected_count()

    def _on_multi_global_quality_changed(self, *_args):
        if not self.is_multi_url or self._multi_quality_sync:
            return
        height = self.global_quality_combo.currentData()
        self._multi_quality_sync = True
        try:
            for index, entry in enumerate(self.entries):
                if entry.get("multi_quality_override"):
                    continue
                entry["multi_quality_height"] = height
                widgets = self._multi_item_widgets.get(index)
                combo = widgets.get("quality") if widgets else None
                if combo is not None and combo.isEnabled():
                    combo.blockSignals(True)
                    combo.setCurrentIndex(combo.findData(height))
                    combo.blockSignals(False)
        finally:
            self._multi_quality_sync = False

    def _on_multi_item_quality_changed(self, item_index):
        if self._multi_quality_sync or not 0 <= item_index < len(self.entries):
            return
        entry = self.entries[item_index]
        widgets = self._multi_item_widgets.get(item_index)
        combo = widgets.get("quality") if widgets else None
        if combo is None:
            return
        entry["multi_quality_override"] = True
        entry["multi_quality_height"] = combo.currentData()

    def _apply_multi_platform_filter(self, *_args):
        if not self.is_multi_url or not hasattr(self, "platform_filter"):
            return
        selected = self.platform_filter.currentData() or ""
        for index, entry in enumerate(self.entries):
            item = self.items_list.item(index)
            platform_name = str(entry.get("platform_name") or tr("multi_platform_unknown"))
            item.setHidden(bool(selected and selected != platform_name))

    def _update_selected_count(self, *_args):
        selected = sum(
            1
            for index in range(self.items_list.count())
            if self.items_list.item(index).checkState() == Qt.CheckState.Checked
        )
        self.selected_count_label.setText(
            tr("adv_playlist_selected_count").format(
                selected=selected, total=self.items_list.count()
            )
        )

    def _build_subtitles_tab(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)
        manager = self.main_app.settings_manager
        self.playlist_subtitles_enabled = QCheckBox(tr("adv_enable_subtitles"), page)
        self.playlist_subtitles_enabled.setChecked(False)
        layout.addWidget(self.playlist_subtitles_enabled)

        form = QFormLayout()
        self.primary_language = QLineEdit(
            manager.get("primary_sub_lang", "ar"), page
        )
        self.secondary_language = QLineEdit(
            manager.get("secondary_sub_lang", "en"), page
        )
        self.download_both = QCheckBox(tr("adv_download_both_languages"), page)
        self.allow_any_language = QCheckBox(tr("adv_allow_any_language"), page)
        self.allow_any_language.setChecked(
            manager.get("download_any_sub_fallback", False)
        )
        form.addRow(tr("adv_primary_language"), self.primary_language)
        form.addRow(tr("adv_secondary_language"), self.secondary_language)
        form.addRow(self.download_both)
        form.addRow(self.allow_any_language)
        layout.addLayout(form)
        layout.addStretch()
        self.playlist_subtitles_enabled.toggled.connect(
            lambda enabled: [
                widget.setEnabled(enabled)
                for widget in (
                    self.primary_language,
                    self.secondary_language,
                    self.download_both,
                    self.allow_any_language,
                )
            ]
        )
        subtitles_enabled = bool(manager.get("playlist_subtitles_enabled", False))
        self.playlist_subtitles_enabled.setChecked(subtitles_enabled)
        for widget in (
            self.primary_language,
            self.secondary_language,
            self.download_both,
            self.allow_any_language,
        ):
            widget.setEnabled(subtitles_enabled)
        self.tabs.addTab(page, tr("adv_tab_subtitles"))

    def _build_advanced_tab(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        manager = self.main_app.settings_manager

        self.video_container = QComboBox(page)
        self.video_container.addItem("MP4", "mp4")
        self.video_container.addItem("MKV", "mkv")
        self.video_container.setCurrentIndex(
            max(0, self.video_container.findData(manager.get("video_container", "mp4")))
        )

        self.audio_container = QComboBox(page)
        for label, value in (("MP3", "mp3"), ("M4A", "m4a"), ("OPUS", "opus")):
            self.audio_container.addItem(label, value)
        self.audio_container.setCurrentIndex(
            max(0, self.audio_container.findData(manager.get("audio_container", "mp3")))
        )

        self.embed_subtitles = QCheckBox(tr("adv_embed_subtitles"), page)
        self.embed_subtitles.setChecked(manager.get("embed_subtitles", False))
        self.external_subtitle_format = QComboBox(page)
        for value in ("srt", "vtt", "ass"):
            self.external_subtitle_format.addItem(value.upper(), value)
        self.external_subtitle_format.setCurrentIndex(
            max(0, self.external_subtitle_format.findData(manager.get("external_sub_format", "srt")))
        )

        self.audio_subtitle_format = QComboBox(page)
        for label, value in (
            (tr("lrc_format_label"), "lrc"),
            ("SRT", "srt"),
            ("VTT", "vtt"),
            ("ASS", "ass"),
        ):
            self.audio_subtitle_format.addItem(label, value)
        self.audio_subtitle_format.setCurrentIndex(
            max(0, self.audio_subtitle_format.findData(manager.get("audio_sub_format", "lrc")))
        )

        self.embed_audio_lyrics = QCheckBox(tr("adv_embed_audio_lyrics"), page)
        self.embed_audio_lyrics.setChecked(manager.get("embed_audio_sub", True))
        self.autoplay_subtitles = QCheckBox(tr("adv_autoplay_subtitles"), page)
        self.autoplay_subtitles.setChecked(manager.get("autoplay_subtitles", False))
        self.embed_metadata = QCheckBox(tr("adv_embed_metadata"), page)
        self.embed_metadata.setChecked(True)
        self.embed_thumbnail = QCheckBox(tr("adv_embed_thumbnail"), page)
        self.embed_thumbnail.setChecked(True)

        self.create_playlist_folder = QCheckBox(tr("adv_create_playlist_folder"), page)
        self.create_playlist_folder.setChecked(
            manager.get("create_playlist_folder", True)
        )
        self.folder_name = QLineEdit(clean_and_shorten_title(self.media_title), page)
        self.number_items = QCheckBox(tr("adv_number_items"), page)
        self.number_items.setChecked(manager.get("number_playlist_items", True))
        selected_preset = self.preset_combo.currentData() or {}
        initial_audio = selected_preset.get("mode") == "audio" and not self.is_multi_url
        self._output_directory_manual = False
        self._updating_output_directory = False
        self.output_directory = QLineEdit(
            self._default_output_directory(is_audio=initial_audio), page
        )
        self.output_directory.textChanged.connect(self._mark_output_directory_manual)

        form.addRow(tr("adv_video_container"), self.video_container)
        form.addRow(tr("adv_audio_container"), self.audio_container)
        form.addRow(self.embed_subtitles)
        form.addRow(tr("adv_external_subtitle_format"), self.external_subtitle_format)
        form.addRow(tr("adv_audio_lyrics_format"), self.audio_subtitle_format)
        form.addRow(self.embed_audio_lyrics)
        form.addRow(self.autoplay_subtitles)
        form.addRow(self.embed_metadata)
        form.addRow(self.embed_thumbnail)
        form.addRow(self.create_playlist_folder)
        form.addRow(tr("adv_folder_name"), self.folder_name)
        form.addRow(self.number_items)
        layout.addLayout(form)
        layout.addWidget(QLabel(tr("save_directory_label"), page))
        layout.addLayout(self._folder_row(self.output_directory, page))
        layout.addStretch()

        self.create_playlist_folder.toggled.connect(self.folder_name.setEnabled)
        self.tabs.addTab(page, tr("adv_tab_advanced"))

    def _multi_url_subtitle_tracks(self, info, *, is_audio):
        if is_audio or not self.playlist_subtitles_enabled.isChecked():
            return []
        subtitles_dict = build_subtitle_catalog(info)
        return resolve_preferred_subtitle_tracks(
            subtitles_dict,
            primary_lang=self.primary_language.text().strip() or "ar",
            secondary_lang=self.secondary_language.text().strip() or "en",
            download_both=self.download_both.isChecked(),
            fallback_enabled=self.allow_any_language.isChecked(),
        )

    def _build_multi_url_jobs(self, selected_indexes, target_directory):
        options_base = {
            "subtitle_format": "srt",
            "video_container": self.video_container.currentData(),
            "audio_format": self.audio_container.currentData(),
            "embed_subtitles": self.embed_subtitles.isChecked(),
            "autoplay_subtitles": self.autoplay_subtitles.isChecked(),
            "external_subtitle_format": self.external_subtitle_format.currentData(),
            "audio_subtitle_format": self.audio_subtitle_format.currentData(),
            "embed_audio_lyrics": self.embed_audio_lyrics.isChecked(),
            "embed_metadata": self.embed_metadata.isChecked(),
            "embed_thumbnail": self.embed_thumbnail.isChecked(),
            "multi_url": True,
        }
        jobs = []
        reserved_paths = set()
        for entry_index in selected_indexes:
            entry = self.entries[entry_index]
            info = entry.get("info") if isinstance(entry.get("info"), dict) else {}
            format_options = entry.get("format_options") or []
            has_video = any(option.get("has_video") for option in format_options)
            has_audio = any(option.get("has_audio") for option in format_options)
            if not has_video and not has_audio:
                continue

            if self._quick_mode == "audio":
                if not has_audio:
                    continue
                is_audio = True
            elif self._quick_mode == "video":
                if not has_video:
                    continue
                is_audio = False
            else:
                is_audio = not has_video

            if is_audio:
                quality = (self._quick_options or {}).get("audio_quality", "best")
                audio_format = "worstaudio" if quality == "worst" else "bestaudio"
                format_code = f"audio:{audio_format}:m4a:128"
                format_label = (
                    tr("add_dialog_worst_quality")
                    if quality == "worst"
                    else tr("adv_best_audio")
                )
                extension = self.audio_container.currentData()
                media_type = "audio"
            else:
                requested_height = entry.get("multi_quality_height")
                quick_quality = (self._quick_options or {}).get("video_quality")
                if self._quick_mode == "video" and quick_quality == "worst":
                    format_code = "worstvideo+worstaudio/worst"
                    format_label = tr("add_dialog_worst_quality")
                elif requested_height is None:
                    format_code = "bestvideo+bestaudio/best"
                    format_label = tr("adv_auto_best")
                else:
                    format_code = (
                        f"bestvideo[height<={int(requested_height)}]+bestaudio/"
                        f"best[height<={int(requested_height)}]/best"
                    )
                    format_label = f"{int(requested_height)}p"
                extension = self.video_container.currentData()
                media_type = "video"

            original_index = entry.get("original_index") or entry_index + 1
            try:
                original_index = int(original_index)
            except (TypeError, ValueError):
                original_index = entry_index + 1
            title = clean_and_shorten_title(entry.get("title") or tr("unknown_title"))
            if self.number_items.isChecked():
                filename = f"{original_index:02d}. {title}.{extension}"
            else:
                filename = f"{title}.{extension}"
            item_directory = self._playlist_target_directory(is_audio, target_directory)
            save_path = self._unique_path(item_directory, filename, reserved_paths)
            reserved_paths.add(save_path)

            options = dict(options_base)
            options["subtitle_tracks"] = self._multi_url_subtitle_tracks(
                info, is_audio=is_audio
            )
            options["source_platform"] = entry.get("platform_name", "")
            options["requested_multi_height"] = entry.get("multi_quality_height")
            options["filename_prefix"] = (
                f"{original_index:02d}. " if self.number_items.isChecked() else ""
            )
            options["output_kind"] = media_type
            jobs.append(
                {
                    "url": entry.get("url") or info.get("webpage_url") or "",
                    "title": filename.rsplit(".", 1)[0],
                    "format_code": format_code,
                    "format_label": format_label,
                    "save_path": save_path,
                    "download_options": options,
                    "media_type": media_type,
                    "duration": self._format_duration(entry.get("duration"))
                    or tr("playlist_item_duration"),
                    "thumbnail_url": entry.get("thumbnail") or info.get("thumbnail"),
                    "is_playlist_sub": False,
                }
            )
        return jobs

    def apply_initial_download_options(self, options):
        """Apply subtitle, cover art, and metadata toggles from the input page."""
        if not options:
            return
        if "download_subtitles" in options:
            self.playlist_subtitles_enabled.setChecked(
                bool(options["download_subtitles"])
            )
        if "embed_metadata" in options:
            self.embed_metadata.setChecked(bool(options["embed_metadata"]))
        if "embed_thumbnail" in options:
            self.embed_thumbnail.setChecked(bool(options["embed_thumbnail"]))

    def _submit(self):
        selected_indexes = [
            self.items_list.item(index).data(Qt.ItemDataRole.UserRole)
            for index in range(self.items_list.count())
            if self.items_list.item(index).checkState() == Qt.CheckState.Checked
        ]
        if not selected_indexes:
            self._warn(tr("select_at_least_one"))
            self.tabs.setCurrentIndex(0)
            return

        directory = self.output_directory.text().strip()
        if not directory:
            self._warn(tr("adv_choose_folder_warning"))
            self.tabs.setCurrentIndex(2)
            return
        create_folder = self.create_playlist_folder.isChecked()
        folder_name = clean_and_shorten_title(
            self.folder_name.text().strip() or self.media_title
        )
        target_directory = os.path.join(directory, folder_name) if create_folder else directory
        try:
            os.makedirs(target_directory, exist_ok=True)
        except OSError as error:
            self._warn(str(error))
            return

        if self.is_multi_url:
            jobs = self._build_multi_url_jobs(selected_indexes, target_directory)
            if not jobs:
                self._warn(tr("multi_url_no_selected_downloads"))
                self.tabs.setCurrentIndex(0)
                return
            self.download_payload = {
                "jobs": jobs,
                "playlist_title": self.media_title,
                "subtitle_enabled": self.playlist_subtitles_enabled.isChecked(),
                "multi_url": True,
            }
            self.accept()
            return

        preset = self.preset_combo.currentData()
        format_code = preset["format_code"]
        is_audio = preset["mode"] == "audio"
        target_directory = self._playlist_target_directory(is_audio, target_directory)
        extension = (
            self.audio_container.currentData()
            if is_audio
            else self.video_container.currentData()
        )
        options = {
            "playlist_subtitle_policy": {
                "enabled": self.playlist_subtitles_enabled.isChecked(),
                "primary_language": self.primary_language.text().strip() or "ar",
                "secondary_language": self.secondary_language.text().strip() or "en",
                "download_both": self.download_both.isChecked(),
                "allow_any_language": self.allow_any_language.isChecked(),
            },
            "subtitle_format": "srt",
            "video_container": self.video_container.currentData(),
            "audio_format": self.audio_container.currentData(),
            "embed_subtitles": self.embed_subtitles.isChecked(),
            "autoplay_subtitles": self.autoplay_subtitles.isChecked(),
            "external_subtitle_format": self.external_subtitle_format.currentData(),
            "audio_subtitle_format": self.audio_subtitle_format.currentData(),
            "embed_audio_lyrics": self.embed_audio_lyrics.isChecked(),
            "embed_metadata": self.embed_metadata.isChecked(),
            "embed_thumbnail": self.embed_thumbnail.isChecked(),
            "filename_prefix": "",
        }

        jobs = []
        reserved_paths = set()
        for entry_index in selected_indexes:
            entry = self.entries[entry_index]
            title = clean_and_shorten_title(entry.get("title") or tr("unknown_title"))
            if self.number_items.isChecked():
                try:
                    number = int(entry.get("original_index") or entry_index + 1)
                except (TypeError, ValueError):
                    number = entry_index + 1
                filename = f"{number:02d}. {title}.{extension}"
                options["filename_prefix"] = f"{number:02d}. "
            else:
                filename = f"{title}.{extension}"
            save_path = self._unique_path(target_directory, filename, reserved_paths)
            reserved_paths.add(save_path)
            jobs.append(
                {
                    "url": entry.get("url") or self.url,
                    "title": filename.rsplit(".", 1)[0],
                    "format_code": format_code,
                    "save_path": save_path,
                    "download_options": dict(options),
                    "media_type": "audio" if is_audio else "video",
                    "duration": self._format_duration(entry.get("duration")) or tr("playlist_item_duration"),
                    "thumbnail_url": entry.get("thumbnail"),
                }
            )

        self.download_payload = {
            "jobs": jobs,
            "playlist_title": self.media_title,
            "subtitle_enabled": self.playlist_subtitles_enabled.isChecked(),
        }
        self.accept()
