from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gui.components.cards import HistoryCard
from gui.components.dialogs.history_dialogs import DeleteConfirmDialog, DetailsDialog
from gui.icons import get_colored_icon
from utils.locales import tr
from utils.theme import hex_to_rgb


class HistoryPage(QWidget):
    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self.selection_mode = False
        self.cards = []
        self.initUI()

    def initUI(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 8, 16, 12)
        main_layout.setSpacing(10)

        search_row = QHBoxLayout()
        self.history_filter_combo = QComboBox(self)
        self.history_filter_combo.addItem(tr("filter_all"), "all")
        self.history_filter_combo.addItem(tr("filter_completed"), "completed")
        self.history_filter_combo.addItem(tr("filter_failed"), "failed")
        self.history_filter_combo.currentIndexChanged.connect(self.load_history_ui)
        self.history_search = QLineEdit(self)
        self.history_search.setObjectName("HistorySearch")
        self.history_search.setClearButtonEnabled(True)
        self.history_search.setPlaceholderText(tr("search_history_placeholder"))
        self.history_search.textChanged.connect(self._apply_history_search)
        search_row.addWidget(self.history_filter_combo)
        search_row.addWidget(self.history_search, 1)
        main_layout.addLayout(search_row)

        # Selection Action Bar (Shown only in Selection Mode)
        self.selection_bar = QFrame()
        self.selection_bar.setObjectName("SelectionBar")

        bar_layout = QHBoxLayout(self.selection_bar)
        bar_layout.setContentsMargins(12, 8, 12, 8)
        bar_layout.setSpacing(10)

        # Buttons on the Left
        self.btn_select_all = QPushButton(tr("btn_select_all"))
        self.btn_select_all.clicked.connect(self.toggle_select_all)
        bar_layout.addWidget(self.btn_select_all)

        self.btn_delete_selected = QPushButton(tr("btn_delete_selected").format(count=0))
        self.btn_delete_selected.clicked.connect(self.delete_selected_items)
        bar_layout.addWidget(self.btn_delete_selected)

        self.btn_cancel_selection = QPushButton(tr("btn_cancel_selection"))
        self.btn_cancel_selection.clicked.connect(self.exit_selection_mode)
        bar_layout.addWidget(self.btn_cancel_selection)

        bar_layout.addStretch()

        # Selection Count Text on the Right
        self.lbl_selection_count = QLabel(tr("sel_mode_count").format(count=0, total=0))
        bar_layout.addWidget(self.lbl_selection_count)

        self.update_selection_bar_style()

        self.selection_bar.hide()
        main_layout.addWidget(self.selection_bar)

        # Empty state widget
        from gui.components.common import EmptyStateWidget

        self.empty_state_widget = EmptyStateWidget(
            "assets/icons/inbox.svg",
            tr("empty_history_title"),
            tr("empty_history_sub"),
            self,
            theme_manager=self.main_app.theme_manager,
        )
        main_layout.addWidget(self.empty_state_widget)

        # Scroll area for history cards
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.scroll_area.viewport().setStyleSheet("background: transparent;")

        self.container = QWidget()
        self.cards_layout = QVBoxLayout(self.container)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(10)
        self.scroll_area.setWidget(self.container)
        main_layout.addWidget(self.scroll_area)

        self.load_history_ui()
        self._style_empty_state()

    def _style_empty_state(self):
        """Keep the history empty state visually consistent with the downloads page."""
        if not hasattr(self, "empty_state_widget"):
            return
        is_dark = self.main_app.theme_manager.is_dark()
        text_color = "#f8fafc" if is_dark else "#0f172a"
        sub_text_color = "#a1a1aa" if is_dark else "#64748b"

        widget = self.empty_state_widget
        widget.glow_ring.hide()
        widget.icon_stack.setFixedSize(116, 116)
        widget.icon_label.setFixedSize(116, 116)
        widget.icon_label.setPixmap(
            get_colored_icon(widget.icon_path, self.main_app.theme_manager.get_theme_color()).pixmap(
                QSize(76, 76)
            )
        )
        widget.title_label.setStyleSheet(
            f"color: {text_color}; background: transparent; font-size: 20px; "
            "font-weight: 700; letter-spacing: 0;"
        )
        if hasattr(widget, "subtitle_label"):
            widget.subtitle_label.setStyleSheet(
                f"color: {sub_text_color}; background: transparent; font-size: 13px;"
            )

    def _go_to_search(self):
        """يفتح نافذة إضافة تحميل جديد."""
        if hasattr(self.main_app, "navigation_controller"):
            self.main_app.navigation_controller.change_page(0)

    def _create_history_card(self, item):
        card = HistoryCard(
            title=item.get("title", tr("unknown_title")),
            url=item.get("url", ""),
            media_type=item.get("type", "video"),
            date_str=item.get("date", ""),
            thumb_path=item.get("thumb_path", ""),
            save_path=item.get("save_path", ""),
            duration=item.get("duration", ""),
            size=item.get("size", ""),
            main_app=self.main_app,
            status=item.get("status", "completed"),
            error_message=item.get("error_message", ""),
        )
        if "id" in item:
            card.item_data["id"] = item["id"]
        card.selection_changed.connect(self.update_selection_bar_ui)
        card.request_selection_mode.connect(self.enter_selection_mode)
        card.request_delete.connect(self.delete_single_card)
        card.request_details.connect(self.show_details_dialog)
        return card

    def load_history_ui(self):
        self.exit_selection_mode()
        self.cards.clear()

        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        history_data = self.main_app.history_manager.load_history(
            status_filter=self.history_filter_combo.currentData() or "all"
        )
        has_items = bool(history_data)

        if has_items:
            for item in history_data:
                card = self._create_history_card(item)
                self.cards.append(card)
                self.cards_layout.addWidget(card)

        self.empty_state_widget.setVisible(not has_items)
        self.scroll_area.setVisible(has_items)
        self._apply_history_search()

    def _apply_history_search(self, *_args):
        query = (
            self.history_search.text().strip().casefold()
            if hasattr(self, "history_search")
            else ""
        )
        visible_count = 0
        for card in self.cards:
            title = str(card.item_data.get("title") or card.title_label.text())
            visible = not query or query in title.casefold()
            card.setVisible(visible)
            if not visible and self.selection_mode and card.is_selected():
                card.set_selected(False)
            visible_count += int(visible)

        has_history = bool(self.cards)
        if self.selection_mode:
            self.update_selection_bar_ui()
        has_visible = visible_count > 0
        self.scroll_area.setVisible(has_visible)
        self.empty_state_widget.setVisible(not has_visible)
        if has_history and query and not has_visible:
            self.empty_state_widget.title_label.setText(tr("search_history_no_results"))
            if hasattr(self.empty_state_widget, "subtitle_label"):
                self.empty_state_widget.subtitle_label.setText(
                    tr("search_history_no_results_sub")
                )
        else:
            self.empty_state_widget.title_label.setText(tr("empty_history_title"))
            if hasattr(self.empty_state_widget, "subtitle_label"):
                self.empty_state_widget.subtitle_label.setText(tr("empty_history_sub"))

    def add_history_item(self, item):
        """Insert a newly persisted attempt without replacing earlier attempts."""
        current_filter = self.history_filter_combo.currentData() or "all"
        status = item.get("status", "completed")
        if current_filter == "completed" and status != "completed":
            return
        if current_filter == "failed" and status not in {"failed", "cancelled"}:
            return

        new_card = self._create_history_card(item)
        if self.selection_mode:
            new_card.set_selection_mode(True)
        self.cards.insert(0, new_card)
        self.cards_layout.insertWidget(0, new_card)

        self._apply_history_search()

    def enter_selection_mode(self, target_card=None):
        self.selection_mode = True
        self.update_selection_bar_style()
        self.selection_bar.show()

        for card in self.cards:
            card.set_selection_mode(True)

        if target_card and isinstance(target_card, HistoryCard):
            target_card.set_selected(True)

        self.update_selection_bar_ui()

    def exit_selection_mode(self):
        self.selection_mode = False
        self.selection_bar.hide()

        for card in self.cards:
            card.set_selection_mode(False)

    def update_selection_bar_ui(self):
        if not self.selection_mode:
            return

        selected_count = sum(1 for card in self.cards if card.is_selected())
        total_count = len(self.cards)

        self.lbl_selection_count.setText(
            tr("sel_mode_count").format(count=selected_count, total=total_count)
        )
        self.btn_delete_selected.setText(tr("btn_delete_selected").format(count=selected_count))
        self.btn_delete_selected.setEnabled(selected_count > 0)

        if selected_count == total_count and total_count > 0:
            self.btn_select_all.setText(tr("btn_deselect_all"))
        else:
            self.btn_select_all.setText(tr("btn_select_all"))

    def toggle_select_all(self):
        selected_count = sum(1 for card in self.cards if card.is_selected())
        total_count = len(self.cards)

        target_state = not (selected_count == total_count and total_count > 0)
        for card in self.cards:
            card.set_selected(target_state)

    def delete_selected_items(self):
        selected_cards = [card for card in self.cards if card.is_selected()]
        if not selected_cards:
            return

        dlg = DeleteConfirmDialog(
            count=len(selected_cards), parent=self, theme_manager=self.main_app.theme_manager
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.confirmed:
            entries_to_delete = [card.item_data for card in selected_cards]
            self.main_app.history_manager.remove_entries(
                entries_to_delete,
                delete_files=dlg.delete_files,
                is_active_cb=self.main_app.download_manager.is_path_active,
            )
            self.load_history_ui()

    def delete_single_card(self, card):
        dlg = DeleteConfirmDialog(count=1, parent=self, theme_manager=self.main_app.theme_manager)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.confirmed:
            self.main_app.history_manager.remove_entries(
                [card.item_data],
                delete_files=dlg.delete_files,
                is_active_cb=self.main_app.download_manager.is_path_active,
            )
            self.load_history_ui()

    def show_details_dialog(self, card):
        dlg = DetailsDialog(card.item_data, parent=self, theme_manager=self.main_app.theme_manager)
        dlg.exec()

    def update_icon_colors(self, icon_color):
        self.empty_state_widget.update_icon_color("assets/icons/inbox.svg", icon_color)
        self.empty_state_widget.icon_label.setPixmap(
            get_colored_icon("assets/icons/inbox.svg", icon_color).pixmap(QSize(76, 76))
        )
        for card in self.cards:
            card.update_icon_colors(icon_color)

    def update_accent_colors(self):
        self._style_empty_state()
        self.update_selection_bar_style()

    def update_selection_bar_style(self):
        if not hasattr(self, "selection_bar"):
            return

        is_dark = self.main_app.theme_manager.is_dark()
        acc = self.main_app.theme_manager.get_accent_hex()
        rgb = hex_to_rgb(acc)

        bar_bg = "#1e293b" if is_dark else "#ffffff"
        bar_border = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.35)" if is_dark else "#e2e8f0"
        label_color = "#f8fafc" if is_dark else "#0f172a"

        self.selection_bar.setStyleSheet(f"""
            QFrame#SelectionBar {{
                background-color: {bar_bg};
                border: 1px solid {bar_border};
                border-radius: 8px;
            }}
            QLabel {{
                color: {label_color};
                font-weight: bold;
                font-size: 13px;
                background: transparent;
            }}
            QPushButton {{
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
        """)

        # Select All Button
        btn_sel_all_bg = "#334155" if is_dark else "#f1f5f9"
        btn_sel_all_text = "#f8fafc" if is_dark else "#0f172a"
        btn_sel_all_border = "#475569" if is_dark else "#cbd5e1"
        btn_sel_all_hover = "#475569" if is_dark else "#e2e8f0"
        self.btn_select_all.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sel_all_bg};
                color: {btn_sel_all_text};
                border: 1px solid {btn_sel_all_border};
            }}
            QPushButton:hover {{
                background-color: {btn_sel_all_hover};
            }}
        """)

        # Delete Selected Button
        btn_del_disabled_bg = "#475569" if is_dark else "#e2e8f0"
        btn_del_disabled_text = "#94a3b8" if is_dark else "#94a3b8"
        self.btn_delete_selected.setStyleSheet(f"""
            QPushButton {{
                background-color: #ef4444;
                color: #ffffff;
                border: none;
            }}
            QPushButton:hover {{
                background-color: #dc2626;
            }}
            QPushButton:disabled {{
                background-color: {btn_del_disabled_bg};
                color: {btn_del_disabled_text};
            }}
        """)

        # Cancel Selection Button
        btn_cancel_text = "#94a3b8" if is_dark else "#64748b"
        btn_cancel_border = "#334155" if is_dark else "#cbd5e1"
        btn_cancel_hover_bg = "rgba(255, 255, 255, 0.05)" if is_dark else "rgba(0, 0, 0, 0.05)"
        btn_cancel_hover_text = "#f8fafc" if is_dark else "#0f172a"
        self.btn_cancel_selection.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {btn_cancel_text};
                border: 1px solid {btn_cancel_border};
            }}
            QPushButton:hover {{
                color: {btn_cancel_hover_text};
                background-color: {btn_cancel_hover_bg};
            }}
        """)

    def retranslate_ui(self):
        if hasattr(self, "history_search"):
            self.history_search.setPlaceholderText(tr("search_history_placeholder"))
        if hasattr(self, "history_filter_combo"):
            self.history_filter_combo.setItemText(0, tr("filter_all"))
            self.history_filter_combo.setItemText(1, tr("filter_completed"))
            self.history_filter_combo.setItemText(2, tr("filter_failed"))
        for card in getattr(self, "cards", []):
            card.retranslate_ui()
        if hasattr(self, "btn_select_all"):
            self.btn_select_all.setText(tr("btn_select_all"))
        if hasattr(self, "btn_cancel_selection"):
            self.btn_cancel_selection.setText(tr("btn_cancel_selection"))

        if hasattr(self, "empty_state_widget"):
            self.empty_state_widget.title_label.setText(tr("empty_history_title"))
            if hasattr(self.empty_state_widget, "subtitle_label"):
                self.empty_state_widget.subtitle_label.setText(tr("empty_history_sub"))
        if hasattr(self, "update_selection_bar_ui"):
            self.update_selection_bar_ui()
        self._style_empty_state()
