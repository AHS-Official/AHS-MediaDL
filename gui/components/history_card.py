"""History card widget, selection and swipe interactions."""

import html
import os

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
)

from gui.components.common import ElidedLabel
from gui.icons import get_colored_icon
from utils.locales import tr


class HistoryCard(QFrame):
    selection_changed = Signal()
    request_selection_mode = Signal(object)
    request_delete = Signal(object)
    request_details = Signal(object)

    def __init__(
        self,
        title,
        url,
        media_type,
        date_str="",
        thumb_path="",
        save_path="",
        duration="",
        size="",
        main_app=None,
        status="completed",
        error_message="",
    ):
        super().__init__()
        self.url = url
        self.media_type = media_type
        self.thumb_path = thumb_path
        self.save_path = save_path
        self.duration = duration
        self.size = size
        self.status = status if status in {"completed", "failed", "cancelled"} else "completed"
        self.error_message = error_message or ""
        self.main_app = main_app
        self.theme_manager = getattr(main_app, "theme_manager", None)
        if self.theme_manager is None:
            raise ValueError("HistoryCard requires a theme manager")
        self.selection_mode = False

        self._press_pos = None
        self._start_x = 0
        self._is_swiping = False
        self._current_x = 0
        self.MAX_SWIPE = 95

        self.item_data = {
            "title": title,
            "url": url,
            "type": media_type,
            "date": date_str,
            "thumb_path": thumb_path,
            "save_path": save_path,
            "duration": duration,
            "size": size,
            "status": self.status,
            "error_message": self.error_message,
        }

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFrameShadow(QFrame.Shadow.Raised)
        self.setMinimumHeight(75)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

        # 1. Background Action Frame (Holds revealed quick action buttons)

        self.bg_frame = QFrame(self)
        self.bg_frame.setStyleSheet("background-color: #0f172a; border-radius: 8px;")
        bg_layout = QHBoxLayout(self.bg_frame)
        bg_layout.setContentsMargins(10, 8, 10, 8)
        bg_layout.setSpacing(8)

        self.btn_swipe_redownload = QPushButton()
        self.btn_swipe_redownload.setFixedSize(36, 36)
        self.btn_swipe_redownload.setToolTip(tr("ctx_redownload"))
        self.btn_swipe_redownload.setIcon(get_colored_icon("assets/icons/restart.svg", "#ffffff"))
        self.btn_swipe_redownload.setIconSize(QSize(18, 18))
        self.btn_swipe_redownload.setStyleSheet("""
            QPushButton {
                background-color: #3b82f6; border-radius: 8px; border: none;
            }
            QPushButton:hover { background-color: #2563eb; }
        """)
        self.btn_swipe_redownload.clicked.connect(self.action_redownload)

        self.btn_swipe_delete = QPushButton()
        self.btn_swipe_delete.setFixedSize(36, 36)
        self.btn_swipe_delete.setToolTip(tr("ctx_delete"))
        self.btn_swipe_delete.setIcon(get_colored_icon("assets/icons/trash.svg", "#ffffff"))
        self.btn_swipe_delete.setIconSize(QSize(18, 18))
        self.btn_swipe_delete.setStyleSheet("""
            QPushButton {
                background-color: #ef4444; border-radius: 8px; border: none;
            }
            QPushButton:hover { background-color: #dc2626; }
        """)
        self.btn_swipe_delete.clicked.connect(
            lambda checked=False, obj=self: obj.request_delete.emit(obj)
        )

        # Swipe logic:
        # In LTR, stretch pushes buttons to the right. Card swipes left to reveal.
        # In RTL, stretch pushes buttons to the left. Card swipes right to reveal.
        bg_layout.addStretch()
        bg_layout.addWidget(self.btn_swipe_redownload)
        bg_layout.addWidget(self.btn_swipe_delete)

        # Hide background actions by default to prevent any bleeding
        self.bg_frame.hide()

        # 2. Foreground Content Frame (Holds main card UI)
        self.content_frame = QFrame(self)
        self.content_frame.setObjectName("CardContentFrame")
        layout = QHBoxLayout(self.content_frame)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        # Checkbox for selection mode
        self.checkbox = QCheckBox(self.content_frame)
        self.checkbox.setFixedSize(22, 22)
        self.checkbox.hide()
        self.checkbox.stateChanged.connect(self._on_check_changed)
        layout.addWidget(self.checkbox)

        self.thumb_lbl = QLabel()
        self.thumb_label = self.thumb_lbl  # Alias for compatibility
        self.thumb_lbl.setFixedSize(96, 54)
        self.thumb_lbl.setStyleSheet(
            "border-radius: 6px; background-color: #1a2035; border: 1px solid #1e293b;"
        )
        self.thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        from PySide6.QtGui import QPixmap

        icon_file = "assets/icons/video.svg" if media_type == "video" else "assets/icons/music.svg"
        icon_pixmap = get_colored_icon(icon_file, "#ffffff").pixmap(20, 20)

        if thumb_path and os.path.exists(thumb_path):
            pix = QPixmap(thumb_path)
            if not pix.isNull():
                scaled_pix = pix.scaled(
                    96,
                    54,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.FastTransformation,
                )
                final_pix = QPixmap(96, 54)
                final_pix.fill(Qt.GlobalColor.transparent)
                painter = QPainter(final_pix)
                painter.drawPixmap(0, 0, scaled_pix)
                painter.fillRect(0, 0, 96, 54, QColor(0, 0, 0, 80))
                icon_x = (96 - 20) // 2
                icon_y = (54 - 20) // 2
                painter.drawPixmap(icon_x, icon_y, icon_pixmap)
                painter.end()
                self.thumb_lbl.setPixmap(final_pix)
            else:
                self.thumb_lbl.setPixmap(
                    get_colored_icon(icon_file, self.theme_manager.get_theme_color()).pixmap(24, 24)
                )
        else:
            self.thumb_lbl.setPixmap(
                get_colored_icon(icon_file, self.theme_manager.get_theme_color()).pixmap(24, 24)
            )

        layout.addWidget(self.thumb_lbl)

        details_layout = QVBoxLayout()
        details_layout.setSpacing(4)
        self.title_label = ElidedLabel(title)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        details_layout.addWidget(self.title_label)

        sub_layout = QHBoxLayout()
        sub_layout.setSpacing(8)
        info_text = f"{tr('download_date_lbl')}: {date_str}" if date_str else ""
        info_lbl = QLabel(info_text)
        info_lbl.setStyleSheet("color: gray; font-size: 11px;")
        sub_layout.addWidget(info_lbl)

        if date_str:
            bullet_lbl = QLabel("•")
            bullet_lbl.setStyleSheet("color: gray; font-size: 11px;")
            sub_layout.addWidget(bullet_lbl)

        status_keys = {
            "completed": "history_status_completed",
            "failed": "history_status_failed",
            "cancelled": "history_status_cancelled",
        }
        self.status_label = QLabel(tr(status_keys[self.status]))
        status_color = {
            "completed": "#16a34a",
            "failed": "#dc2626",
            "cancelled": "#d97706",
        }[self.status]
        self.status_label.setStyleSheet(
            f"color: {status_color}; font-size: 11px; font-weight: 600;"
        )
        self.status_label.setToolTip(self.error_message)
        sub_layout.addWidget(self.status_label)

        status_bullet = QLabel("•")
        status_bullet.setStyleSheet("color: gray; font-size: 11px;")
        sub_layout.addWidget(status_bullet)

        url_lbl = QLabel()
        safe_url = html.escape(url, quote=True)
        url_lbl.setText(
            f'<a href="{safe_url}" style="color: {self.theme_manager.get_accent_hex()}; text-decoration: none;">{tr("source_link")}</a>'
        )
        url_lbl.setOpenExternalLinks(True)
        url_lbl.setStyleSheet("font-size: 11px;")
        sub_layout.addWidget(url_lbl)

        sub_layout.addStretch()
        details_layout.addLayout(sub_layout)
        layout.addLayout(details_layout)
        layout.setStretch(2, 1)

        # Single primary Play button
        self.btn_play = QPushButton()
        self.btn_play.setToolTip(tr("ctx_play_file"))
        self.btn_play.setFixedSize(36, 36)
        self.btn_play.setFlat(True)
        self.btn_play.setIcon(
            get_colored_icon("assets/icons/play.svg", self.theme_manager.get_theme_color())
        )
        self.btn_play.setIconSize(QSize(20, 20))
        self.btn_play.clicked.connect(self.action_open_file)

        if self.status != "completed" or not self.save_path or not os.path.exists(self.save_path):
            self.btn_play.setEnabled(False)
            self.btn_play.setToolTip(
                tr("file_deleted_or_moved")
                if self.status == "completed"
                else tr("history_unavailable_file")
            )

        layout.addWidget(self.btn_play)
        self.update_card_style()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        new_size = (self.width(), self.height())
        # نحدث الجيومتري بس لو الحجم اتغير فعلاً
        if getattr(self, "_last_resize", None) != new_size:
            self._last_resize = new_size
            self.bg_frame.setGeometry(0, 0, self.width(), self.height())
            self.content_frame.setGeometry(self._current_x, 0, self.width(), self.height())

    def set_selection_mode(self, enabled):
        self.selection_mode = enabled
        if enabled:
            self.close_swipe(animated=False)
            self.checkbox.show()
        else:
            self.checkbox.setChecked(False)
            self.checkbox.hide()
        self.update_card_style()

    def retranslate_ui(self):
        """Refresh the visible history outcome label after a language change."""
        status_keys = {
            "completed": "history_status_completed",
            "failed": "history_status_failed",
            "cancelled": "history_status_cancelled",
        }
        if hasattr(self, "status_label"):
            self.status_label.setText(tr(status_keys[self.status]))
            self.status_label.setToolTip(self.error_message)

    def is_selected(self):
        return self.checkbox.isChecked()

    def set_selected(self, selected):
        self.checkbox.setChecked(selected)
        self.update_card_style()

    def _on_check_changed(self, state):
        self.update_card_style()
        self.selection_changed.emit()

    def update_icon_colors(self, icon_color=None):
        if not icon_color:
            icon_color = self.theme_manager.get_theme_color()
        icon_file = (
            "assets/icons/video.svg"
            if getattr(self, "media_type", "video") == "video"
            else "assets/icons/music.svg"
        )
        if not self.thumb_path or not os.path.exists(self.thumb_path):
            self.thumb_lbl.setPixmap(get_colored_icon(icon_file, icon_color).pixmap(QSize(24, 24)))
        if hasattr(self, "btn_play"):
            self.btn_play.setIcon(get_colored_icon("assets/icons/play.svg", icon_color))
        if hasattr(self, "btn_swipe_redownload"):
            self.btn_swipe_redownload.setIcon(
                get_colored_icon("assets/icons/restart.svg", "#ffffff")
            )
        if hasattr(self, "btn_swipe_delete"):
            self.btn_swipe_delete.setIcon(get_colored_icon("assets/icons/trash.svg", "#ffffff"))
        if not getattr(self, "has_real_thumbnail", False):
            _dark = self.theme_manager.is_dark()
            is_audio = False
            if self.save_path:
                ext = os.path.splitext(self.save_path)[1].lower()
                if ext in [".mp3", ".m4a", ".opus", ".wav", ".flac"]:
                    is_audio = True
            icon_file = "assets/icons/music.svg" if is_audio else "assets/icons/video.svg"
            _icon_color = "#f1f5f9" if _dark else "#0f172a"
            _bg_color = "#111827" if _dark else "#f1f5f9"
            self.thumb_lbl.setPixmap(get_colored_icon(icon_file, _icon_color).pixmap(QSize(36, 36)))
            self.thumb_lbl.setStyleSheet(f"background-color: {_bg_color}; border-radius: 8px;")
        self.update_card_style()

    def update_card_style(self):
        from utils.theme import hex_to_rgb

        acc_hex = self.theme_manager.get_accent_hex()
        rgb = hex_to_rgb(acc_hex)

        is_dark = self.theme_manager.is_dark()

        if is_dark:
            bg_card = "#1e293b"
            bg_card_hover = "#26354a"
            border_color = "#334155"
            bg_card_selected = "#1c2b42"
            bg_card_selected_hover = "#233756"
            text_color = "#f8fafc"
            bg_swipe = "#0f172a"
            btn_bg = "rgba(255, 255, 255, 0.06)"
            btn_border = "rgba(255, 255, 255, 0.12)"
        else:
            bg_card = "#ffffff"
            bg_card_hover = "#f8fafc"
            border_color = "#cbd5e1"
            bg_card_selected = "#dbeafe"
            bg_card_selected_hover = "#bfdbfe"
            text_color = "#1e293b"
            bg_swipe = "#e2e8f0"
            btn_bg = "rgba(0, 0, 0, 0.04)"
            btn_border = "rgba(0, 0, 0, 0.08)"

        if hasattr(self, "bg_frame") and self.bg_frame:
            self.bg_frame.setStyleSheet(f"background-color: {bg_swipe}; border-radius: 8px;")

        if hasattr(self, "title_label") and self.title_label:
            self.title_label.setStyleSheet(f"color: {text_color}; font-weight: bold;")

        if hasattr(self, "btn_play") and self.btn_play:
            self.btn_play.setStyleSheet(f"""
                QPushButton {{
                    border-radius: 8px;
                    border: 1px solid {btn_border};
                    background-color: {btn_bg};
                }}
                QPushButton:hover {{
                    background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.25);
                    border: 1.5px solid {acc_hex};
                }}
                QPushButton:disabled {{
                    background-color: transparent;
                    border: 1px solid {border_color};
                }}
            """)

        if self.is_selected():
            self.content_frame.setStyleSheet(f"""
                QFrame#CardContentFrame {{
                    background-color: {bg_card_selected};
                    border: 2px solid {acc_hex};
                    border-radius: 10px;
                }}
                QFrame#CardContentFrame:hover {{
                    background-color: {bg_card_selected_hover};
                    border: 2px solid {acc_hex};
                }}
            """)
        else:
            self.content_frame.setStyleSheet(f"""
                QFrame#CardContentFrame {{
                    background-color: {bg_card};
                    border: 1px solid {border_color};
                    border-radius: 10px;
                }}
                QFrame#CardContentFrame:hover {{
                    background-color: {bg_card_hover};
                    border: 1px solid rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.45);
                }}
            """)

    def animate_swipe(self, target_x):
        self._current_x = target_x
        if target_x != 0:
            self.bg_frame.show()

        anim = QPropertyAnimation(self.content_frame, b"pos", self)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        anim.setStartValue(self.content_frame.pos())
        anim.setEndValue(QPoint(target_x, 0))
        if target_x == 0:
            anim.finished.connect(self.bg_frame.hide)
        anim.start()
        self._current_anim = anim

    def close_swipe(self, animated=True):
        if animated:
            self.animate_swipe(0)
        else:
            self._current_x = 0
            self.content_frame.move(0, 0)
            self.bg_frame.hide()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._start_x = self.content_frame.x()
            self._is_swiping = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press_pos and not self.selection_mode:
            curr_pos = event.globalPosition().toPoint()
            dx = curr_pos.x() - self._press_pos.x()

            if abs(dx) > 6:
                self._is_swiping = True

            if self._is_swiping:
                is_rtl = QApplication.isRightToLeft()

                # Clamp swipe offset based on direction towards sidebar
                if is_rtl:
                    # Swiping right towards sidebar
                    new_x = max(0, min(self.MAX_SWIPE, self._start_x + dx))
                else:
                    # Swiping left towards sidebar
                    new_x = min(0, max(-self.MAX_SWIPE, self._start_x + dx))

                if new_x != 0:
                    self.bg_frame.show()

                self._current_x = new_x
                self.content_frame.move(new_x, 0)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._press_pos and event.button() == Qt.MouseButton.LeftButton:
            if self._is_swiping:
                is_rtl = QApplication.isRightToLeft()

                curr_offset = abs(self.content_frame.x())
                if curr_offset > self.MAX_SWIPE / 2.5:
                    target_x = self.MAX_SWIPE if is_rtl else -self.MAX_SWIPE
                    self.animate_swipe(target_x)
                else:
                    self.animate_swipe(0)

                self._press_pos = None
                self._is_swiping = False
                return

            self._press_pos = None

            # Click handling
            if self.selection_mode:
                self.checkbox.setChecked(not self.checkbox.isChecked())
                return
            elif self.content_frame.x() != 0:
                self.animate_swipe(0)
                return

        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.selection_mode:
            if self.save_path and os.path.exists(self.save_path):
                self.action_open_file()
                return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)

        # 1. Play file
        play_action = QAction(
            get_colored_icon("assets/icons/play.svg", self.theme_manager.get_theme_color()),
            tr("ctx_play_file"),
            self,
        )
        file_exists = bool(self.save_path and os.path.exists(self.save_path))
        play_action.setEnabled(file_exists)
        play_action.triggered.connect(self.action_open_file)
        menu.addAction(play_action)

        # 2. Redownload
        redownload_action = QAction(
            get_colored_icon("assets/icons/restart.svg", self.theme_manager.get_theme_color()),
            tr("ctx_redownload"),
            self,
        )
        redownload_action.triggered.connect(self.action_redownload)
        menu.addAction(redownload_action)

        # 3. Details
        details_action = QAction(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()),
            tr("ctx_details"),
            self,
        )
        details_action.triggered.connect(
            lambda checked=False, obj=self: obj.request_details.emit(obj)
        )
        menu.addAction(details_action)

        menu.addSeparator()

        # 4. Select
        select_action = QAction(
            get_colored_icon("assets/icons/check.svg", self.theme_manager.get_theme_color()),
            tr("ctx_select"),
            self,
        )
        select_action.triggered.connect(
            lambda checked=False, obj=self: obj.request_selection_mode.emit(obj)
        )
        menu.addAction(select_action)

        # 5. Delete
        delete_action = QAction(
            get_colored_icon("assets/icons/trash.svg", "#ef4444"), tr("ctx_delete"), self
        )
        delete_action.triggered.connect(
            lambda checked=False, obj=self: obj.request_delete.emit(obj)
        )
        menu.addAction(delete_action)

        menu.exec(event.globalPos())

    def action_open_file(self):
        if self.save_path and os.path.exists(self.save_path):
            from utils.platform import open_file_or_folder

            open_file_or_folder(self.save_path)

    def action_redownload(self):
        if self.main_app and self.url:
            self.main_app.system_controller.handle_incoming_url(self.url)
