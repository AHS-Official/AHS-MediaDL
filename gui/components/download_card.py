"""Download card widget and its interaction logic."""

import os

from PySide6.QtCore import QEvent, QMimeData, QObject, QSize, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from core.downloads.state import DownloadState
from gui.components.common import ElidedLabel
from gui.icons import get_colored_icon
from utils.locales import tr


class DownloadCard(QFrame):
    completion_reached = Signal()

    def __init__(self, title, thumbnail_pixmap, save_path="", theme_manager=None):
        super().__init__()
        if theme_manager is None:
            raise ValueError("DownloadCard requires a theme manager")
        self.theme_manager = theme_manager
        self.save_path = save_path
        self.current_percent = 0
        self._is_paused = False
        self.download_state = DownloadState.QUEUED
        self.eta_seconds = 0
        self._worker_connections = []
        self._drag_start_position = None
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Raised)
        self.setMinimumHeight(110)
        layout = QHBoxLayout(self)
        self.thumb_label = QLabel()
        self.thumb_lbl = self.thumb_label  # Alias for compatibility
        self.thumb_label.setFixedSize(120, 70)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if thumbnail_pixmap and not thumbnail_pixmap.isNull():
            self.has_real_thumbnail = True
            scaled_thumb = thumbnail_pixmap.scaled(
                120,
                70,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
            self.thumb_label.setPixmap(scaled_thumb)
        else:
            self.has_real_thumbnail = False
            is_audio = False
            if save_path:
                ext = os.path.splitext(save_path)[1].lower()
                is_audio = ext in {".mp3", ".m4a", ".opus", ".wav", ".flac"}
            _dark = self.theme_manager.is_dark()
            placeholder_file = "assets/icons/music.svg" if is_audio else "assets/icons/video.svg"
            _icon_color = "#f1f5f9" if _dark else "#0f172a"
            _bg_color = "#111827" if _dark else "#f1f5f9"
            placeholder_icon = get_colored_icon(placeholder_file, _icon_color)
            self.thumb_label.setPixmap(placeholder_icon.pixmap(QSize(36, 36)))
            self.thumb_label.setStyleSheet(f"background-color: {_bg_color}; border-radius: 8px;")
        layout.addWidget(self.thumb_label)
        details_layout = QVBoxLayout()
        top_row_layout = QHBoxLayout()
        self.title_label = ElidedLabel(title)
        self.title_label.setToolTip(title)
        card_font = self.title_label.font()
        card_font.setBold(True)
        card_font.setPointSize(card_font.pointSize() + 1)
        self.title_label.setFont(card_font)
        self.title_label.installEventFilter(self)
        self.thumb_label.installEventFilter(self)
        self.title_label.setToolTip(f"{title}\n{tr('queue_drag_hint')}")
        top_row_layout.addWidget(self.title_label)
        top_row_layout.setStretch(0, 1)
        self.btn_pause = self.create_icon_button("assets/icons/pause.svg", tr("tooltip_pause"))
        self.btn_cancel = self.create_icon_button("assets/icons/cancel.svg", tr("tooltip_cancel"))
        self.btn_reload = self.create_icon_button("assets/icons/restart.svg", tr("tooltip_reload"))
        self.btn_play = self.create_icon_button("assets/icons/play.svg", tr("tooltip_play_file"))
        self.btn_open = self.create_icon_button(
            "assets/icons/folder-open.svg", tr("tooltip_open_folder")
        )
        self.btn_reload.hide()
        self.btn_play.hide()
        self.btn_open.hide()
        top_row_layout.addWidget(self.btn_pause)
        top_row_layout.addWidget(self.btn_cancel)
        top_row_layout.addWidget(self.btn_reload)
        top_row_layout.addWidget(self.btn_play)
        top_row_layout.addWidget(self.btn_open)
        details_layout.addLayout(top_row_layout)
        self.p_bar = QProgressBar()
        self.p_bar.setMinimumHeight(8)
        self.p_bar.setMaximumHeight(8)
        self.p_bar.setTextVisible(False)
        self.p_bar.setValue(0)
        details_layout.addWidget(self.p_bar)
        status_layout = QHBoxLayout()
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(6)
        self.status_icon_lbl = QLabel()
        self.status_icon_lbl.setFixedSize(16, 16)
        self.status_icon_lbl.hide()
        self.status_label = ElidedLabel(tr("status_waiting_queue"))
        status_font = self.status_label.font()
        status_font.setPointSize(status_font.pointSize() - 1)
        self.status_label.setFont(status_font)

        self.right_status_label = QLabel("")
        self.right_status_label.setFont(status_font)
        self.right_status_label.setStyleSheet("color: #9ca3af;")
        self.right_status_label.hide()

        status_layout.addWidget(self.status_icon_lbl)
        status_layout.addWidget(self.status_label)
        status_layout.addStretch()
        status_layout.addWidget(self.right_status_label)
        details_layout.addLayout(status_layout)
        layout.addLayout(details_layout)
        layout.setStretch(1, 1)
        self.btn_cancel.clicked.connect(self.action_cancel)
        self.btn_pause.clicked.connect(self.action_pause_resume)
        self.btn_play.clicked.connect(self.action_play_file)
        self.btn_open.clicked.connect(self.action_open_folder)

    def eventFilter(self, watched, event):
        if watched in (self.title_label, self.thumb_label):
            event_type = event.type()
            if event_type == QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._drag_start_position = event.position().toPoint()
            elif event_type == QEvent.Type.MouseMove:
                if (
                    self._drag_start_position is not None
                    and event.buttons() & Qt.MouseButton.LeftButton
                    and (
                        event.position().toPoint() - self._drag_start_position
                    ).manhattanLength() >= QApplication.startDragDistance()
                ):
                    self._drag_start_position = None
                    self._start_queue_reorder_drag()
                    return True
            elif event_type == QEvent.Type.MouseButtonRelease:
                self._drag_start_position = None
        return super().eventFilter(watched, event)

    def _start_queue_reorder_drag(self):
        worker = getattr(self, "worker", None)
        if worker is None or getattr(worker, "is_cancelled", False):
            return
        if getattr(worker, "download_state", DownloadState.QUEUED) != DownloadState.QUEUED:
            return
        mime_data = QMimeData()
        mime_data.setText(str(id(worker)))
        drag = QDrag(self)
        drag.setMimeData(mime_data)
        drag.exec(Qt.DropAction.MoveAction)

    def create_icon_button(self, icon_path, tooltip):
        btn = QPushButton()
        icon = get_colored_icon(icon_path, self.theme_manager.get_theme_color())
        btn.setIcon(icon)
        btn.setIconSize(QSize(18, 18))
        btn.setToolTip(tooltip)
        btn.setFixedSize(32, 32)
        btn.setFlat(True)
        btn.setStyleSheet("""
            QPushButton { border-radius: 6px; border: none; background: transparent; }
            QPushButton:hover { background-color: rgba(128, 128, 128, 0.2); }
        """)
        return btn

    def update_progress(self, val):
        self.current_percent = val
        self.p_bar.setValue(val)

    def update_status(self, msg):
        """Display a localized message without inferring the worker's state."""
        if self.download_state == DownloadState.COMPLETED:
            return

        self.eta_seconds = 0
        self.status_label.setText(msg)
        self.right_status_label.clear()
        self.right_status_label.hide()
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def update_download_metrics(self, size_text, speed_text, eta_text, eta_seconds=0):
        """Display transfer metrics while retaining ETA as structured data."""
        self.eta_seconds = max(0, int(eta_seconds or 0))
        self.status_label.setObjectName("StatusLabelActive")
        self.status_label.setText(f"{size_text} • {self.current_percent}%")
        self.status_label.setToolTip(f"{size_text} • {self.current_percent}%")

        details = [value for value in (speed_text, eta_text) if value]
        self.right_status_label.setText(" | ".join(details))
        self.right_status_label.setVisible(bool(details))
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def update_download_state(self, state):
        """Render lifecycle state without inspecting the localized status text."""
        try:
            state = DownloadState(state)
        except (TypeError, ValueError):
            return

        self.download_state = state

        if state == DownloadState.COMPLETED:
            self.eta_seconds = 0
            self._show_completed_state()
            self.completion_reached.emit()
        elif state in {DownloadState.FAILED, DownloadState.CANCELLED}:
            self.eta_seconds = 0
            self._show_failed_state()
            if state == DownloadState.CANCELLED:
                self.status_label.setText(tr("status_cancelled"))
        elif state == DownloadState.PAUSED:
            self.eta_seconds = 0
            self.status_label.setObjectName("")
            self.status_label.setText(tr("status_paused"))
            self.right_status_label.clear()
            self.right_status_label.hide()
            self._set_status_icon("assets/icons/pause.svg", "#f59e0b")
        elif state in {DownloadState.PROCESSING, DownloadState.INSPECTING}:
            self.eta_seconds = 0
            self.status_label.setObjectName("StatusLabelActive")
            self.right_status_label.clear()
            self.right_status_label.hide()
            self._set_status_icon("assets/icons/hourglass.svg")
        elif state == DownloadState.DOWNLOADING:
            self.status_label.setObjectName("StatusLabelActive")
            self._set_status_icon("assets/icons/rocket.svg")
        elif state in {DownloadState.STARTING, DownloadState.RETRYING}:
            self.status_label.setObjectName("StatusLabelActive")
            self._set_status_icon("assets/icons/download.svg")
        elif state == DownloadState.QUEUED:
            self.eta_seconds = 0
            self.status_label.setObjectName("")
            self.status_icon_lbl.hide()
            self.current_status_icon_path = None
            self.right_status_label.clear()
            self.right_status_label.hide()

        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def _set_status_icon(self, icon_path, color=None):
        if color is None:
            color = self.theme_manager.get_accent_hex()
        self.status_icon_lbl.setPixmap(get_colored_icon(icon_path, color).pixmap(14, 14))
        self.status_icon_lbl.show()
        self.current_status_icon_path = icon_path

    def _show_completed_state(self):
        self.status_label.setObjectName("StatusLabelDone")
        self.btn_pause.hide()
        self.btn_cancel.hide()
        self.btn_reload.hide()
        self.btn_play.show()
        self.btn_open.show()
        self.right_status_label.clear()
        self.right_status_label.hide()

        self.status_label.setText(tr("status_done"))
        self._set_status_icon("assets/icons/check.svg", "#10b981")

    def set_completed_size(self, size_text):
        """Display the final file size supplied by the download workflow."""
        self.status_label.setText(f"{tr('status_done')} ({size_text})")

    def _show_failed_state(self):
        self.status_label.setObjectName("StatusLabelError")
        self.btn_pause.hide()
        self.btn_cancel.hide()
        self.btn_reload.show()
        self.btn_play.hide()
        self.btn_open.hide()
        self.right_status_label.clear()
        self.right_status_label.hide()
        self._set_status_icon("assets/icons/cancel.svg", "#ef4444")

    def update_icon_colors(self, icon_color):
        self.btn_pause.setIcon(
            get_colored_icon(
                "assets/icons/play.svg" if self._is_paused else "assets/icons/pause.svg", icon_color
            )
        )
        self.btn_cancel.setIcon(get_colored_icon("assets/icons/cancel.svg", icon_color))
        self.btn_reload.setIcon(get_colored_icon("assets/icons/restart.svg", icon_color))
        if hasattr(self, "btn_play"):
            self.btn_play.setIcon(get_colored_icon("assets/icons/play.svg", icon_color))
        self.btn_open.setIcon(get_colored_icon("assets/icons/folder-open.svg", icon_color))
        if getattr(self, "current_status_icon_path", None):
            self.status_icon_lbl.setPixmap(
                get_colored_icon(self.current_status_icon_path, icon_color).pixmap(14, 14)
            )

    def apply_cancelled_ui(self):
        """Update card controls to reflect a cancelled download."""
        self.status_label.setText(tr("status_cancelled"))
        self.btn_pause.hide()
        self.btn_cancel.hide()
        self.btn_reload.show()
        self._is_paused = False

    def apply_paused_ui(self, paused: bool):
        """Update card controls to reflect a paused or resumed download."""
        icon_color = self.theme_manager.get_theme_color()
        self._is_paused = bool(paused)
        if self._is_paused:
            self.btn_pause.setIcon(get_colored_icon("assets/icons/play.svg", icon_color))
            self.btn_pause.setToolTip(tr("tooltip_resume"))
            self.status_label.setText(tr("status_paused"))
        else:
            self.btn_pause.setIcon(get_colored_icon("assets/icons/pause.svg", icon_color))
            self.btn_pause.setToolTip(tr("tooltip_pause"))
            self.status_label.setText(tr("status_resuming"))

    def action_cancel(self):
        self.apply_cancelled_ui()
        if hasattr(self, "worker") and self.worker:
            self.worker.cancel()

    def action_pause_resume(self):
        if not self._is_paused:
            self.apply_paused_ui(True)
            if hasattr(self, "worker") and self.worker:
                self.worker.pause()
        else:
            self.apply_paused_ui(False)
            if hasattr(self, "worker") and self.worker:
                self.worker.resume()

    def action_play_file(self):
        from utils.platform import open_file_or_folder

        path = os.path.normpath(self.save_path)
        if os.path.exists(path):
            open_file_or_folder(path, select_file=False)
            return

        folder_path = os.path.dirname(path)
        base_path = os.path.splitext(path)[0]
        folder, base_name = os.path.split(base_path)
        target_prefix = base_name + "."
        possible_files = []
        if os.path.exists(folder):
            try:
                for entry in os.listdir(folder):
                    if entry.startswith(target_prefix) and not entry.lower().endswith(
                        (".srt", ".vtt", ".ass", ".lrc")
                    ):
                        possible_files.append(os.path.join(folder, entry))
            except Exception:
                pass

        if possible_files:
            open_file_or_folder(possible_files[0], select_file=False)
        elif os.path.exists(folder_path):
            open_file_or_folder(folder_path)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if hasattr(self, "btn_play") and self.btn_play.isVisible():
                self.action_play_file()
                return
            elif self.save_path and os.path.exists(self.save_path):
                self.action_open_folder()
                return
        super().mouseDoubleClickEvent(event)

    def action_open_folder(self):
        from utils.platform import open_file_or_folder

        path = os.path.normpath(self.save_path)
        if os.path.exists(path):
            open_file_or_folder(path, select_file=True)
            return

        folder_path = os.path.dirname(path)
        base_path = os.path.splitext(path)[0]
        folder, base_name = os.path.split(base_path)
        target_prefix = base_name + "."
        possible_files = []
        if os.path.exists(folder):
            try:
                for entry in os.listdir(folder):
                    if entry.startswith(target_prefix) and not entry.lower().endswith(
                        (".srt", ".vtt", ".ass", ".lrc")
                    ):
                        possible_files.append(os.path.join(folder, entry))
            except Exception:
                pass

        if possible_files:
            open_file_or_folder(possible_files[0], select_file=True)
        elif os.path.exists(folder_path):
            open_file_or_folder(folder_path)
        else:
            self.status_label.setText(tr("file_deleted_or_moved"))

    def reset_for_retry(self):
        """Resets the UI card state to waiting/retry state."""
        self.download_state = DownloadState.QUEUED
        self.eta_seconds = 0
        self.status_label.setText(tr("status_waiting_queue"))
        self.status_icon_lbl.hide()
        self.current_status_icon_path = None
        self.right_status_label.clear()
        self.right_status_label.hide()
        self.p_bar.setValue(0)
        self.btn_reload.hide()
        self.btn_open.hide()
        if hasattr(self, "btn_play"):
            self.btn_play.hide()
        self.btn_pause.setToolTip(tr("tooltip_pause"))
        self.btn_pause.show()
        self.btn_cancel.show()

    def attach_worker(self, worker):
        """Connects worker signals to card slots and sets current worker."""
        self.set_worker(worker)

    def _disconnect_worker_signals(self):
        """Disconnect only signal connections previously created by this card."""
        for connection in self._worker_connections:
            QObject.disconnect(connection)
        self._worker_connections.clear()

    def set_worker(self, worker):
        """Attach a worker without duplicate connections or unsafe slot disconnects."""
        if getattr(self, "worker", None) is worker:
            return

        self._disconnect_worker_signals()
        self.worker = worker

        signal_slots = (
            ("progress_signal", self.update_progress),
            ("status_signal", self.update_status),
            ("finished_signal", self.set_save_path),
            ("progress_details_signal", self.update_download_metrics),
            ("download_state_changed", self.update_download_state),
        )
        for signal_name, slot in signal_slots:
            signal = getattr(worker, signal_name, None)
            if signal is not None:
                self._worker_connections.append(signal.connect(slot))

        initial_state = getattr(worker, "download_state", None)
        if initial_state is not None:
            self.update_download_state(initial_state)

        metadata_signal = getattr(worker, "metadata_loaded_signal", None)
        if metadata_signal is not None:
            self._worker_connections.append(
                metadata_signal.connect(self.update_metadata)
            )

        thumbnail_signal = getattr(worker, "thumb_loaded_signal", None)
        if not getattr(self, "has_real_thumbnail", False) and thumbnail_signal is not None:
            self._worker_connections.append(
                thumbnail_signal.connect(self.update_thumbnail_from_bytes)
            )
            worker.needs_thumbnail = True

    def update_metadata(self, title, duration=""):
        if title:
            self.title_label.setText(title)
            self.title_label.setToolTip(f"{title}\n{tr('queue_drag_hint')}")
        if duration:
            self.duration = duration

    def update_thumbnail_from_bytes(self, image_data):
        if image_data:
            from PySide6.QtGui import QPixmap

            pixmap = QPixmap()
            if pixmap.loadFromData(image_data):
                scaled_thumb = pixmap.scaled(
                    120,
                    70,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                )
                self.thumb_label.setPixmap(scaled_thumb)
                self.thumb_label.setStyleSheet("")  # Clear placeholder background
                self.has_real_thumbnail = True

    def set_save_path(self, path):
        self.save_path = path
