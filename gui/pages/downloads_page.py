"""
downloads_page.py
─────────────────
صفحة التنزيلات الحديثة لـ AHS-MediaDL:
  - شريط تحكم علوي حديث يضم عداد التحميلات وسرعة التحميل الجماعية وأزرار التحكم.
  - قائمة بطاقات التنزيل النشطة والمنتهية.
  - شاشة فارغة تفاعلية ذكية مع كشف الحافظة وزر التحميل السريع.
"""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gui.components.cards import DownloadCard
from gui.components.common import EmptyStateWidget
from gui.download_state import get_download_filter_category, is_download_card_finished
from gui.icons import get_colored_icon
from utils.locales import tr
from utils.media_urls import extract_media_url
from utils.theme import hex_to_rgb


class DownloadsPage(QWidget):
    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self._cached_clipboard_url = ""
        self._is_pausing_all = True
        self.current_filter = "all"
        self.filter_buttons = {}
        self.initUI()

    def initUI(self):
        queue_layout = QVBoxLayout(self)
        queue_layout.setContentsMargins(16, 8, 16, 12)
        queue_layout.setSpacing(10)

        # Persistent filter row, matching the compact GTK navigation pattern.
        self.filter_bar = QFrame(self)
        self.filter_bar.setObjectName("DownloadsFilterBar")
        self.filter_bar.setFixedHeight(44)
        filter_layout = QHBoxLayout(self.filter_bar)
        filter_layout.setContentsMargins(4, 3, 4, 3)
        filter_layout.setSpacing(2)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_label_keys = {
            "all": "filter_all",
            "in_progress": "filter_in_progress",
            "completed": "filter_completed",
            "failed": "filter_failed",
        }
        for key, label_key in self.filter_label_keys.items():
            button = QPushButton(tr(label_key), self.filter_bar)
            button.setObjectName("FilterButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(36)
            button.clicked.connect(
                lambda checked=False, filter_key=key: self.set_filter(filter_key)
            )
            self.filter_group.addButton(button)
            self.filter_buttons[key] = button
            filter_layout.addWidget(button)
        self.filter_buttons["all"].setChecked(True)
        filter_layout.addStretch(1)
        self.search_edit = QLineEdit(self.filter_bar)
        self.search_edit.setObjectName("DownloadsSearch")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText(tr("search_downloads_placeholder"))
        self.search_edit.setFixedWidth(230)
        self.search_edit.textChanged.connect(self._update_filter_view)
        filter_layout.addWidget(self.search_edit)
        queue_layout.addWidget(self.filter_bar)

        # ── 1. Top Summary Header & Control Toolbar ───────────────────────────
        self.top_toolbar = QFrame(self)
        self.top_toolbar.setObjectName("DownloadsTopToolbar")
        self.top_toolbar.setFixedHeight(48)
        toolbar_layout = QHBoxLayout(self.top_toolbar)
        toolbar_layout.setContentsMargins(14, 6, 14, 6)
        toolbar_layout.setSpacing(10)

        # Left: Queue Title / Count Badge & Total Speed Badge
        self.lbl_queue_title = QLabel(tr("all_downloads_title"), self.top_toolbar)
        toolbar_layout.addWidget(self.lbl_queue_title)

        self.lbl_total_speed = QLabel("", self.top_toolbar)
        self.lbl_total_speed.hide()
        toolbar_layout.addWidget(self.lbl_total_speed)

        toolbar_layout.addStretch()

        # Right: Batch Action Buttons
        self.btn_pause_all = QPushButton(tr("btn_pause_all"), self.top_toolbar)
        self.btn_pause_all.setObjectName("btn_pause_all")
        self.btn_pause_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause_all.setToolTip(tr("tooltip_pause_resume_all"))
        self.btn_pause_all.clicked.connect(self.action_pause_resume_all)
        toolbar_layout.addWidget(self.btn_pause_all)

        self.btn_cancel_all = QPushButton(tr("btn_cancel_all"), self.top_toolbar)
        self.btn_cancel_all.setObjectName("btn_cancel_all")
        self.btn_cancel_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel_all.setToolTip(tr("tooltip_cancel_all"))
        self.btn_cancel_all.clicked.connect(self.action_cancel_all)
        toolbar_layout.addWidget(self.btn_cancel_all)

        self.btn_clear_all = QPushButton(tr("btn_clear_finished"), self.top_toolbar)
        self.btn_clear_all.setObjectName("btn_clear_all")
        self.btn_clear_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_all.setToolTip(tr("tooltip_clear_all"))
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
        self.cards_container.setAcceptDrops(True)
        self.cards_container.installEventFilter(self)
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
            tr("empty_downloads_title"),
            tr("empty_downloads_sub"),
            self.empty_container,
            theme_manager=self.main_app.theme_manager,
        )
        empty_container_layout.addWidget(self.empty_state_widget)

        self.btn_clipboard_download = QPushButton(self.empty_container)
        self.btn_clipboard_download.setObjectName("btn_clipboard_quick")
        self.btn_clipboard_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clipboard_download.setIcon(
            get_colored_icon(
                "assets/icons/clipboard.svg", self.main_app.theme_manager.get_theme_color()
            )
        )
        self.btn_clipboard_download.setIconSize(QSize(16, 16))
        self.btn_clipboard_download.setFixedHeight(40)
        self.btn_clipboard_download.hide()
        self.btn_clipboard_download.clicked.connect(self.on_clipboard_download_clicked)
        empty_container_layout.addWidget(
            self.btn_clipboard_download, alignment=Qt.AlignmentFlag.AlignCenter
        )

        queue_layout.addWidget(self.empty_container)

        self.update_theme()
        self.check_empty_state()

        # Stats updater timer (1 second interval)
        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self._refresh_stats)
        self.stats_timer.start(1000)

    def eventFilter(self, watched, event):
        if watched is self.cards_container:
            event_type = event.type()
            if event_type in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
                if event.mimeData().hasText():
                    event.acceptProposedAction()
                    return True
            elif event_type == QEvent.Type.Drop and event.mimeData().hasText():
                self._handle_queue_drop(
                    event.mimeData().text(), event.position().toPoint()
                )
                event.acceptProposedAction()
                return True
        return super().eventFilter(watched, event)

    def _card_at_container_position(self, position):
        child = self.cards_container.childAt(position)
        while child is not None and child is not self.cards_container:
            if isinstance(child, DownloadCard):
                return child
            child = child.parentWidget()
        return None

    def _handle_queue_drop(self, worker_key, position):
        cards = self.get_download_cards()
        source = next(
            (
                card for card in cards
                if getattr(card, "worker", None) is not None
                and str(id(card.worker)) == worker_key
            ),
            None,
        )
        target = self._card_at_container_position(position)
        manager = self.main_app.download_manager
        waiting = list(manager.waiting_workers)
        if source is None or source.worker not in waiting:
            return False

        waiting_cards = [
            card for card in cards if getattr(card, "worker", None) in waiting
        ]
        if target is None:
            target_index = len(waiting_cards)
            after = False
        else:
            if target.worker not in waiting:
                return False
            target_index = waiting_cards.index(target)
            target_position = target.mapFrom(self.cards_container, position)
            after = target_position.y() >= target.height() // 2

        source_index = waiting_cards.index(source)
        new_index = target_index + (1 if after else 0)
        if source_index < new_index:
            new_index -= 1
        new_index = max(0, min(new_index, len(waiting_cards) - 1))
        if source_index == new_index:
            return False

        reordered_cards = list(waiting_cards)
        moved = reordered_cards.pop(source_index)
        reordered_cards.insert(new_index, moved)
        if not manager.reorder_waiting_workers([card.worker for card in reordered_cards]):
            return False

        waiting_ids = {id(worker) for worker in waiting}
        replacements = iter(reordered_cards)
        ordered_cards = [
            next(replacements)
            if getattr(card, "worker", None) is not None
            and id(card.worker) in waiting_ids
            else card
            for card in cards
        ]
        for card in ordered_cards:
            self.cards_layout.removeWidget(card)
        for card in ordered_cards:
            self.cards_layout.addWidget(card)
        self._update_filter_view(ordered_cards)
        return True

    def _go_to_search(self):
        """يفتح نافذة إضافة تحميل جديد."""
        if hasattr(self.main_app, "navigation_controller"):
            self.main_app.navigation_controller.change_page(0)

    def set_filter(self, filter_key):
        """Select a filter and update card visibility without rebuilding cards."""
        if filter_key not in self.filter_buttons:
            return
        self.current_filter = filter_key
        self._update_filter_view()

    def _get_filter_counts(self, cards=None):
        cards = self.get_download_cards() if cards is None else cards
        counts = {
            "all": len(cards),
            "in_progress": 0,
            "completed": 0,
            "failed": 0,
        }
        for card in cards:
            category = get_download_filter_category(
                getattr(card, "download_state", None),
                reload_button_visible=(
                    hasattr(card, "btn_reload") and not card.btn_reload.isHidden()
                ),
                open_button_visible=(
                    hasattr(card, "btn_open") and not card.btn_open.isHidden()
                ),
                play_button_visible=(
                    hasattr(card, "btn_play") and not card.btn_play.isHidden()
                ),
            )
            counts[category] += 1
        return counts

    def _update_filter_view(self, cards=None):
        """Update counts, filtered cards and the appropriate empty-state message."""
        cards = self.get_download_cards() if cards is None else cards
        counts = self._get_filter_counts(cards)

        for key, button in self.filter_buttons.items():
            button.setText(f"{tr(self.filter_label_keys[key])} ({counts[key]})")

        visible_count = 0
        for card in cards:
            category = get_download_filter_category(
                getattr(card, "download_state", None),
                reload_button_visible=(
                    hasattr(card, "btn_reload") and not card.btn_reload.isHidden()
                ),
                open_button_visible=(
                    hasattr(card, "btn_open") and not card.btn_open.isHidden()
                ),
                play_button_visible=(
                    hasattr(card, "btn_play") and not card.btn_play.isHidden()
                ),
            )
            query = self.search_edit.text().strip().casefold()
            title = str(getattr(card.title_label, "_full_text", card.title_label.text()))
            matches_query = not query or query in title.casefold()
            visible = (
                (self.current_filter == "all" or category == self.current_filter)
                and matches_query
            )
            card.setVisible(visible)
            visible_count += int(visible)

        has_cards = bool(cards)
        has_visible_cards = visible_count > 0
        self.top_toolbar.setVisible(has_cards)
        self.scroll_area.setVisible(has_visible_cards)
        self.empty_container.setVisible(not has_visible_cards)

        query = self.search_edit.text().strip()
        if has_cards and not has_visible_cards and query:
            self.empty_state_widget.title_label.setText(tr("search_downloads_no_results"))
            self.empty_state_widget.subtitle_label.setText(tr("search_downloads_no_results_sub"))
        elif has_cards and not has_visible_cards:
            self.empty_state_widget.title_label.setText(tr("empty_filter_title"))
            self.empty_state_widget.subtitle_label.setText(tr("empty_filter_sub"))
        else:
            self.empty_state_widget.title_label.setText(tr("empty_downloads_title"))
            self.empty_state_widget.subtitle_label.setText(tr("empty_downloads_sub"))
        if hasattr(self.empty_state_widget, "sync_label_heights"):
            self.empty_state_widget.sync_label_heights()

    def _style_empty_state(self):
        """Use a restrained centered empty state instead of the older animated card."""
        if not hasattr(self, "empty_state_widget"):
            return
        is_dark = self.main_app.theme_manager.is_dark()
        text_color = "#f8fafc" if is_dark else "#0f172a"
        sub_text_color = "#a1a1aa" if is_dark else "#64748b"

        widget = self.empty_state_widget
        widget.glow_ring.hide()
        widget.icon_stack.setFixedSize(96, 96)
        widget.icon_label.setFixedSize(96, 96)
        widget.icon_label.setPixmap(
            get_colored_icon(widget.icon_path, self.main_app.theme_manager.get_theme_color()).pixmap(
                QSize(48, 48)
            )
        )
        widget.icon_stack.updateGeometry()
        if widget.container.layout() is not None:
            widget.container.layout().invalidate()
        widget.title_label.setStyleSheet(
            f"color: {text_color}; background: transparent; font-size: 20px; "
            "font-weight: 700; letter-spacing: 0;"
        )
        if hasattr(widget, "subtitle_label"):
            widget.subtitle_label.setStyleSheet(
                f"color: {sub_text_color}; background: transparent; font-size: 13px;"
            )
        if hasattr(widget, "sync_label_heights"):
            widget.sync_label_heights()
        if widget._action_btn:
            widget._action_btn.hide()
        if widget._hint_lbl:
            widget._hint_lbl.hide()

    def check_clipboard_link(self):
        try:
            cb = QApplication.clipboard()
            media_url = extract_media_url(cb.text())
            if media_url:
                self._cached_clipboard_url = media_url
                if hasattr(self, "btn_clipboard_download"):
                    short_url = media_url if len(media_url) < 42 else media_url[:39] + "..."
                    self.btn_clipboard_download.setText(
                        f"{tr('clipboard_quick_download')} ({short_url})"
                    )
                    self.btn_clipboard_download.show()
                return
        except Exception:
            pass
        self._cached_clipboard_url = ""
        if hasattr(self, "btn_clipboard_download"):
            self.btn_clipboard_download.hide()

    def on_clipboard_download_clicked(self):
        if getattr(self, "_cached_clipboard_url", ""):
            if hasattr(self.main_app, "system_controller"):
                self.main_app.system_controller.handle_incoming_url(self._cached_clipboard_url)

    def showEvent(self, event):
        super().showEvent(event)
        self.check_clipboard_link()
        self.check_empty_state()

    def check_empty_state(self):
        cards = self.get_download_cards()
        has_cards = len(cards) > 0
        self._update_filter_view(cards)

        has_active = any(not card.btn_cancel.isHidden() for card in cards)
        any_finished = any(
            (hasattr(card, "btn_open") and not card.btn_open.isHidden())
            or (hasattr(card, "btn_reload") and not card.btn_reload.isHidden())
            or (hasattr(card, "btn_play") and not card.btn_play.isHidden())
            for card in cards
        )
        self.btn_pause_all.setVisible(has_active)
        self.btn_cancel_all.setVisible(has_active)
        self.btn_clear_all.setVisible(any_finished or not has_active)

        if not has_cards:
            self.check_clipboard_link()
        else:
            self.btn_clipboard_download.hide()
            self._refresh_stats()

    def _refresh_stats(self):
        if not self.isVisible():
            return
        from shiboken6 import Shiboken

        cards = self.get_download_cards()
        active_count = 0
        total_speed_bps = 0.0
        for card in cards:
            if hasattr(card, "btn_cancel") and not card.btn_cancel.isHidden():
                active_count += 1
                worker = getattr(card, "worker", None)
                if worker and getattr(worker, "is_paused", False):
                    continue
                if worker and Shiboken.isValid(worker):
                    total_speed_bps += float(getattr(worker, "current_speed_bps", 0) or 0)

        self._update_filter_view(cards)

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
            self.lbl_queue_title.setText(f"{tr('active_downloads_title')} ({active_count})")
        else:
            self.lbl_total_speed.hide()
            self.lbl_queue_title.setText(f"{tr('all_downloads_title')} ({len(cards)})")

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
            tr("btn_resume_all") if self._is_pausing_all else tr("btn_pause_all")
        )
        manager = getattr(self.main_app, "download_manager", None)
        if manager is not None:
            if self._is_pausing_all:
                manager.pause_all()
            else:
                manager.resume_all()
        for widget in self.get_download_cards():
            if not widget.btn_pause.isHidden():
                worker = getattr(widget, "worker", None)
                if worker and getattr(worker, "pause_reason", None) == "network":
                    continue
                is_widget_paused = getattr(widget, "_is_paused", False)
                if self._is_pausing_all and not is_widget_paused:
                    widget.apply_paused_ui(True)
                elif not self._is_pausing_all and is_widget_paused:
                    widget.apply_paused_ui(False)

    def action_cancel_all(self):
        manager = getattr(self.main_app, "download_manager", None)
        if manager is not None:
            manager.cancel_all_downloads()
        for widget in self.get_download_cards():
            if widget.btn_cancel.isVisible():
                widget.apply_cancelled_ui()
        self.check_empty_state()

    def action_clear_all(self):
        for widget in reversed(self.get_download_cards()):
            is_finished = is_download_card_finished(
                getattr(widget, "download_state", None),
                open_button_visible=(
                    hasattr(widget, "btn_open") and not widget.btn_open.isHidden()
                ),
                reload_button_visible=(
                    hasattr(widget, "btn_reload") and not widget.btn_reload.isHidden()
                ),
                play_button_visible=(
                    hasattr(widget, "btn_play") and not widget.btn_play.isHidden()
                ),
            )
            if is_finished:
                if hasattr(widget, "worker") and widget.worker:
                    worker = widget.worker
                    from shiboken6 import Shiboken

                    if Shiboken.isValid(worker):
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
        is_dark = self.main_app.theme_manager.is_dark()

        accent = self.main_app.theme_manager.get_accent_hex()
        rgb = hex_to_rgb(accent)

        bg_bar = "#1e293b" if is_dark else "#ffffff"
        border_bar = "rgba(51, 65, 85, 0.7)" if is_dark else "#e2e8f0"
        text_color = "#f8fafc" if is_dark else "#0f172a"

        if hasattr(self, "filter_bar"):
            selected_bg = "rgba(255, 255, 255, 0.12)" if is_dark else "#ffffff"
            selected_border = "rgba(255, 255, 255, 0.12)" if is_dark else "#e2e8f0"
            self.filter_bar.setStyleSheet(f"""
                QFrame#DownloadsFilterBar {{
                    background-color: {bg_bar};
                    border: 1px solid {border_bar};
                    border-radius: 9px;
                }}
                QPushButton#FilterButton {{
                    background: transparent;
                    color: {text_color};
                    border: 1px solid transparent;
                    border-radius: 6px;
                    padding: 5px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }}
                QPushButton#FilterButton:hover {{
                    background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.10);
                }}
                QPushButton#FilterButton:checked {{
                    background-color: {selected_bg};
                    border: 1px solid {selected_border};
                    color: {accent};
                }}
            """)

        if hasattr(self, "top_toolbar"):
            self.top_toolbar.setStyleSheet(f"""
                QFrame#DownloadsTopToolbar {{
                    background-color: {bg_bar};
                    border: 1.5px solid {border_bar};
                    border-radius: 12px;
                }}
            """)

        self._style_empty_state()

        if hasattr(self, "lbl_queue_title"):
            self.lbl_queue_title.setStyleSheet(
                f"font-size: 13.5px; font-weight: bold; color: {text_color}; background: transparent; border: none;"
            )

        if hasattr(self, "lbl_total_speed"):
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
                background-color: {"rgba(15, 23, 42, 0.5)" if is_dark else "#f1f5f9"};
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
        for btn in [
            getattr(self, "btn_pause_all", None),
            getattr(self, "btn_cancel_all", None),
            getattr(self, "btn_clear_all", None),
        ]:
            if btn:
                btn.setStyleSheet(btn_style)

        if hasattr(self, "btn_clipboard_download"):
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
        self.empty_state_widget.icon_label.setPixmap(
            get_colored_icon("assets/icons/download.svg", icon_color).pixmap(QSize(48, 48))
        )
        if hasattr(self, "btn_pause_all"):
            is_pausing = self.btn_pause_all.text() == tr("btn_pause_all")
            icon_name = "assets/icons/pause.svg" if is_pausing else "assets/icons/play.svg"
            self.btn_pause_all.setIcon(get_colored_icon(icon_name, icon_color))
        if hasattr(self, "btn_cancel_all"):
            self.btn_cancel_all.setIcon(get_colored_icon("assets/icons/cancel.svg", icon_color))
        if hasattr(self, "btn_clear_all"):
            self.btn_clear_all.setIcon(get_colored_icon("assets/icons/broom.svg", icon_color))
        if hasattr(self, "btn_clipboard_download"):
            self.btn_clipboard_download.setIcon(
                get_colored_icon("assets/icons/clipboard.svg", icon_color)
            )
        for card in self.get_download_cards():
            if hasattr(card, "update_icon_colors"):
                card.update_icon_colors(icon_color)
        self.update_theme()

    def update_accent_colors(self):
        self.update_theme()

    def retranslate_ui(self):
        if hasattr(self, "search_edit"):
            self.search_edit.setPlaceholderText(tr("search_downloads_placeholder"))
        for key, button in self.filter_buttons.items():
            button.setText(tr(self.filter_label_keys[key]))
        if hasattr(self, "btn_pause_all"):
            self.btn_pause_all.setText(
                tr("btn_pause_all")
                if getattr(self, "_is_pausing_all", True)
                else tr("btn_resume_all")
            )
        if hasattr(self, "btn_cancel_all"):
            self.btn_cancel_all.setText(tr("btn_cancel_all"))
        if hasattr(self, "btn_clear_all"):
            self.btn_clear_all.setText(tr("btn_clear_finished"))

        if hasattr(self, "empty_state_widget"):
            self.empty_state_widget.title_label.setText(tr("empty_downloads_title"))
            if hasattr(self.empty_state_widget, "subtitle_label"):
                self.empty_state_widget.subtitle_label.setText(tr("empty_downloads_sub"))

        self.check_empty_state()

