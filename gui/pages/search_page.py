"""
search_page.py
──────────────
الصفحة الرئيسية الموحدة: تدمج فحص الروابط (URL Inspect) والبحث في يوتيوب (YouTube Search)
في واجهة واحدة ذكية ومتكاملة.
"""

import os
import re

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.components.common import EmptyStateWidget, LoadingSpinner
from gui.components.dialogs import (
    FormatOptionsDialog,
    PackagesDialog,
    PlaylistOptionsDialog,
    PlaylistSelectionDialog,
    QualitySelectionDialog,
)
from gui.components.media_panels import PlaylistPanel, SingleVideoPanel
from gui.components.quality_tiles import SkeletonVideoCard
from gui.components.search_guide import SearchGuideWidget
from gui.controllers.search_results_controller import SearchResultsController
from gui.controllers.search_workflow_controller import SearchWorkflowController
from gui.icons import get_colored_icon
from utils.file_filters import build_media_save_filters
from utils.formatting import clean_and_shorten_title, hex_to_rgba
from utils.locales import tr


class SearchPage(QWidget):
    """
    الصفحة الرئيسية الموحدة (URL Download + YouTube Search).
    - لو المدخل URL → inspect وتنزيل
    - لو كلمات → بحث في يوتيوب
    """

    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self.is_playlist_mode = False
        self.selected_playlist_entries = []
        self.clean_title = "video"
        # Search results and thumbnail workers are managed independently of the page UI.
        self.search_card_widgets = []
        self.search_results_controller = SearchResultsController(self)
        self.search_workflow_controller = SearchWorkflowController(
            self.main_app.settings_manager,
            inspect_result_callback=self.on_inspect_success,
            inspect_playlist_callback=self.on_playlist_success,
            inspect_error_callback=self.on_inspect_error,
            inspect_thumbnail_callback=self.on_inspect_thumbnail_loaded,
            search_results_controller=self.search_results_controller,
        )
        self._current_mode = "idle"  # idle | url | search
        self._quick_download_request = None
        self._last_inspect_thumbnail_data = b""
        self._active_advanced_options_dialog = None
        self.initUI()

    # ──────────────────────────────── UI ─────────────────────────────────────

    def initUI(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # ── Unified Floating Capsule Search Bar ───────────────────────────────
        capsule_outer_layout = QHBoxLayout()
        capsule_outer_layout.setContentsMargins(16, 8, 16, 4)

        self.search_capsule = QFrame(self)
        self.search_capsule.setObjectName("SearchCapsule")
        self.search_capsule.setFixedHeight(50)
        capsule_layout = QHBoxLayout(self.search_capsule)
        capsule_layout.setContentsMargins(6, 4, 6, 4)
        capsule_layout.setSpacing(8)

        self.smart_paste_btn = QPushButton(self.search_capsule)
        self.smart_paste_btn.setObjectName("btn_smart_paste")
        self.smart_paste_btn.setIcon(
            get_colored_icon(
                "assets/icons/clipboard.svg", self.main_app.theme_manager.get_theme_color()
            )
        )
        self.smart_paste_btn.setIconSize(QSize(18, 18))
        self.smart_paste_btn.setFixedSize(38, 38)
        self.smart_paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.smart_paste_btn.setToolTip(tr("tooltip_paste_link"))
        self.smart_paste_btn.clicked.connect(self.paste_text)
        self.paste_btn = self.smart_paste_btn
        capsule_layout.addWidget(self.smart_paste_btn)

        self.url_input = QLineEdit(self.search_capsule)
        self.url_input.setObjectName("CapsuleUrlInput")
        self.url_input.setPlaceholderText(tr("url_or_search_placeholder"))
        self.url_input.setClearButtonEnabled(True)
        self.url_input.setFixedHeight(38)
        self.url_input.textChanged.connect(self.on_text_changed)
        self.url_input.returnPressed.connect(self.on_input_submit)
        capsule_layout.addWidget(self.url_input, stretch=1)

        self.inspect_btn = QPushButton(self.search_capsule)
        self.inspect_btn.setObjectName("btn_capsule_inspect")
        self.inspect_btn.setIcon(get_colored_icon("assets/icons/search-lens.svg", "#ffffff"))
        self.inspect_btn.setIconSize(QSize(18, 18))
        self.inspect_btn.setFixedSize(40, 38)
        self.inspect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.inspect_btn.setToolTip(tr("tooltip_search_inspect"))
        self.inspect_btn.clicked.connect(self.on_input_submit)
        capsule_layout.addWidget(self.inspect_btn)

        capsule_outer_layout.addWidget(self.search_capsule)
        main_layout.addLayout(capsule_outer_layout)

        # ── Result Stack ──────────────────────────────────────────────────────
        self.result_stack = QStackedWidget()
        main_layout.addWidget(self.result_stack)

        # Index 0: URL mode — scrollable container
        self.page_single_scroll = QScrollArea()
        self.page_single_scroll.setWidgetResizable(True)
        self.page_single_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page_single_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page_single_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.page_single_scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                border: none;
                background: transparent;
                width: 7px;
                margin: 4px 0px 4px 0px;
            }
            QScrollBar::handle:vertical {
                background: #334155;
                min-height: 32px;
                border-radius: 3px;
            }
            QScrollBar::handle:vertical:hover {
                background: #64748b;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                border: none;
                background: none;
                height: 0px;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: none;
            }
        """)

        self.page_single = QWidget()
        self.page_single.setStyleSheet("background: transparent;")
        page_single_layout = QVBoxLayout(self.page_single)
        page_single_layout.setContentsMargins(16, 2, 16, 8)
        page_single_layout.setSpacing(8)

        self.empty_state_widget = EmptyStateWidget(
            "assets/icons/search-lens.svg",
            tr("empty_home_title"),
            tr("empty_home_sub"),
            self,
            image_path="assets/images/home_empty.png",
            theme_manager=self.main_app.theme_manager,
        )
        self.empty_state_widget.hide()
        page_single_layout.addWidget(self.empty_state_widget)

        # ── Welcome and quick-actions dashboard ───────────────────────────────
        self.guide_dashboard = SearchGuideWidget(
            theme_manager=self.main_app.theme_manager,
            parent=self.page_single,
        )
        self.guide_dashboard.quick_paste_requested.connect(self.quick_paste_action)
        self.guide_dashboard.quick_search_requested.connect(self.quick_search_action)
        self.guide_dashboard.quick_settings_requested.connect(self.quick_settings_action)
        self.guide_dashboard.platform_selected.connect(self.on_platform_clicked)
        self.guide_dashboard.clipboard_link_requested.connect(self.inspect_from_search)
        page_single_layout.addWidget(self.guide_dashboard)

        self.skeleton_card = SkeletonVideoCard(
            self.page_single, theme_manager=self.main_app.theme_manager
        )
        self.skeleton_card.hide()
        page_single_layout.addWidget(self.skeleton_card)

        self.content_container = QWidget()
        self.content_container.hide()
        self.content_layout = QVBoxLayout(self.content_container)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(10)

        # ── Shared Single-Video Panel ─────────────────────────────────────────
        self.preview_widget = SingleVideoPanel(self.main_app)
        self.preview_widget.download_requested.connect(self.start_download)
        self.preview_widget.cancel_requested.connect(self.cancel_action)
        self.content_layout.addWidget(self.preview_widget)
        self.content_layout.addStretch()

        self.info_card = self.preview_widget.info_card
        self.settings_card = self.preview_widget.settings_card
        self.thumb_label = self.preview_widget.thumb_label
        self.title_label = self.preview_widget.title_label
        self.duration_label = self.preview_widget.duration_label
        self.format_combo = self.preview_widget.format_combo
        self.sub_cb = self.preview_widget.sub_cb
        self.sub_combo = self.preview_widget.sub_combo
        self.remember_choice_cb = self.preview_widget.remember_choice_cb

        page_single_layout.addWidget(self.content_container)
        self.page_single_scroll.setWidget(self.page_single)
        self.result_stack.addWidget(self.page_single_scroll)

        # Index 1: Playlist mode — PlaylistPanel
        self.page_playlist_scroll = QScrollArea()
        self.page_playlist_scroll.setWidgetResizable(True)
        self.page_playlist_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page_playlist_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.page_playlist_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.page_playlist_scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                border: none;
                background: transparent;
                width: 7px;
                margin: 4px 0px 4px 0px;
            }
            QScrollBar::handle:vertical {
                background: #334155;
                min-height: 32px;
                border-radius: 3px;
            }
            QScrollBar::handle:vertical:hover {
                background: #64748b;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                border: none;
                background: none;
                height: 0px;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: none;
            }
        """)

        self.page_playlist = QWidget()
        self.page_playlist.setStyleSheet("background: transparent;")
        self.page_pl_layout = QVBoxLayout(self.page_playlist)
        self.page_pl_layout.setContentsMargins(16, 2, 16, 8)
        self.page_pl_layout.setSpacing(10)

        self.playlist_widget = PlaylistPanel(self.main_app)
        self.playlist_widget.download_requested.connect(self.start_download)
        self.playlist_widget.cancel_requested.connect(self.cancel_action)
        self.page_pl_layout.addWidget(self.playlist_widget)
        self.page_pl_layout.addStretch()

        self.pl_select_all_cb = self.playlist_widget.pl_select_all_cb
        self.pl_scroll = self.playlist_widget.pl_scroll

        self.page_playlist_scroll.setWidget(self.page_playlist)
        self.result_stack.addWidget(self.page_playlist_scroll)

        # Index 2: YouTube Search results
        self.page_search_results = QWidget()
        page_search_layout = QVBoxLayout(self.page_search_results)
        page_search_layout.setContentsMargins(0, 0, 0, 0)
        page_search_layout.setSpacing(8)
        self._init_search_ui(page_search_layout)
        self.result_stack.addWidget(self.page_search_results)

        # ── Action Buttons (Download Now & Cancel) ────────────────────────────
        self.home_controls_layout = QHBoxLayout()
        self.cancel_btn = QPushButton(tr("btn_cancel"), self)
        self.cancel_btn.setObjectName("btn_cancel_inline")
        self.cancel_btn.setFixedHeight(40)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.cancel_action)
        self.home_controls_layout.addWidget(self.cancel_btn)

        self.home_controls_layout.addStretch()

        self.download_btn = QPushButton(tr("start_download"), self)
        self.download_btn.setObjectName("btn_download_inline")
        self.download_btn.setFixedHeight(40)
        self.download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_btn.hide()
        self.download_btn.setEnabled(False)
        self.download_btn.clicked.connect(self.start_download)
        self.home_controls_layout.addWidget(self.download_btn)
        main_layout.addLayout(self.home_controls_layout)

    def _init_search_ui(self, page_search_layout):
        self.search_empty_state = EmptyStateWidget(
            "assets/icons/search-lens.svg",
            tr("search_empty_title"),
            tr("search_empty_sub"),
            self,
            image_path="assets/images/home_empty.png",
            theme_manager=self.main_app.theme_manager,
        )
        page_search_layout.addWidget(self.search_empty_state)

        self.search_scroll_area = QScrollArea(self)
        self.search_scroll_area.setWidgetResizable(True)
        self.search_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.search_scroll_area.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
        )
        self.search_results_container = QWidget()
        self.search_results_container.setStyleSheet("background: transparent;")
        self.search_results_layout = QVBoxLayout(self.search_results_container)
        self.search_results_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.search_results_layout.setSpacing(8)
        self.search_results_layout.setContentsMargins(0, 0, 0, 0)
        self.search_scroll_area.setWidget(self.search_results_container)
        self.search_scroll_area.hide()
        page_search_layout.addWidget(self.search_scroll_area)

        self.load_more_btn = QPushButton(tr("search_load_more"), self)
        self.load_more_btn.clicked.connect(self.load_more_results)
        self.load_more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.load_more_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {self.main_app.theme_manager.get_accent_hex()};
                border: none;
                padding: 6px 12px;
                font-size: 14px;
                font-weight: bold;
                text-decoration: underline;
            }}
            QPushButton:hover {{
                color: {self.main_app.theme_manager.get_accent_hex()};
                opacity: 0.8;
            }}
            QPushButton:disabled {{
                color: gray;
                text-decoration: none;
            }}
        """)
        self.load_more_btn.hide()
        page_search_layout.addWidget(self.load_more_btn)

        self.load_more_spinner = LoadingSpinner(
            size=28, color=self.main_app.theme_manager.get_accent_hex(), parent=self
        )
        self.load_more_spinner.hide()

    def on_platform_clicked(self, name):
        self.url_input.setFocus()
        hint = tr("platform_hint_prefix")
        self.url_input.setPlaceholderText(f"{hint} {name}...")

    def inspect_from_search(self, url):
        if url:
            self.url_input.setText(url)
            self.on_input_submit()

    def showEvent(self, event):
        super().showEvent(event)
        self.guide_dashboard.check_clipboard_link()

    # ──────────────────────────── Layout & State ─────────────────────────────

    def setup_single_layout(self):
        if self.settings_card.parent() != self.content_container:
            self.content_layout.insertWidget(1, self.settings_card)
        if self.download_btn.parent() != self:
            self.home_controls_layout.addWidget(self.download_btn)
        if self.cancel_btn.parent() != self:
            self.home_controls_layout.insertWidget(0, self.cancel_btn)

    def setup_playlist_layout(self):
        self.cancel_btn.hide()
        self.cancel_btn.setEnabled(False)
        self.download_btn.hide()
        self.download_btn.setEnabled(False)

    def reset_ui_state(self):
        self.setup_single_layout()
        self.title_label.setText("")
        self.title_label.setToolTip("")
        self.duration_label.setText("")
        self.thumb_label.hide()
        self.thumb_label.clear()
        self.clean_title = "video"
        self.format_combo.clear()
        self.format_combo.addItem(tr("waiting_url"), "")
        self.format_combo.setEnabled(False)
        self.download_btn.setEnabled(False)
        self.download_btn.hide()
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.hide()
        self.sub_cb.hide()
        self.sub_combo.hide()
        self.info_card.hide()
        self.settings_card.hide()
        self.content_container.hide()
        if hasattr(self, "skeleton_card"):
            self.skeleton_card.hide()
        if hasattr(self, "preview_widget"):
            self.preview_widget.reset()
        self.empty_state_widget.hide_loading()
        self.empty_state_widget.hide()
        self.guide_dashboard.show()
        if hasattr(self, "playlist_widget"):
            self.playlist_widget.reset()
        if hasattr(self, "result_stack"):
            self.result_stack.setCurrentIndex(0)
        self.search_results_controller.clear_results()
        if hasattr(self, "search_scroll_area"):
            self.search_scroll_area.hide()
        self._current_mode = "idle"
        self.is_playlist_mode = False

    def cancel_action(self):
        dialog = getattr(self.main_app, "_add_download_dialog", None)
        if (
            dialog is not None
            and getattr(dialog, "search_page", None) is self
            and dialog.isVisible()
        ):
            dialog.show_input_page()
            return
        self._quick_download_request = None
        if hasattr(self, "url_input"):
            self.url_input.clear()
        self.reset_ui_state()

    # ──────────────────────────── Input Logic ────────────────────────────────

    def paste_text(self):
        clipboard = QApplication.clipboard()
        self.url_input.setText(clipboard.text())

    def quick_paste_action(self):
        self.paste_text()
        self.on_input_submit()

    def quick_search_action(self):
        self.url_input.setFocus()
        self.url_input.selectAll()

    def quick_settings_action(self):
        """Close the add dialog before showing the main-window settings page."""
        dialog = getattr(self.main_app, "_add_download_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.close()
        self.main_app.navigation_controller.change_page(3)

    def cancel_active_workers(self):
        self.search_workflow_controller.cancel_active_workers()

    def on_text_changed(self, text):
        if not text:
            self.cancel_active_workers()
            self.reset_ui_state()

    def _is_url(self, text):
        t = text.strip().lower()
        if t.startswith("dl:"):
            t = t[3:].strip()
        if t.startswith(("http://", "https://", "www.")):
            return True
        known_domains = (
            "youtube.com/",
            "youtu.be/",
            "facebook.com/",
            "fb.watch/",
            "tiktok.com/",
            "instagram.com/",
            "twitter.com/",
            "x.com/",
            "soundcloud.com/",
        )
        return any(d in t for d in known_domains)

    def on_input_submit(self):
        text = self.url_input.text().strip()
        if not text:
            return
        self.cancel_active_workers()
        if self._is_url(text):
            if text.lower().startswith("dl:"):
                text = text[3:].strip()
            if not text.lower().startswith(("http://", "https://")):
                text = "https://" + text
                self.url_input.blockSignals(True)
                self.url_input.setText(text)
                self.url_input.blockSignals(False)
            self.inspect_url()
        else:
            self.perform_search()

    # ─────────────────────────── Inspect URL ─────────────────────────────────

    def inspect_url(self):
        url = self.url_input.text()
        if (
            hasattr(self, "preview_widget")
            and hasattr(self.preview_widget, "clean_title")
            and not self.is_playlist_mode
        ):
            self.clean_title = self.preview_widget.clean_title.strip()
        if not url:
            self.title_label.setText(tr("err_empty_url"))
            return
        if "watch?v=" in url and "list=" in url:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(tr("playlist_detected_title"))
            msg_box.setText(tr("playlist_detected_msg"))
            btn_playlist = msg_box.addButton(
                tr("btn_all_playlist"), QMessageBox.ButtonRole.ActionRole
            )
            btn_video = msg_box.addButton(tr("btn_just_video"), QMessageBox.ButtonRole.ActionRole)
            msg_box.addButton(tr("msg_cancel"), QMessageBox.ButtonRole.RejectRole)
            msg_box.exec()
            if msg_box.clickedButton() == btn_video:
                url = re.sub(r"&list=[^&]+", "", url)
                url = url.split("&")[0]
            elif msg_box.clickedButton() == btn_playlist:
                match = re.search(r"list=([^&]+)", url)
                if match:
                    list_id = match.group(1)
                    if list_id.startswith(("PL", "OL", "UL", "UU")):
                        url = f"https://www.youtube.com/playlist?list={list_id}"
            else:
                return
        else:
            if "youtu.be" in url or "shorts" in url:
                url = url.split("?")[0]
            elif "watch?v=" in url:
                url = url.split("&")[0]

        self.cancel_active_workers()
        self._last_inspect_thumbnail_data = b""
        self.url_input.blockSignals(True)
        self.url_input.setText(url)
        self.url_input.blockSignals(False)

        self.title_label.setText(tr("searching"))
        self.duration_label.setText("")
        self.title_label.setToolTip("")
        self.format_combo.setEnabled(False)
        self.download_btn.setEnabled(False)
        if hasattr(self, "cancel_btn"):
            self.cancel_btn.setEnabled(False)

        self.content_container.hide()
        self.info_card.hide()
        self.settings_card.hide()
        self.empty_state_widget.hide()
        self.guide_dashboard.hide()
        if hasattr(self, "skeleton_card"):
            self.skeleton_card.show()
        self.result_stack.setCurrentIndex(0)

        self.search_workflow_controller.start_inspection(url)

    def on_inspect_success(
        self, title, duration_secs, image_data, format_list, subtitles_dict=None, extra_info=None
    ):
        # ── إصلاح A12: reset playlist state عند فحص فيديو منفرد ──
        self.is_playlist_mode = False
        self.selected_playlist_entries = []
        # ── نهاية الإصلاح ──
        if not self._quick_download_request and self._is_add_download_dialog_flow():
            if hasattr(self, "skeleton_card"):
                self.skeleton_card.hide()
            self.empty_state_widget.hide_loading()
            self.empty_state_widget.hide()
            self.inspect_btn.setEnabled(True)
            self.url_input.setEnabled(True)
            QTimer.singleShot(
                0,
                lambda: self._open_advanced_single_dialog(
                    title,
                    duration_secs,
                    image_data,
                    format_list,
                    subtitles_dict or {},
                    extra_info or {},
                ),
            )
            return
        if hasattr(self, "skeleton_card"):
            self.skeleton_card.hide()
        self.preview_widget.populate(
            title, duration_secs, image_data, format_list, subtitles_dict, extra_info
        )
        self.clean_title = self.preview_widget.clean_title

        self.empty_state_widget.hide_loading()
        self.empty_state_widget.hide()
        self.content_container.show()
        self.info_card.show()
        self.settings_card.show()
        self.inspect_btn.setEnabled(True)
        self.url_input.setEnabled(True)
        if self._quick_download_request:
            options = dict(self._quick_download_request)
            QTimer.singleShot(
                0, lambda formats=list(format_list), request=options:
                    self._run_quick_single_download(formats, request)
            )

    def _is_add_download_dialog_flow(self):
        dialog = getattr(self.main_app, "_add_download_dialog", None)
        return dialog is not None and getattr(dialog, "search_page", None) is self

    def _return_to_add_download_input(self):
        dialog = getattr(self.main_app, "_add_download_dialog", None)
        if dialog is not None and getattr(dialog, "search_page", None) is self:
            dialog.show_input_page()
            return
        self.reset_ui_state()

    def _open_advanced_single_dialog(
        self, title, duration, image_data, format_list, subtitles, extra_info
    ):
        thumbnail_data = image_data or self._last_inspect_thumbnail_data
        dialog = FormatOptionsDialog(
            self.main_app,
            self.url_input.text().strip(),
            title,
            duration,
            thumbnail_data,
            extra_info.get("format_options", []),
            subtitles,
            extra_info,
            parent=self.window(),
        )
        self._active_advanced_options_dialog = dialog
        try:
            dialog_result = dialog.exec()
        finally:
            self._active_advanced_options_dialog = None
        if dialog_result == QDialog.DialogCode.Accepted and dialog.download_payload:
            pixmap = QPixmap()
            if thumbnail_data:
                pixmap.loadFromData(thumbnail_data)
            self._queue_advanced_jobs(
                [dialog.download_payload],
                thumbnail_pixmap=pixmap if not pixmap.isNull() else None,
            )
        else:
            self._return_to_add_download_input()

    def _open_advanced_playlist_dialog(self, title, image_data, entries):
        thumbnail_data = image_data or self._last_inspect_thumbnail_data
        dialog = PlaylistOptionsDialog(
            self.main_app,
            self.url_input.text().strip(),
            title,
            thumbnail_data,
            entries,
            parent=self.window(),
        )
        self._active_advanced_options_dialog = dialog
        try:
            dialog_result = dialog.exec()
        finally:
            self._active_advanced_options_dialog = None
        if dialog_result == QDialog.DialogCode.Accepted and dialog.download_payload:
            pixmap = QPixmap()
            if thumbnail_data:
                pixmap.loadFromData(thumbnail_data)
            self._queue_advanced_jobs(
                dialog.download_payload.get("jobs", []),
                thumbnail_pixmap=pixmap if not pixmap.isNull() else None,
                is_playlist=not dialog.is_multi_url,
            )
        else:
            self._return_to_add_download_input()

    def _queue_advanced_jobs(self, jobs, thumbnail_pixmap=None, is_playlist=False):
        if not jobs:
            self._return_to_add_download_input()
            return

        for job in jobs:
            self.main_app.download_controller.create_download_card(
                url=job["url"],
                title=job["title"],
                format_code=job["format_code"],
                save_path=job["save_path"],
                sub_lang=None,
                is_playlist_sub=job.get("is_playlist_sub", is_playlist),
                media_type=job["media_type"],
                duration=job["duration"],
                thumbnail_pixmap=thumbnail_pixmap,
                thumbnail_url=job.get("thumbnail_url"),
                download_options=job.get("download_options"),
            )

        self.main_app.page_downloads.check_empty_state()
        self.main_app.download_manager.process_queue()
        self.url_input.clear()
        dialog = getattr(self.main_app, "_add_download_dialog", None)
        if dialog is not None and getattr(dialog, "search_page", None) is self:
            dialog.accept_download()

    def on_inspect_thumbnail_loaded(self, data):
        if data:
            self._last_inspect_thumbnail_data = data
            pixmap = QPixmap()
            if pixmap.loadFromData(data):
                active_dialog = self._active_advanced_options_dialog
                if active_dialog is not None and hasattr(active_dialog, "thumbnail_label"):
                    active_dialog.thumbnail_label.setPixmap(
                        pixmap.scaled(
                            144,
                            81,
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                if self.is_playlist_mode:
                    self.current_pl_image = data
                    self.playlist_widget.set_playlist_thumbnail(pixmap)
                else:
                    self.thumb_label.setPixmap(pixmap)
                    self.thumb_label._pixmap = pixmap
                    self.thumb_label.show()

    def on_playlist_success(self, title, image_data, entries):
        if len(entries) >= 200:
            reply = QMessageBox.warning(
                self,
                tr("warning"),
                tr("playlist_large_warning").format(count=len(entries)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.No:
                self.empty_state_widget.hide_loading()
                self.reset_ui_state()
                self.inspect_btn.setEnabled(True)
                self.url_input.setEnabled(True)
                return

        if not self._quick_download_request and self._is_add_download_dialog_flow():
            self.empty_state_widget.hide_loading()
            self.empty_state_widget.hide()
            self.reset_ui_state()
            self.inspect_btn.setEnabled(True)
            self.url_input.setEnabled(True)
            QTimer.singleShot(
                0,
                lambda: self._open_advanced_playlist_dialog(title, image_data, entries),
            )
            return

        self.empty_state_widget.hide_loading()
        self.empty_state_widget.hide()
        self.reset_ui_state()
        self.is_playlist_mode = True
        self.current_pl_title = title
        self.current_pl_image = image_data

        self.guide_dashboard.hide()
        if hasattr(self, "content_container"):
            self.content_container.hide()
        if hasattr(self, "skeleton_card"):
            self.skeleton_card.hide()

        self.playlist_widget.populate(title, image_data, entries)
        self.playlist_widget.show()
        if hasattr(self, "page_playlist"):
            self.page_playlist.show()
        if hasattr(self, "page_playlist_scroll"):
            self.page_playlist_scroll.show()

        self.clean_title = self.playlist_widget.clean_title
        self.setup_playlist_layout()
        self.result_stack.setCurrentIndex(1)
        self.inspect_btn.setEnabled(True)
        self.url_input.setEnabled(True)
        if self._quick_download_request:
            options = dict(self._quick_download_request)
            QTimer.singleShot(
                0, lambda request=options: self._run_quick_playlist_download(request)
            )

    def update_playlist_thumb(self, index, data):
        self.playlist_widget.update_playlist_thumb(index, data)

    def toggle_all_playlist_items(self):
        self.playlist_widget.toggle_all_playlist_items()

    def on_inspect_error(self, error_msg):
        self._quick_download_request = None
        if hasattr(self, "skeleton_card"):
            self.skeleton_card.hide()
        self.empty_state_widget.hide_loading()
        self.reset_ui_state()
        self.guide_dashboard.hide()
        self.empty_state_widget.hide()
        self.content_container.show()
        self.info_card.show()
        self.title_label.setText(error_msg)
        self.inspect_btn.setEnabled(True)
        self.url_input.setEnabled(True)

    @staticmethod
    def _select_quick_format_index(format_list, media_mode, quality):
        candidates = []
        for index, item in enumerate(format_list):
            if item.get("type") != media_mode:
                continue
            height = None
            match = re.search(r"height<=\s*(\d+)", str(item.get("format_code", "")))
            if match:
                height = int(match.group(1))
            candidates.append((index, item, height))

        if not candidates:
            return -1
        if quality == "worst":
            return candidates[-1][0]
        if media_mode == "video" and isinstance(quality, int):
            eligible = [
                candidate for candidate in candidates
                if candidate[2] is not None and candidate[2] <= quality
            ]
            return max(eligible, key=lambda candidate: candidate[2])[0] if eligible else -1
        return candidates[0][0]

    def _run_quick_single_download(self, format_list, options):
        if not self._quick_download_request:
            return
        mode = options.get("mode")
        quality = options.get(
            "audio_quality" if mode == "audio" else "video_quality", "best"
        )
        index = self._select_quick_format_index(format_list, mode, quality)
        self._quick_download_request = None
        if index < 0 or index >= self.preview_widget.format_combo.count():
            QMessageBox.warning(
                self, tr("warning"), tr("add_dialog_quick_format_unavailable")
            )
            return
        self.preview_widget._on_tab_changed(mode)
        self.preview_widget.format_combo.setCurrentIndex(index)
        QTimer.singleShot(0, self.start_download)

    @staticmethod
    def _quick_playlist_format(mode, quality):
        if mode == "audio":
            audio_format = "worstaudio" if quality == "worst" else "bestaudio"
            return f"audio:{audio_format}:m4a:128"
        if quality == "worst":
            return "worstvideo+worstaudio/worst"
        if isinstance(quality, int):
            return (
                f"bestvideo[height<={quality}]+bestaudio/"
                f"best[height<={quality}]/best"
            )
        return "bestvideo+bestaudio/best"

    def _run_quick_playlist_download(self, options):
        if not self._quick_download_request:
            return
        mode = options.get("mode")
        quality = options.get(
            "audio_quality" if mode == "audio" else "video_quality", "best"
        )
        format_code = self._quick_playlist_format(mode, quality)
        label_key = (
            "add_dialog_quick_audio_action"
            if mode == "audio"
            else "add_dialog_quick_video_action"
        )
        combo = self.playlist_widget.format_combo
        combo.blockSignals(True)
        combo.addItem(tr(label_key), format_code)
        combo.setCurrentIndex(combo.count() - 1)
        combo.blockSignals(False)
        self._quick_download_request = None
        QTimer.singleShot(0, self.start_download)

    def inspect_custom_links(self, urls):
        self.cancel_active_workers()
        self._last_inspect_thumbnail_data = b""

        self.title_label.setText(tr("searching"))
        self.duration_label.setText("")
        self.title_label.setToolTip("")
        self.format_combo.setEnabled(False)
        self.download_btn.setEnabled(False)
        if hasattr(self, "cancel_btn"):
            self.cancel_btn.setEnabled(False)

        self.content_container.hide()
        self.info_card.hide()
        self.settings_card.hide()
        self.empty_state_widget.show_loading(tr("searching"))
        self.empty_state_widget.show()
        self.guide_dashboard.hide()
        self.result_stack.setCurrentIndex(0)

        self.search_workflow_controller.start_inspection(urls)

    # ─────────────────────────── Download ────────────────────────────────────

    def start_download(self):
        url = self.url_input.text()
        if (
            hasattr(self, "preview_widget")
            and hasattr(self.preview_widget, "clean_title")
            and not self.is_playlist_mode
        ):
            self.clean_title = self.preview_widget.clean_title
        if not url and not self.is_playlist_mode:
            return
        mgr = self.main_app.settings_manager
        video_container = mgr.get("video_container", "mp4")
        audio_container = mgr.get("audio_container", "mp3")
        download_path_type = mgr.get("download_path_type", "always_ask")
        custom_path = mgr.get("custom_path", "")

        if download_path_type == "downloads":
            target_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        elif download_path_type == "custom" and custom_path:
            try:
                os.makedirs(custom_path, exist_ok=True)
                target_dir = custom_path
            except Exception:
                target_dir = self.main_app.last_save_dir
                download_path_type = "always_ask"
        else:
            target_dir = self.main_app.last_save_dir

        if self.is_playlist_mode:
            format_code = self.playlist_widget.format_combo.currentData()
        else:
            format_code = self.preview_widget.format_combo.currentData()

        is_audio = format_code.startswith("audio:")
        codec = audio_container if is_audio else None
        filter_str = build_media_save_filters(video_container, audio_container, is_audio)

        if self.is_playlist_mode:
            selected = self.playlist_widget.get_selected_entries()
            if not selected:
                QMessageBox.warning(self, tr("warning"), tr("select_at_least_one"))
                return
            self.selected_playlist_entries = selected
            if download_path_type == "always_ask":
                save_dir = QFileDialog.getExistingDirectory(
                    self, tr("dialog_select_playlist"), target_dir
                )
                if not save_dir:
                    return
            else:
                save_dir = target_dir
            self.main_app.last_save_dir = save_dir
            self.main_app.save_settings(save_dir)
            is_audio = format_code.startswith("audio:")
            playlist_target_dir = save_dir if is_audio else os.path.join(save_dir, self.clean_title)
            if not is_audio and not os.path.exists(playlist_target_dir):
                os.makedirs(playlist_target_dir, exist_ok=True)
            for entry in self.selected_playlist_entries:
                vid_url = entry["url"]
                clean_vid_title = clean_and_shorten_title(entry["title"])
                if is_audio:
                    ext = f".{audio_container}"
                    final_title = clean_vid_title
                else:
                    ext = f".{video_container}"
                    original_index = entry.get("original_index", 1)
                    final_title = f"{original_index}. {clean_vid_title}"
                save_path = os.path.join(playlist_target_dir, f"{final_title}{ext}")
                counter = 1
                base, ext_orig = os.path.splitext(save_path)
                while os.path.exists(save_path):
                    save_path = f"{base}_{counter}{ext_orig}"
                    counter += 1
                thumb_pixmap = entry.get("thumb_pixmap")
                if not thumb_pixmap and hasattr(self, "current_pl_image") and self.current_pl_image:
                    pix = QPixmap()
                    pix.loadFromData(self.current_pl_image)
                    thumb_pixmap = pix
                is_playlist_sub = (
                    self.playlist_widget.sub_cb.isVisible()
                    and self.playlist_widget.sub_cb.isChecked()
                )
                _sub_lang = mgr.get("primary_sub_lang", "ar") if is_playlist_sub else None

                self.main_app.download_controller.create_download_card(
                    url=vid_url,
                    title=final_title,
                    format_code=format_code,
                    save_path=save_path,
                    sub_lang=_sub_lang,
                    is_playlist_sub=is_playlist_sub,
                    media_type="audio" if format_code.startswith("audio:") else "video",
                    duration=tr("playlist_item_duration"),
                    thumbnail_pixmap=thumb_pixmap,
                    thumbnail_url=entry.get("thumbnail"),
                )
            self.main_app.page_downloads.check_empty_state()
            self.is_playlist_mode = False
            self.selected_playlist_entries.clear()
        else:
            if download_path_type == "always_ask":
                save_path, selected_filter = QFileDialog.getSaveFileName(
                    self,
                    tr("dialog_save_media_as"),
                    os.path.join(target_dir, self.clean_title),
                    filter_str,
                )
                if not save_path:
                    return
                if format_code.startswith("audio:"):
                    if not save_path.lower().endswith(f".{codec}"):
                        save_path += f".{codec}"
                else:
                    for ext in ["mp4", "mkv", "mov", "webm"]:
                        if ext in selected_filter.lower():
                            if not save_path.lower().endswith(f".{ext}"):
                                save_path += f".{ext}"
                            break
            else:
                ext = f".{codec}" if format_code.startswith("audio:") else f".{video_container}"
                save_path = os.path.join(target_dir, f"{self.clean_title}{ext}")
                counter = 1
                base, ext_orig = os.path.splitext(save_path)
                while os.path.exists(save_path):
                    save_path = f"{base}_{counter}{ext_orig}"
                    counter += 1
            self.main_app.last_save_dir = os.path.dirname(save_path)
            self.main_app.save_settings(self.main_app.last_save_dir)
            sub_lang = self.preview_widget.get_selected_sub_lang()
            duration_val = getattr(self.preview_widget, "duration_str", "00:00") or "00:00"
            thumb_pix = self.thumb_label._pixmap if hasattr(self.thumb_label, "_pixmap") else None

            self.main_app.download_controller.create_download_card(
                url=url,
                title=self.title_label.toolTip(),
                format_code=format_code,
                save_path=save_path,
                sub_lang=sub_lang,
                is_playlist_sub=False,
                media_type="audio" if format_code.startswith("audio:") else "video",
                duration=duration_val,
                thumbnail_pixmap=thumb_pix,
                thumbnail_url=getattr(self.preview_widget, "thumbnail_url", None),
            )
            self.main_app.page_downloads.check_empty_state()

        self.on_text_changed("")
        self.url_input.clear()
        self.main_app.download_manager.process_queue()
        dialog = getattr(self.main_app, "_add_download_dialog", None)
        if dialog is not None and getattr(dialog, "search_page", None) is self:
            dialog.accept_download()

    def auto_select_saved_format(self):
        self.preview_widget.auto_select_saved_format()

    def save_format_preference(self):
        self.preview_widget.save_format_preference()

    def on_remember_choice_toggled(self, checked):
        self.preview_widget.on_remember_choice_toggled(checked)

    # ──────────────────────────── YouTube Search ─────────────────────────────

    def perform_search(self):
        query = self.url_input.text().strip()
        if not query:
            return
        self._current_mode = "search"

        self.load_more_btn.hide()
        self.search_results_controller.clear_results()
        self.search_scroll_area.hide()

        self.search_empty_state.show_loading(tr("search_searching"))
        self.search_empty_state.show()
        self.download_btn.hide()
        self.result_stack.setCurrentIndex(2)

        self.search_workflow_controller.start_search(query)

    def load_more_results(self):
        if not self.search_workflow_controller.current_query:
            return
        if hasattr(self, "search_scroll_area"):
            self._saved_scroll_val = self.search_scroll_area.verticalScrollBar().value()
        self.load_more_btn.hide()

        btn_idx = self.search_results_layout.indexOf(self.load_more_btn)
        if btn_idx != -1:
            self.search_results_layout.insertWidget(
                btn_idx, self.load_more_spinner, alignment=Qt.AlignmentFlag.AlignCenter
            )
        else:
            self.search_results_layout.addWidget(
                self.load_more_spinner, alignment=Qt.AlignmentFlag.AlignCenter
            )

        self.load_more_spinner.show()
        self.load_more_spinner.start()

        self.search_workflow_controller.start_search(append=True)

    def on_search_download_requested(
        self, url, title, thumbnail_pixmap, is_playlist=False, extra_info=None
    ):
        if is_playlist:
            dialog = PlaylistSelectionDialog(
                main_app=self.main_app,
                url=url,
                placeholder_title=title,
                placeholder_pixmap=thumbnail_pixmap,
                extra_info=extra_info,
                parent=self,
            )
            dialog.exec()
        else:
            dialog = QualitySelectionDialog(
                main_app=self.main_app,
                url=url,
                placeholder_title=title,
                placeholder_pixmap=thumbnail_pixmap,
                extra_info=extra_info,
                parent=self,
            )
            dialog.exec()

    # ──────────────────────────── Icons & Theme ──────────────────────────────

    def update_icon_colors(self, icon_color):
        if hasattr(self, "package_btn") and self.package_btn:
            self.package_btn.setIcon(get_colored_icon("assets/icons/package.svg", icon_color))
        if hasattr(self, "smart_paste_btn") and self.smart_paste_btn:
            self.smart_paste_btn.setIcon(get_colored_icon("assets/icons/clipboard.svg", icon_color))
        elif hasattr(self, "paste_btn") and self.paste_btn:
            self.paste_btn.setIcon(get_colored_icon("assets/icons/clipboard.svg", icon_color))

        self.inspect_btn.setIcon(get_colored_icon("assets/icons/search-lens.svg", "#ffffff"))
        if hasattr(self, "guide_dashboard"):
            self.guide_dashboard.update_icon_colors(icon_color)
        if hasattr(self, "download_btn") and self.download_btn:
            self.download_btn.setIcon(QIcon())

        self.empty_state_widget.update_icon_color("assets/icons/search-lens.svg", icon_color)
        self.search_empty_state.update_icon_color("assets/icons/search-lens.svg", icon_color)
        if hasattr(self, "playlist_widget") and hasattr(self.playlist_widget, "sub_info_icon"):
            self.playlist_widget.sub_info_icon.setPixmap(
                get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
            )
        for card in self.search_card_widgets:
            card.update_icon_colors(icon_color)

    def update_accent_colors(self):
        if hasattr(self, "empty_state_widget") and self.empty_state_widget:
            self.empty_state_widget.update_accent_color()
        if hasattr(self, "search_empty_state") and self.search_empty_state:
            self.search_empty_state.update_accent_color()
        for card in self.search_card_widgets:
            if hasattr(card, "update_theme"):
                card.update_theme()

        is_dark = self.main_app.theme_manager.get_actual_theme() == "dark"
        accent_hex = self.main_app.theme_manager.get_accent_hex()
        accent_hover = self.main_app.theme_manager.get_accent_palette()["accent_hover_hex"]
        text_color = "#f8fafc" if is_dark else "#1e293b"
        sub_text_color = "#94a3b8" if is_dark else "#64748b"

        capsule_bg = "#0f172a" if is_dark else "#ffffff"
        capsule_border = "rgba(51, 65, 85, 0.8)" if is_dark else "#cbd5e1"
        self.search_capsule.setStyleSheet(f"""
            QFrame#SearchCapsule {{
                background-color: {capsule_bg};
                border: 1.5px solid {capsule_border};
                border-radius: 25px;
            }}
            QFrame#SearchCapsule:hover {{
                border-color: {hex_to_rgba(accent_hex, 0.5)};
            }}
        """)
        self.url_input.setStyleSheet(f"""
            QLineEdit#CapsuleUrlInput {{
                background: transparent;
                border: none;
                color: {text_color};
                font-size: 13.5px;
                padding: 0 4px;
            }}
        """)
        paste_hover = hex_to_rgba(accent_hex, 0.15 if is_dark else 0.1)
        self.smart_paste_btn.setStyleSheet(f"""
            QPushButton#btn_smart_paste {{
                background: transparent;
                border: 1px solid rgba(148, 163, 184, 0.2);
                border-radius: 19px;
            }}
            QPushButton#btn_smart_paste:hover {{
                background: {paste_hover};
                border-color: {accent_hex};
            }}
        """)
        self.smart_paste_btn.setIcon(get_colored_icon("assets/icons/clipboard.svg", text_color))
        self.inspect_btn.setStyleSheet(f"""
            QPushButton#btn_capsule_inspect {{
                background: {accent_hex};
                border: none;
                border-radius: 19px;
            }}
            QPushButton#btn_capsule_inspect:hover {{
                background: {hex_to_rgba(accent_hex, 0.8)};
            }}
        """)

        bg_card_action = "#131926" if is_dark else "#ffffff"
        border_color_action = "#1e293b" if is_dark else "#e2e8f0"
        text_color_action = "#f1f5f9" if is_dark else "#0f172a"
        action_btn_style = f"""
            QPushButton#btn_cancel_inline {{
                background-color: {bg_card_action};
                border: 1px solid {border_color_action};
                border-radius: 8px;
                padding: 8px 16px;
                color: {text_color_action};
                font-weight: bold;
                font-size: 12px;
            }}
            QPushButton#btn_cancel_inline:hover {{
                background-color: {hex_to_rgba(accent_hex, 0.1)};
                border: 1px solid {accent_hex};
            }}
            QPushButton#btn_download_inline {{
                background-color: {accent_hex};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: bold;
                font-size: 12px;
            }}
            QPushButton#btn_download_inline:hover {{
                background-color: {accent_hover};
            }}
            QPushButton#btn_download_inline:disabled {{
                background-color: {border_color_action};
                color: {sub_text_color};
            }}
        """
        self.cancel_btn.setStyleSheet(action_btn_style)
        self.download_btn.setStyleSheet(action_btn_style)

        self.guide_dashboard.update_theme()
        if hasattr(self, "playlist_widget"):
            self.playlist_widget.update_theme()
        if hasattr(self, "preview_widget"):
            self.preview_widget.update_theme()
        if hasattr(self, "skeleton_card") and hasattr(self.skeleton_card, "update_theme"):
            self.skeleton_card.update_theme()

    def retranslate_ui(self):
        if hasattr(self, "url_input"):
            self.url_input.setPlaceholderText(tr("url_or_search_placeholder"))
        if hasattr(self, "guide_dashboard"):
            self.guide_dashboard.retranslate_ui()

        if hasattr(self, "download_btn"):
            self.download_btn.setText(tr("start_download"))

        if hasattr(self, "cancel_btn"):
            self.cancel_btn.setText(tr("btn_cancel"))

        if hasattr(self, "load_more_btn"):
            self.load_more_btn.setText(tr("search_load_more"))

        if hasattr(self, "search_empty_state"):
            self.search_empty_state.title_label.setText(tr("search_empty_title"))
            if hasattr(self.search_empty_state, "subtitle_label"):
                self.search_empty_state.subtitle_label.setText(tr("search_empty_sub"))

    def show_package_dialog(self):
        dialog = PackagesDialog(self)
        dialog.exec()
