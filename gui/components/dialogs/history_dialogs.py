"""Dialogs used by the download history page."""

import os
import subprocess
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from gui.icons import get_colored_icon
from utils.locales import tr
from utils.theme import hex_to_rgb


class DeleteConfirmDialog(QDialog):
    """نافذة تأكيد مخصصة للاختيار بين حذف السجل فقط أو حذف السجل مع الملف الأصلي من القرص."""

    def __init__(self, count=1, parent=None, theme_manager=None):
        super().__init__(parent)
        if theme_manager is None:
            raise ValueError("DeleteConfirmDialog requires a theme manager")
        self.theme_manager = theme_manager
        self.count = count
        self.delete_files = False
        self.confirmed = False
        self.setWindowTitle(tr("delete_dialog_title"))
        self.setFixedWidth(420)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)

        is_dark = self.theme_manager.is_dark()

        bg_color = "#17223a" if is_dark else "#ffffff"
        border_color = "#1e293b" if is_dark else "#e2e8f0"
        text_color = "#f8fafc" if is_dark else "#0f172a"
        text_secondary = "#94a3b8" if is_dark else "#64748b"

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 12px;
            }}
            QLabel {{
                color: {text_color};
                border: none;
                background: transparent;
            }}
            QPushButton {{
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: bold;
                font-size: 13px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # Header Icon + Title
        header_layout = QHBoxLayout()
        header_layout.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_colored_icon("assets/icons/trash.svg", "#ef4444").pixmap(28, 28))
        header_layout.addWidget(icon_lbl)

        title_lbl = QLabel(tr("delete_dialog_title"))
        t_font = title_lbl.font()
        t_font.setBold(True)
        t_font.setPointSize(t_font.pointSize() + 2)
        title_lbl.setFont(t_font)
        header_layout.addWidget(title_lbl)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        # Message Body
        msg_text = tr("delete_dialog_msg").format(count=count)
        body_lbl = QLabel(msg_text)
        body_lbl.setWordWrap(True)
        body_lbl.setStyleSheet(f"color: {text_secondary}; font-size: 13px;")
        layout.addWidget(body_lbl)

        # Action Buttons
        btns_layout = QVBoxLayout()
        btns_layout.setSpacing(10)

        # Option 1: Delete history only
        self.btn_hist_only = QPushButton(tr("btn_delete_history_only"))
        if is_dark:
            self.btn_hist_only.setStyleSheet("""
                QPushButton { background-color: #1e293b; color: #f8fafc; border: 1px solid #334155; }
                QPushButton:hover { background-color: #334155; border-color: #475569; }
            """)
        else:
            self.btn_hist_only.setStyleSheet("""
                QPushButton { background-color: #f1f5f9; color: #0f172a; border: 1px solid #cbd5e1; }
                QPushButton:hover { background-color: #e2e8f0; border-color: #94a3b8; }
            """)
        self.btn_hist_only.clicked.connect(self._on_hist_only)
        btns_layout.addWidget(self.btn_hist_only)

        # Option 2: Delete history and file
        self.btn_hist_and_file = QPushButton(tr("btn_delete_history_and_file"))
        self.btn_hist_and_file.setStyleSheet("""
            QPushButton { background-color: #ef4444; color: #ffffff; border: none; }
            QPushButton:hover { background-color: #dc2626; }
        """)
        self.btn_hist_and_file.clicked.connect(self._on_hist_and_file)
        btns_layout.addWidget(self.btn_hist_and_file)

        # Option 3: Cancel
        self.btn_cancel = QPushButton(tr("btn_cancel_selection"))
        if is_dark:
            self.btn_cancel.setStyleSheet("""
                QPushButton { background-color: transparent; color: #94a3b8; border: 1px solid transparent; }
                QPushButton:hover { color: #f8fafc; background-color: rgba(255, 255, 255, 0.05); }
            """)
        else:
            self.btn_cancel.setStyleSheet("""
                QPushButton { background-color: transparent; color: #64748b; border: 1px solid transparent; }
                QPushButton:hover { color: #0f172a; background-color: rgba(0, 0, 0, 0.05); }
            """)
        self.btn_cancel.clicked.connect(self.reject)
        btns_layout.addWidget(self.btn_cancel)

        layout.addLayout(btns_layout)

    def _on_hist_only(self):
        self.confirmed = True
        self.delete_files = False
        self.accept()

    def _on_hist_and_file(self):
        self.confirmed = True
        self.delete_files = True
        self.accept()


class DetailsDialog(QDialog):
    """نافذة أنيقة تعرض كافة تفاصيل العنصر المحمّل (الصورة، العنوان، الحجم، الرابط، المسار)."""

    def __init__(self, item_data, parent=None, theme_manager=None):
        super().__init__(parent)
        if theme_manager is None:
            raise ValueError("DetailsDialog requires a theme manager")
        self.theme_manager = theme_manager
        self.item_data = item_data
        self.setWindowTitle(tr("details_dialog_title"))
        self.setFixedWidth(540)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)

        acc = self.theme_manager.get_accent_hex()
        rgb = hex_to_rgb(acc)
        is_dark = self.theme_manager.is_dark()

        bg_color = "#0f172a" if is_dark else "#ffffff"
        border_color = "#1e293b" if is_dark else "#e2e8f0"
        text_color = "#f8fafc" if is_dark else "#0f172a"
        text_secondary = "#94a3b8" if is_dark else "#64748b"
        container_bg = "#1e293b" if is_dark else "#f8fafc"
        btn_bg = "#334155" if is_dark else "#e2e8f0"
        btn_border = "#475569" if is_dark else "#cbd5e1"

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 12px;
            }}
            QLabel {{
                color: {text_color};
                border: none;
                background: transparent;
            }}
            QPushButton {{
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: bold;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # Header Area
        top_layout = QHBoxLayout()
        top_layout.setSpacing(10)

        info_icon_lbl = QLabel()
        info_icon_lbl.setPixmap(get_colored_icon("assets/icons/info.svg", acc).pixmap(24, 24))
        top_layout.addWidget(info_icon_lbl)

        title_lbl = QLabel(tr("details_dialog_title"))
        t_font = title_lbl.font()
        t_font.setBold(True)
        t_font.setPointSize(t_font.pointSize() + 3)
        title_lbl.setFont(t_font)
        title_lbl.setStyleSheet(f"color: {acc}; border: none; background: transparent;")
        top_layout.addWidget(title_lbl)

        top_layout.addStretch()

        # Media Type Badge
        media_type = item_data.get("type", "video")
        type_str = tr("badge_video") if media_type == "video" else tr("badge_audio")
        badge_lbl = QLabel(type_str)
        badge_color = acc
        b_rgb = hex_to_rgb(badge_color)
        badge_lbl.setStyleSheet(f"""
            background-color: rgba({b_rgb[0]}, {b_rgb[1]}, {b_rgb[2]}, 0.15);
            color: {badge_color};
            border: 1px solid rgba({b_rgb[0]}, {b_rgb[1]}, {b_rgb[2]}, 0.3);
            border-radius: 6px;
            padding: 3px 10px;
            font-size: 11px;
            font-weight: bold;
        """)
        top_layout.addWidget(badge_lbl)
        layout.addLayout(top_layout)

        # Thumbnail Preview Box
        thumb_path = item_data.get("thumb_path", "")
        preview_frame = QFrame()
        preview_frame.setObjectName("PreviewFrame")
        preview_frame.setStyleSheet(f"""
            QFrame#PreviewFrame {{
                background-color: {container_bg};
                border-radius: 10px;
                border: none;
            }}
            QLabel {{ border: none; background: transparent; }}
        """)
        p_layout = QHBoxLayout(preview_frame)
        p_layout.setContentsMargins(12, 12, 12, 12)
        p_layout.setSpacing(14)

        thumb_lbl = QLabel()
        thumb_lbl.setFixedSize(120, 68)
        thumb_lbl.setStyleSheet(f"border-radius: 6px; background-color: {bg_color}; border: none;")
        thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        from PySide6.QtGui import QColor, QPainter, QPixmap

        icon_file = "assets/icons/video.svg" if media_type == "video" else "assets/icons/music.svg"
        if thumb_path and os.path.exists(thumb_path):
            pix = QPixmap(thumb_path)
            if not pix.isNull():
                scaled_pix = pix.scaled(
                    120,
                    68,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                final_pix = QPixmap(120, 68)
                final_pix.fill(Qt.GlobalColor.transparent)
                painter = QPainter(final_pix)
                painter.drawPixmap(0, 0, scaled_pix)
                painter.fillRect(0, 0, 120, 68, QColor(0, 0, 0, 80))
                icon_pixmap = get_colored_icon(icon_file, "#ffffff").pixmap(24, 24)
                painter.drawPixmap((120 - 24) // 2, (68 - 24) // 2, icon_pixmap)
                painter.end()
                thumb_lbl.setPixmap(final_pix)
            else:
                thumb_lbl.setPixmap(
                    get_colored_icon(icon_file, self.theme_manager.get_theme_color()).pixmap(28, 28)
                )
        else:
            thumb_lbl.setPixmap(
                get_colored_icon(icon_file, self.theme_manager.get_theme_color()).pixmap(28, 28)
            )

        p_layout.addWidget(thumb_lbl)

        from gui.components.common import MultiLineElidedLabel

        title_box = MultiLineElidedLabel(item_data.get("title", tr("unknown_title")))
        tb_font = title_box.font()
        tb_font.setBold(True)
        tb_font.setPointSize(tb_font.pointSize() + 1)
        title_box.setFont(tb_font)
        title_box.setStyleSheet(f"color: {text_color}; border: none; background: transparent;")
        p_layout.addWidget(title_box, 1)

        layout.addWidget(preview_frame)

        # Detail Rows Container
        details_container = QFrame()
        details_container.setObjectName("DetailsContainer")
        details_container.setStyleSheet(f"""
            QFrame#DetailsContainer {{
                background-color: {container_bg};
                border-radius: 10px;
                border: none;
            }}
            QLabel {{ border: none; background: transparent; }}
        """)
        dc_layout = QVBoxLayout(details_container)
        dc_layout.setContentsMargins(16, 16, 16, 16)
        dc_layout.setSpacing(12)

        def add_row(label_text, value_text, copy_btn=False, open_btn=False, action_fn=None):
            row = QHBoxLayout()
            row.setSpacing(10)
            lbl = QLabel(f"<b>{label_text}:</b>")
            lbl.setStyleSheet(
                f"color: {text_secondary}; font-size: 12px; border: none; background: transparent;"
            )
            lbl.setFixedWidth(110)
            row.addWidget(lbl)

            val = QLabel(value_text)
            val.setWordWrap(True)
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            val.setStyleSheet(
                f"color: {text_color}; font-size: 12px; border: none; background: transparent;"
            )
            row.addWidget(val, 1)

            if copy_btn:
                btn_c = QPushButton(tr("details_copy_link"))
                btn_c.setIcon(get_colored_icon("assets/icons/clipboard.svg", acc))
                btn_c.setIconSize(QSize(15, 15))
                btn_c.setStyleSheet(f"""
                    QPushButton {{
                        background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.2);
                        color: {acc}; border: 1px solid rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.4);
                    }}
                    QPushButton:hover {{ background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.35); }}
                """)
                if action_fn:
                    btn_c.clicked.connect(action_fn)
                row.addWidget(btn_c)

            if open_btn:
                btn_o = QPushButton(tr("details_open_folder"))
                btn_o.setIcon(get_colored_icon("assets/icons/folder-open.svg", "#ffffff"))
                btn_o.setIconSize(QSize(15, 15))
                btn_o.setStyleSheet(f"""
                    QPushButton {{ background-color: {btn_bg}; color: {text_color}; border: 1px solid {btn_border}; }}
                    QPushButton:hover {{ background-color: {btn_border}; }}
                """)
                if action_fn:
                    btn_o.clicked.connect(action_fn)
                row.addWidget(btn_o)

            dc_layout.addLayout(row)

        if item_data.get("date"):
            add_row(tr("details_date"), item_data.get("date"))
        if item_data.get("size"):
            add_row(tr("details_size"), item_data.get("size"))
        if item_data.get("duration"):
            add_row(tr("details_duration"), item_data.get("duration"))

        url = item_data.get("url", "")
        if url:
            add_row(tr("details_source_link"), url, copy_btn=True, action_fn=self._copy_link)

        save_path = item_data.get("save_path", "")
        if save_path:
            add_row(tr("details_save_path"), save_path, open_btn=True, action_fn=self._open_folder)

        layout.addWidget(details_container)

        # Footer Area
        footer_layout = QHBoxLayout()
        footer_layout.addStretch()

        btn_cancel = QPushButton(tr("btn_cancel_selection"))
        btn_cancel.setFixedSize(110, 36)
        btn_cancel.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_bg};
                color: {text_color};
                border: 1px solid {btn_border};
                border-radius: 8px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {btn_border}; }}
        """)
        btn_cancel.clicked.connect(self.reject)
        footer_layout.addWidget(btn_cancel)

        layout.addLayout(footer_layout)

    def _copy_link(self):
        url = self.item_data.get("url", "")
        if url:
            QApplication.clipboard().setText(url)
            if hasattr(self.parent(), "main_app") and hasattr(
                self.parent().main_app, "show_notification"
            ):
                self.parent().main_app.show_notification(
                    tr("details_copy_link"), tr("details_link_copied")
                )

    def _open_folder(self):
        save_path = self.item_data.get("save_path", "")
        if save_path and os.path.exists(save_path):
            folder_path = os.path.dirname(os.path.normpath(save_path))
            if sys.platform == "win32":
                os.startfile(folder_path)
            elif sys.platform == "linux":
                subprocess.Popen(["xdg-open", folder_path])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder_path])
