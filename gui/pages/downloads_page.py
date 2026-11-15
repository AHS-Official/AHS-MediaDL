"""
downloads_page.py
─────────────────
صفحة التنزيلات الحديثة لـ AHS-MediaDL:
  - شريط تحكم علوي حديث يضم عداد التحميلات وسرعة التحميل الجماعية وأزرار التحكم.
  - قائمة بطاقات التنزيل النشطة والمنتهية.
  - شاشة فارغة تفاعلية ذكية مع كشف الحافظة وزر التحميل السريع.
"""

import os
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QScrollArea, QLabel, QFrame, QApplication
)
from PyQt6.QtCore import Qt, QSize, QTimer
from gui.components.cards import DownloadCard
from gui.components.common import EmptyStateWidget
from utils.locales import tr
from utils.helpers import get_colored_icon, get_current_theme_color
from utils.theme import get_accent_hex, hex_to_rgb
from utils.download_state import is_download_card_finished


class DownloadsPage(QWidget):

    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self._cached_clipboard_url = ""
        self._is_pausing_all = True
        self.initUI()

    def initUI(self):
        queue_layout = QVBoxLayout(self)
        queue_layout.setContentsMargins(16, 8, 16, 12)
        queue_layout.setSpacing(10)

        # ── 1. Top Summary Header & Control Toolbar ───────────────────────────
        self.top_toolbar = QFrame(self)
        self.top_toolbar.setObjectName("DownloadsTopToolbar")
        self.top_toolbar.setFixedHeight(48)
        toolbar_layout = QHBoxLayout(self.top_toolbar)
        toolbar_layout.setContentsMargins(14, 6, 14, 6)
        toolbar_layout.setSpacing(10)

        # Left: Queue Title / Count Badge & Total Speed Badge
        self.lbl_queue_title = QLabel(tr("all_downloads_title", "Downloads Queue"), self.top_toolbar)
        toolbar_layout.addWidget(self.lbl_queue_title)

        self.lbl_total_speed = QLabel("", self.top_toolbar)
        self.lbl_total_speed.hide()
        toolbar_layout.addWidget(self.lbl_total_speed)

        toolbar_layout.addStretch()

        # Right: Batch Action Buttons
        self.btn_pause_all = QPushButton(tr("btn_pause_all", "Pause All"), self.top_toolbar)
        self.btn_pause_all.setObjectName("btn_pause_all")
        self.btn_pause_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause_all.setToolTip(tr("tooltip_pause_resume_all", "Pause or Resume all active downloads"))
        self.btn_pause_all.clicked.connect(self.action_pause_resume_all)
        toolbar_layout.addWidget(self.btn_pause_all)

        self.btn_cancel_all = QPushButton(tr("btn_cancel_all", "Cancel All"), self.top_toolbar)
        self.btn_cancel_all.setObjectName("btn_cancel_all")
        self.btn_cancel_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel_all.setToolTip(tr("tooltip_cancel_all", "Cancel all active downloads"))
        self.btn_cancel_all.clicked.connect(self.action_cancel_all)
        toolbar_layout.addWidget(self.btn_cancel_all)

        self.btn_clear_all = QPushButton(tr("btn_clear_finished", "Clear Finished"), self.top_toolbar)
        self.btn_clear_all.setObjectName("btn_clear_all")
        self.btn_clear_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_all.setToolTip(tr("tooltip_clear_all", "Remove finished or canceled items from the list"))
        self.btn_clear_all.clicked.connect(self.action_clear_all)
        toolbar_layout.addWidget(self.btn_clear_all)

        queue_layout.addWidget(self.top_toolbar)

        # ── 2. Scroll Area with Download Cards ────────────────────────────────
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.scroll_area.viewport().setStyleSheet("background: transparent;")

        self.cards_container = QWidget()
        self.cards_container.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(10)
        self.scroll_area.setWidget(self.cards_container)
        queue_layout.addWidget(self.scroll_area)

        # ── 3. Empty State with Smart Clipboard Detection ─────────────────────
        self.empty_container = QWidget(self)
        empty_container_layout = QVBoxLayout(self.empty_container)
        empty_container_layout.setContentsMargins(0, 0, 0, 0)
        empty_container_layout.setSpacing(14)
        empty_container_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_state_widget = EmptyStateWidget(
            "assets/icons/download.svg",
            tr("empty_downloads_title", "No Active Downloads"),
            tr("empty_downloads_sub", "Your active downloads will appear here."),
            self.empty_container,
            image_path="assets/images/download_empty.png"
        )
        self.empty_state_widget.set_action(
            tr("btn_start_download", "Start a New Download"),
            self._go_to_search,
            tr("empty_downloads_hint", "Paste a URL or search YouTube to begin")
        )
        empty_container_layout.addWidget(self.empty_state_widget)

        self.btn_clipboard_download = QPushButton(self.empty_container)
        self.btn_clipboard_download.setObjectName("btn_clipboard_quick")
        self.btn_clipboard_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clipboard_download.setIcon(
            get_colored_icon("assets/icons/clipboard.svg", get_current_theme_color())
        )
        self.btn_clipboard_download.setIconSize(QSize(16, 16))
        self.btn_clipboard_download.setFixedHeight(40)
        self.btn_clipboard_download.hide()
        self.btn_clipboard_download.clicked.connect(self.on_clipboard_download_clicked)
        empty_container_layout.addWidget(self.btn_clipboard_download, alignment=Qt.AlignmentFlag.AlignCenter)

        queue_layout.addWidget(self.empty_container)

        self.update_theme()
        self.check_empty_state()

        # Stats updater timer (1 second interval)
        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self._refresh_stats)
        self.stats_timer.start(1000)

    def _go_to_search(self):
        """ينقل لصفحة البحث لبدء تحميل جديد."""
        if hasattr(self.main_app, 'ui_manager'):
            self.main_app.ui_manager.change_page(0)

    def check_clipboard_link(self):
        try:
            cb = QApplication.clipboard()
            text = cb.text().strip()
            if text and (text.startswith("http://") or text.startswith("https://")) and len(text) > 10:
                self._cached_clipboard_url = text
                if hasattr(self, 'btn_clipboard_download'):
                    short_url = text if len(text) < 42 else text[:39] + "..."
                    self.btn_clipboard_download.setText(f"{tr('clipboard_quick_download', 'Download Copied Link')} ({short_url})")
                    self.btn_clipboard_download.show()
                return
        except Exception:
            pass
        self._cached_clipboard_url = ""
        if hasattr(self, 'btn_clipboard_download'):
            self.btn_clipboard_download.hide()

    def on_clipboard_download_clicked(self):
        if getattr(self, '_cached_clipboard_url', ''):
            if hasattr(self.main_app, 'system_manager'):
                self.main_app.system_manager.handle_incoming_url(self._cached_clipboard_url)

    def showEvent(self, event):
        super().showEvent(event)
        self.check_clipboard_link()
        self.check_empty_state()

    def check_empty_state(self):
        cards = self.get_download_cards()
        has_cards = len(cards) > 0
        self.empty_container.setVisible(not has_cards)
        self.scroll_area.setVisible(has_cards)
        self.top_toolbar.setVisible(has_cards)

        has_active = any(not card.btn_cancel.isHidden() for card in cards)
        any_finished = any(
            (hasattr(card, 'btn_open') and not card.btn_open.isHidden()) or
            (hasattr(card, 'btn_reload') and not card.btn_reload.isHidden()) or
            (hasattr(card, 'btn_play') and not card.btn_play.isHidden())
            for card in cards
        )
        self.btn_pause_all.setVisible(has_active)
        self.btn_cancel_all.setVisible(has_active)
        self.btn_clear_all.setVisible(any_finished or not has_active)

        if not has_cards:
            self.check_clipboard_link()
        else:
            self._refresh_stats()

    def _refresh_stats(self):
        if not self.isVisible():
            return
        from PyQt6 import sip
        cards = self.get_download_cards()
        active_count = 0
        total_speed_bps = 0.0
        for card in cards:
            if hasattr(card, 'btn_cancel') and not card.btn_cancel.isHidden():
                active_count += 1
                worker = getattr(card, 'worker', None)
                if worker and getattr(worker, 'is_paused', False):
                    continue
                if worker and not sip.isdeleted(worker):
                    total_speed_bps += float(getattr(worker, 'current_speed_bps', 0) or 0)

        if active_count > 0:
            if total_speed_bps > 0:
                kb = total_speed_bps / 1024
                mb = kb / 1024
                if mb >= 1.0:
                    speed_str = f"{mb:.1f} MB/s"
                else:
                    speed_str = f"{kb:.0f} KB/s"
                self.lbl_total_speed.setText(speed_str)
                self.lbl_total_speed.show()
            else:
                self.lbl_total_speed.hide()
            self.lbl_queue_title.setText(f"{tr('active_downloads_title', 'Active Downloads')} ({active_count})")
        else:
            self.lbl_total_speed.hide()
            self.lbl_queue_title.setText(f"{tr('all_downloads_title', 'Downloads Queue')} ({len(cards)})")

    def get_download_cards(self):
        cards = []
        for i in range(self.cards_layout.count()):
            item = self.cards_layout.itemAt(i)
            if item:
                widget = item.widget()
                if isinstance(widget, DownloadCard):
                    cards.append(widget)
        return cards

    def action_pause_resume_all(self):
        self._is_pausing_all = not self._is_pausing_all
        self.btn_pause_all.setText(
            tr("btn_resume_all", "Resume All") if self._is_pausing_all
            else tr("btn_pause_all", "Pause All")
        )
        for widget in self.get_download_cards():
            if not widget.btn_pause.isHidden():
                is_widget_paused = getattr(widget, '_is_paused', False)
                if self._is_pausing_all and not is_widget_paused:
                    widget.btn_pause.click()
                elif not self._is_pausing_all and is_widget_paused:
                    widget.btn_pause.click()

    def action_cancel_all(self):
        if hasattr(self.main_app, 'download_manager'):
            self.main_app.download_manager.waiting_workers.clear()
        for widget in self.get_download_cards():
            if widget.btn_cancel.isVisible():
                widget.btn_cancel.click()
        self.check_empty_state()

    def action_clear_all(self):
        for widget in reversed(self.get_download_cards()):
            is_finished = is_download_card_finished(
                getattr(widget, "download_state", None),
                open_button_visible=(
                    hasattr(widget, 'btn_open') and not widget.btn_open.isHidden()
                ),
                reload_button_visible=(
                    hasattr(widget, 'btn_reload') and not widget.btn_reload.isHidden()
                ),
                play_button_visible=(
                    hasattr(widget, 'btn_play') and not widget.btn_play.isHidden()
                ),
            )
            if is_finished:
                if hasattr(widget, 'worker') and widget.worker:
                    worker = widget.worker
                    from PyQt6 import sip
                    if not sip.isdeleted(worker):
                        try:
                            worker.progress_signal.disconnect()
                            if hasattr(worker, "progress_details_signal"):
                                worker.progress_details_signal.disconnect()
                            worker.status_signal.disconnect()
                            if hasattr(worker, "download_state_changed"):
                                worker.download_state_changed.disconnect()
                            worker.finished_signal.disconnect()
                        except Exception:
                            pass
                        try:
                            if worker.isRunning():
                                worker.cancel()
                                worker.quit()
                                worker.finished.connect(worker.deleteLater)
                            else:
                                worker.deleteLater()
                        except RuntimeError:
                            pass
                widget.setParent(None)
                widget.deleteLater()
        self.check_empty_state()

    def update_theme(self):
        from utils.helpers import is_dark_theme
        if hasattr(self, 'main_app') and self.main_app and hasattr(self.main_app, 'theme_manager'):
            is_dark = (self.main_app.theme_manager.get_actual_theme() == "dark")
        else:
            is_dark = is_dark_theme()

        accent = get_accent_hex()
        rgb = hex_to_rgb(accent)

        bg_bar = "#1e293b" if is_dark else "#ffffff"
        border_bar = "rgba(51, 65, 85, 0.7)" if is_dark else "#e2e8f0"
        text_color = "#f8fafc" if is_dark else "#0f172a"
        sub_text_color = "#94a3b8" if is_dark else "#64748b"

        if hasattr(self, 'top_toolbar'):
            self.top_toolbar.setStyleSheet(f"""
                QFrame#DownloadsTopToolbar {{
                    background-color: {bg_bar};
                    border: 1.5px solid {border_bar};
                    border-radius: 12px;
                }}
            """)

        if hasattr(self, 'lbl_queue_title'):
            self.lbl_queue_title.setStyleSheet(f"font-size: 13.5px; font-weight: bold; color: {text_color}; background: transparent; border: none;")

        if hasattr(self, 'lbl_total_speed'):
            self.lbl_total_speed.setStyleSheet(f"""
                QLabel {{
                    background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.12);
                    color: {accent};
                    border: 1px solid rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.35);
                    border-radius: 8px;
                    padding: 2px 8px;
                    font-size: 11.5px;
                    font-weight: bold;
                }}
            """)

        btn_style = f"""
            QPushButton {{
                background-color: {'rgba(15, 23, 42, 0.5)' if is_dark else '#f1f5f9'};
                color: {text_color};
                border: 1px solid {border_bar};
                border-radius: 8px;
                padding: 5px 12px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.15);
                border-color: {accent};
                color: {accent};
            }}
        """
        for btn in [getattr(self, 'btn_pause_all', None), getattr(self, 'btn_cancel_all', None), getattr(self, 'btn_clear_all', None)]:
            if btn:
                btn.setStyleSheet(btn_style)

        if hasattr(self, 'btn_clipboard_download'):
            self.btn_clipboard_download.setStyleSheet(f"""
                QPushButton#btn_clipboard_quick {{
                    background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.12);
                    color: {accent};
                    border: 1.5px solid {accent};
                    border-radius: 10px;
                    padding: 8px 18px;
                    font-size: 12.5px;
                    font-weight: bold;
                }}
                QPushButton#btn_clipboard_quick:hover {{
                    background-color: {accent};
                    color: #ffffff;
                }}
            """)

    def update_icon_colors(self, icon_color):
        self.empty_state_widget.update_icon_color("assets/icons/download.svg", icon_color)
        if hasattr(self, 'btn_pause_all'):
            is_pausing = self.btn_pause_all.text() == tr("btn_pause_all", "Pause All")
            icon_name = "assets/icons/pause.svg" if is_pausing else "assets/icons/play.svg"
            self.btn_pause_all.setIcon(get_colored_icon(icon_name, icon_color))
        if hasattr(self, 'btn_cancel_all'):
            self.btn_cancel_all.setIcon(get_colored_icon("assets/icons/cancel.svg", icon_color))
        if hasattr(self, 'btn_clear_all'):
            self.btn_clear_all.setIcon(get_colored_icon("assets/icons/broom.svg", icon_color))
        if hasattr(self, 'btn_clipboard_download'):
            self.btn_clipboard_download.setIcon(
                get_colored_icon("assets/icons/clipboard.svg", icon_color)
            )
        for card in self.get_download_cards():
            if hasattr(card, 'update_icon_colors'):
                card.update_icon_colors(icon_color)
        self.update_theme()

    def update_accent_colors(self):
        if hasattr(self, 'empty_state_widget') and self.empty_state_widget:
            self.empty_state_widget.update_accent_color()
        self.update_theme()

    def retranslate_ui(self):
        if hasattr(self, 'btn_pause_all'):
            self.btn_pause_all.setText(tr("btn_pause_all", "Pause All") if getattr(self, '_is_pausing_all', True) else tr("btn_resume_all", "Resume All"))
        if hasattr(self, 'btn_cancel_all'):
            self.btn_cancel_all.setText(tr("btn_cancel_all", "Cancel All"))
        if hasattr(self, 'btn_clear_all'):
            self.btn_clear_all.setText(tr("btn_clear_finished", "Clear Finished"))
    
        if hasattr(self, 'empty_state_widget'):
            self.empty_state_widget.title_label.setText(tr("empty_downloads_title", "No Active Downloads"))
            if hasattr(self.empty_state_widget, 'subtitle_label'):
                self.empty_state_widget.subtitle_label.setText(tr("empty_downloads_sub", "Your active downloads will appear here."))
            if hasattr(self.empty_state_widget, '_action_btn') and self.empty_state_widget._action_btn:
                self.empty_state_widget._action_btn.setText(tr("btn_start_download", "Start a New Download"))
    
        self.check_empty_state()