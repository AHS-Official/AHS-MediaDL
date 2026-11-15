"""
search_page.py
──────────────
الصفحة الرئيسية الموحدة: تدمج فحص الروابط (URL Inspect) والبحث في يوتيوب (YouTube Search)
في واجهة واحدة ذكية ومتكاملة.
"""
import os
import re
from collections import deque
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLineEdit, QLabel, QFrame, QScrollArea, QStackedWidget,
    QMessageBox, QFileDialog, QApplication, QGridLayout
)
from PyQt6.QtCore import Qt, QSize, QObject, QThreadPool, QTimer, pyqtSlot
from PyQt6.QtGui import QIcon, QPixmap

from core.downloader import DownloadWorker
from services.yt_dlp_service import InspectWorker, SearchWorker, ThumbnailRunnable
from gui.components.common import EmptyStateWidget, LoadingSpinner
from gui.components.cards import DownloadCard, SearchResultCard
from gui.components.dialogs import PackagesDialog, QualitySelectionDialog, PlaylistSelectionDialog
from gui.components.media_panels import SingleVideoPanel, PlaylistPanel
from gui.components.quality_tiles import SkeletonVideoCard
from utils.helpers import (
    clean_and_shorten_title, get_colored_icon, get_current_theme_color, hex_to_rgba
)
from utils.theme import get_accent_hex
from utils.download_factory import create_download_card
from utils.locales import tr


class SearchThumbnailCallback(QObject):
    """Deliver thumbnail worker signals on the SearchPage's GUI thread."""

    def __init__(self, page, generation, parent=None):
        super().__init__(parent)
        self.page = page
        self.generation = generation

    @pyqtSlot(int, bytes)
    def on_loaded(self, index, data):
        self.page._on_thumb_if_current(index, data, self.generation)

    @pyqtSlot(int)
    def on_finished(self, index):
        self.page._on_search_thumb_finished(index, self.generation)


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
        self._thumb_generation = 0
        # Search state
        self.search_card_widgets = []
        # Keep only running QRunnables. Pending work is represented by lightweight
        # (generation, index, thumbnail) tuples instead of queued QRunnable objects.
        self._thumb_runnables = {}
        self._thumb_queue = deque()
        self._max_search_thumbnail_requests = 4
        self._thumbnail_pool = QThreadPool.globalInstance()
        self.search_worker = None
        self.inspect_worker = None
        self.video_offset = 1
        self.playlist_offset = 1
        self.current_query = ""
        self._current_mode = "idle"  # idle | url | search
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
        self.smart_paste_btn.setIcon(get_colored_icon("assets/icons/clipboard.svg", get_current_theme_color()))
        self.smart_paste_btn.setIconSize(QSize(18, 18))
        self.smart_paste_btn.setFixedSize(38, 38)
        self.smart_paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.smart_paste_btn.setToolTip(tr("tooltip_paste_link", "Paste from Clipboard"))
        self.smart_paste_btn.clicked.connect(self.paste_text)
        self.paste_btn = self.smart_paste_btn
        capsule_layout.addWidget(self.smart_paste_btn)

        self.url_input = QLineEdit(self.search_capsule)
        self.url_input.setObjectName("CapsuleUrlInput")
        self.url_input.setPlaceholderText(tr("url_or_search_placeholder", "Enter media URL or search YouTube..."))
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
        self.inspect_btn.setToolTip(tr("tooltip_search_inspect", "Inspect URL or Search YouTube"))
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
            tr("empty_home_title", "Ready to Download"),
            tr("empty_home_sub", "Enter a URL to download or keywords to search YouTube."),
            self,
            image_path="assets/images/home_empty.png"
        )
        self.empty_state_widget.hide()
        page_single_layout.addWidget(self.empty_state_widget)

        # ── Guide Dashboard Widget ────────────────────────────────────────────
        self.guide_dashboard = QWidget()
        guide_layout = QVBoxLayout(self.guide_dashboard)
        guide_layout.setContentsMargins(20, 16, 20, 16)
        guide_layout.setSpacing(16)
        guide_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # 1. Header Section
        header_box = QVBoxLayout()
        header_box.setSpacing(4)
        header_box.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.guide_welcome_title = QLabel(tr("guide_welcome_title", "Welcome to AHS-MediaDL"), self.guide_dashboard)
        self.guide_welcome_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_box.addWidget(self.guide_welcome_title)

        self.guide_welcome_sub = QLabel(tr("guide_welcome_sub", "The fast and premium media downloader of your choice"), self.guide_dashboard)
        self.guide_welcome_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_box.addWidget(self.guide_welcome_sub)
        guide_layout.addLayout(header_box)

        # 2. Smart Clipboard Detection Card
        self.clipboard_card = QFrame(self.guide_dashboard)
        self.clipboard_card.setObjectName("ClipboardHeroCard")
        self.clipboard_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clipboard_card.setFixedHeight(58)
        self.clipboard_card.hide()
        self._cached_clipboard_url = ""

        clip_layout = QHBoxLayout(self.clipboard_card)
        clip_layout.setContentsMargins(14, 8, 14, 8)
        clip_layout.setSpacing(12)

        self.clip_icon_lbl = QLabel(self.clipboard_card)
        self.clip_icon_lbl.setFixedSize(28, 28)
        self.clip_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        clip_layout.addWidget(self.clip_icon_lbl)

        clip_text_layout = QVBoxLayout()
        clip_text_layout.setContentsMargins(0, 0, 0, 0)
        clip_text_layout.setSpacing(2)

        self.clip_badge_lbl = QLabel(tr("clipboard_detected_badge", "Link Detected in Clipboard"), self.clipboard_card)
        self.clip_badge_lbl.setStyleSheet("font-weight: bold; font-size: 12px; background: transparent; border: none;")
        clip_text_layout.addWidget(self.clip_badge_lbl)

        self.clipboard_url_lbl = QLabel("", self.clipboard_card)
        self.clipboard_url_lbl.setStyleSheet("font-size: 11px; background: transparent; border: none;")
        clip_text_layout.addWidget(self.clipboard_url_lbl)
        clip_layout.addLayout(clip_text_layout, stretch=1)

        self.btn_clip_action = QPushButton(tr("clipboard_detected_action", "Inspect & Download Now"), self.clipboard_card)
        self.btn_clip_action.setObjectName("btn_clip_action")
        self.btn_clip_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clip_action.setFixedHeight(32)
        self.btn_clip_action.clicked.connect(self.on_clipboard_card_clicked)
        clip_layout.addWidget(self.btn_clip_action)

        self.clipboard_card.mousePressEvent = lambda e: self.on_clipboard_card_clicked()
        guide_layout.addWidget(self.clipboard_card)

        # 3. Quick Actions row
        self.qactions_container = QFrame(self.guide_dashboard)
        self.qactions_container.setObjectName("QActionsContainer")
        qactions_layout = QHBoxLayout(self.qactions_container)
        qactions_layout.setContentsMargins(8, 4, 8, 4)
        qactions_layout.setSpacing(10)

        self.btn_quick_paste = QPushButton(tr("quick_action_paste", "Paste & Download"), self.guide_dashboard)
        self.btn_quick_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_paste.setIconSize(QSize(15, 15))
        self.btn_quick_paste.setFixedHeight(32)
        self.btn_quick_paste.clicked.connect(self.quick_paste_action)
        qactions_layout.addWidget(self.btn_quick_paste)

        self.btn_quick_search = QPushButton(tr("quick_action_search", "Search YouTube"), self.guide_dashboard)
        self.btn_quick_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_search.setIconSize(QSize(15, 15))
        self.btn_quick_search.setFixedHeight(32)
        self.btn_quick_search.clicked.connect(self.quick_search_action)
        qactions_layout.addWidget(self.btn_quick_search)

        self.btn_quick_settings = QPushButton(tr("quick_action_settings", "Open Settings"), self.guide_dashboard)
        self.btn_quick_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_settings.setIconSize(QSize(15, 15))
        self.btn_quick_settings.setFixedHeight(32)
        self.btn_quick_settings.clicked.connect(self.quick_settings_action)
        qactions_layout.addWidget(self.btn_quick_settings)

        guide_layout.addWidget(self.qactions_container)

        # 4. Supported Platforms Section
        platforms_section = QVBoxLayout()
        platforms_section.setSpacing(8)
        platforms_section.setAlignment(Qt.AlignmentFlag.AlignCenter)

        platforms_header_layout = QVBoxLayout()
        platforms_header_layout.setSpacing(2)
        platforms_header_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_platforms_title = QLabel(tr("supported_platforms_title", "Supported Platforms"), self.guide_dashboard)
        self.lbl_platforms_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        platforms_header_layout.addWidget(self.lbl_platforms_title)

        self.lbl_platforms_sub = QLabel(tr("supported_platforms_sub", "Click any platform to focus and search"), self.guide_dashboard)
        self.lbl_platforms_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        platforms_header_layout.addWidget(self.lbl_platforms_sub)
        platforms_section.addLayout(platforms_header_layout)

        self.platforms_grid = QGridLayout()
        self.platforms_grid.setSpacing(10)
        self.platforms_grid.setContentsMargins(4, 4, 4, 4)

        platforms_data = [
            ("YouTube", "assets/icons/youtube.svg", "#ef4444"),
            ("TikTok", "assets/icons/tiktok.svg", "#06b6d4"),
            ("Instagram", "assets/icons/instagram.svg", "#ec4899"),
            ("Facebook", "assets/icons/facebook.svg", "#3b82f6"),
            ("X / Twitter", "assets/icons/x-twitter.svg", "#38bdf8"),
            ("SoundCloud", "assets/icons/soundcloud.svg", "#f97316"),
        ]

        self.platform_cards = []
        for idx, (p_name, p_icon, p_color) in enumerate(platforms_data):
            p_card = QFrame(self.guide_dashboard)
            p_card.setObjectName("PlatformCard")
            p_card.setFixedSize(148, 64)
            p_card.setCursor(Qt.CursorShape.PointingHandCursor)

            p_layout = QHBoxLayout(p_card)
            p_layout.setContentsMargins(12, 8, 12, 8)
            p_layout.setSpacing(10)

            icon_lbl = QLabel(p_card)
            icon_lbl.setFixedSize(26, 26)
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_lbl.setPixmap(get_colored_icon(p_icon, p_color).pixmap(22, 22))
            p_layout.addWidget(icon_lbl)

            name_lbl = QLabel(p_name, p_card)
            name_lbl.setStyleSheet("font-weight: bold; font-size: 12px; background: transparent; border: none;")
            p_layout.addWidget(name_lbl, stretch=1)

            p_card.mousePressEvent = lambda e, name=p_name: self.on_platform_clicked(name)

            row = idx // 3
            col = idx % 3
            self.platforms_grid.addWidget(p_card, row, col)
            self.platform_cards.append((p_card, icon_lbl, name_lbl, p_icon, p_color))

        platforms_section.addLayout(self.platforms_grid)
        guide_layout.addLayout(platforms_section)

        self.guide_cards = []  # Maintain backwards compatibility
        page_single_layout.addWidget(self.guide_dashboard)
        self.update_guide_theme()

        self.skeleton_card = SkeletonVideoCard(self.page_single)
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
        self.page_playlist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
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

        self.pl_select_all_cb  = self.playlist_widget.pl_select_all_cb
        self.pl_scroll         = self.playlist_widget.pl_scroll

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
        self.cancel_btn = QPushButton(tr("btn_cancel", "Cancel"), self)
        self.cancel_btn.setObjectName("btn_cancel_inline")
        self.cancel_btn.setFixedHeight(40)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.cancel_action)
        self.home_controls_layout.addWidget(self.cancel_btn)

        self.home_controls_layout.addStretch()

        self.download_btn = QPushButton(tr("start_download", "Download Now"), self)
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
            tr("search_empty_title", "Search YouTube"),
            tr("search_empty_sub", "Enter keywords or phrases to search and download videos directly."),
            self,
            image_path="assets/images/home_empty.png"
        )
        page_search_layout.addWidget(self.search_empty_state)

        self.search_scroll_area = QScrollArea(self)
        self.search_scroll_area.setWidgetResizable(True)
        self.search_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.search_scroll_area.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.search_results_container = QWidget()
        self.search_results_container.setStyleSheet("background: transparent;")
        self.search_results_layout = QVBoxLayout(self.search_results_container)
        self.search_results_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.search_results_layout.setSpacing(8)
        self.search_results_layout.setContentsMargins(0, 0, 0, 0)
        self.search_scroll_area.setWidget(self.search_results_container)
        self.search_scroll_area.hide()
        page_search_layout.addWidget(self.search_scroll_area)

        self.load_more_btn = QPushButton(tr("search_load_more", "Load More"), self)
        self.load_more_btn.clicked.connect(self.load_more_results)
        self.load_more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.load_more_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {get_accent_hex()};
                border: none;
                padding: 6px 12px;
                font-size: 14px;
                font-weight: bold;
                text-decoration: underline;
            }}
            QPushButton:hover {{
                color: {get_accent_hex()};
                opacity: 0.8;
            }}
            QPushButton:disabled {{
                color: gray;
                text-decoration: none;
            }}
        """)
        self.load_more_btn.hide()
        page_search_layout.addWidget(self.load_more_btn)

        self.load_more_spinner = LoadingSpinner(size=28, color="#3b82f6", parent=self)
        self.load_more_spinner.hide()

    def on_platform_clicked(self, name):
        self.url_input.setFocus()
        hint = tr("platform_hint_prefix", "Paste link from or search")
        self.url_input.setPlaceholderText(f"{hint} {name}...")

    def check_clipboard_link(self):
        try:
            cb = QApplication.clipboard()
            text = cb.text().strip()
            if text and (text.startswith("http://") or text.startswith("https://")) and len(text) > 10:
                self._cached_clipboard_url = text
                short_text = text if len(text) < 50 else text[:47] + "..."
                self.clipboard_url_lbl.setText(short_text)
                self.clipboard_url_lbl.setToolTip(text)
                self.clipboard_card.show()
                return
        except Exception:
            pass
        self._cached_clipboard_url = ""
        if hasattr(self, 'clipboard_card'):
            self.clipboard_card.hide()

    def on_clipboard_card_clicked(self):
        if getattr(self, '_cached_clipboard_url', None):
            self.url_input.setText(self._cached_clipboard_url)
            self.on_input_submit()

    def inspect_from_search(self, url):
        if url:
            self.url_input.setText(url)
            self.on_input_submit()

    def showEvent(self, event):
        super().showEvent(event)
        self.check_clipboard_link()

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
        if hasattr(self, 'skeleton_card'):
            self.skeleton_card.hide()
        if hasattr(self, 'preview_widget'):
            self.preview_widget.reset()
        self.empty_state_widget.hide_loading()
        self.empty_state_widget.hide()
        self.guide_dashboard.show()
        if hasattr(self, 'thumb_workers'):
            self.thumb_workers.clear()
        if hasattr(self, 'playlist_widget'):
            self.playlist_widget.reset()
        if hasattr(self, 'result_stack'):
            self.result_stack.setCurrentIndex(0)
        self._clear_search_results()
        if hasattr(self, 'search_scroll_area'):
            self.search_scroll_area.hide()
        self._current_mode = "idle"
        self.is_playlist_mode = False

    def cancel_action(self):
        if hasattr(self, 'url_input'):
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
        self.main_app.ui_manager.change_page(3)

    def cancel_active_workers(self):
        if hasattr(self, 'search_worker') and self.search_worker is not None:
            try:
                if hasattr(self.search_worker, 'cancel'):
                    self.search_worker.cancel()
                self.search_worker.results_signal.disconnect()
                self.search_worker.error_signal.disconnect()
                self.search_worker.finished.disconnect()
                self.search_worker.finished.connect(self.search_worker.deleteLater)
            except Exception:
                pass
            self.search_worker = None

        if hasattr(self, 'inspect_worker') and self.inspect_worker is not None:
            try:
                if hasattr(self.inspect_worker, 'cancel'):
                    self.inspect_worker.cancel()
                self.inspect_worker.result_signal.disconnect()
                self.inspect_worker.playlist_signal.disconnect()
                self.inspect_worker.error_signal.disconnect()
                self.inspect_worker.thumbnail_signal.disconnect()
            except Exception:
                pass
            self.inspect_worker = None

        if hasattr(self, 'inspect_worker') and self.inspect_worker is not None:
            try:
                self.inspect_worker.result_signal.disconnect()
                self.inspect_worker.playlist_signal.disconnect()
                self.inspect_worker.error_signal.disconnect()
                self.inspect_worker.thumbnail_signal.disconnect()
            except Exception:
                pass
            self.inspect_worker = None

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
            "youtube.com/", "youtu.be/", "facebook.com/", "fb.watch/",
            "tiktok.com/", "instagram.com/", "twitter.com/", "x.com/", "soundcloud.com/"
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
        if hasattr(self, 'preview_widget') and hasattr(self.preview_widget, 'clean_title') and not self.is_playlist_mode:
            self.clean_title = self.preview_widget.clean_title.strip()
        if not url:
            self.title_label.setText(tr("err_empty_url"))
            return
        if "watch?v=" in url and "list=" in url:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(tr("playlist_detected_title"))
            msg_box.setText(tr("playlist_detected_msg"))
            btn_playlist = msg_box.addButton(tr("btn_all_playlist"), QMessageBox.ButtonRole.ActionRole)
            btn_video = msg_box.addButton(tr("btn_just_video"), QMessageBox.ButtonRole.ActionRole)
            msg_box.addButton(tr("msg_cancel"), QMessageBox.ButtonRole.RejectRole)
            msg_box.exec()
            if msg_box.clickedButton() == btn_video:
                url = re.sub(r'&list=[^&]+', '', url)
                url = url.split("&")[0]
            elif msg_box.clickedButton() == btn_playlist:
                match = re.search(r'list=([^&]+)', url)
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
        self.url_input.blockSignals(True)
        self.url_input.setText(url)
        self.url_input.blockSignals(False)

        self.title_label.setText(tr("searching"))
        self.duration_label.setText("")
        self.title_label.setToolTip("")
        self.format_combo.setEnabled(False)
        self.download_btn.setEnabled(False)
        if hasattr(self, 'cancel_btn'):
            self.cancel_btn.setEnabled(False)
        
        self.content_container.hide()
        self.info_card.hide()
        self.settings_card.hide()
        self.empty_state_widget.hide()
        self.guide_dashboard.hide()
        if hasattr(self, 'skeleton_card'):
            self.skeleton_card.show()
        self.result_stack.setCurrentIndex(0)

        self.inspect_worker = InspectWorker(url)
        self.inspect_worker.result_signal.connect(self.on_inspect_success)
        self.inspect_worker.playlist_signal.connect(self.on_playlist_success)
        self.inspect_worker.error_signal.connect(self.on_inspect_error)
        self.inspect_worker.thumbnail_signal.connect(self.on_inspect_thumbnail_loaded)
        self.inspect_worker.finished.connect(self.inspect_worker.deleteLater)
        self.inspect_worker.start()

    def on_inspect_success(self, title, duration_secs, image_data, format_list, subtitles_dict=None, extra_info=None):
        # ── إصلاح A12: reset playlist state عند فحص فيديو منفرد ──
        self.is_playlist_mode = False
        self.selected_playlist_entries = []
        # ── نهاية الإصلاح ──
        if hasattr(self, 'skeleton_card'):
            self.skeleton_card.hide()
        self.preview_widget.populate(title, duration_secs, image_data, format_list, subtitles_dict, extra_info)
        self.clean_title = self.preview_widget.clean_title

        self.empty_state_widget.hide_loading()
        self.empty_state_widget.hide()
        self.content_container.show()
        self.info_card.show()
        self.settings_card.show()
        self.inspect_btn.setEnabled(True)
        self.url_input.setEnabled(True)

    def on_inspect_thumbnail_loaded(self, data):
        if data:
            pixmap = QPixmap()
            if pixmap.loadFromData(data):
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
                tr("warning", "Warning"), 
                f"This playlist contains {len(entries)} items.\nProcessing a playlist this large may impact performance or take a long time.\n\nDo you want to continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.No:
                self.empty_state_widget.hide_loading()
                self.reset_ui_state()
                self.inspect_btn.setEnabled(True)
                self.url_input.setEnabled(True)
                return

        self.empty_state_widget.hide_loading()
        self.empty_state_widget.hide()
        self.reset_ui_state()
        self.is_playlist_mode = True
        self.current_pl_title = title
        self.current_pl_image = image_data

        self.guide_dashboard.hide()
        if hasattr(self, 'content_container'):
            self.content_container.hide()
        if hasattr(self, 'skeleton_card'):
            self.skeleton_card.hide()
        
        self.playlist_widget.populate(title, image_data, entries)
        self.playlist_widget.show()
        if hasattr(self, 'page_playlist'):
            self.page_playlist.show()
        if hasattr(self, 'page_playlist_scroll'):
            self.page_playlist_scroll.show()

        self.clean_title = self.playlist_widget.clean_title
        self.setup_playlist_layout()
        self.result_stack.setCurrentIndex(1)
        self.inspect_btn.setEnabled(True)
        self.url_input.setEnabled(True)

    def update_playlist_thumb(self, index, data):
        self.playlist_widget.update_playlist_thumb(index, data)

    def toggle_all_playlist_items(self):
        self.playlist_widget.toggle_all_playlist_items()

    def on_inspect_error(self, error_msg):
        if hasattr(self, 'skeleton_card'):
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

    def inspect_custom_links(self, urls):
        self.cancel_active_workers()
        
        self.title_label.setText(tr("searching"))
        self.duration_label.setText("")
        self.title_label.setToolTip("")
        self.format_combo.setEnabled(False)
        self.download_btn.setEnabled(False)
        if hasattr(self, 'cancel_btn'):
            self.cancel_btn.setEnabled(False)
        
        self.content_container.hide()
        self.info_card.hide()
        self.settings_card.hide()
        self.empty_state_widget.show_loading(tr("searching"))
        self.empty_state_widget.show()
        self.guide_dashboard.hide()
        self.result_stack.setCurrentIndex(0)

        self.inspect_worker = InspectWorker(urls)
        self.inspect_worker.result_signal.connect(self.on_inspect_success)
        self.inspect_worker.playlist_signal.connect(self.on_playlist_success)
        self.inspect_worker.error_signal.connect(self.on_inspect_error)
        self.inspect_worker.thumbnail_signal.connect(self.on_inspect_thumbnail_loaded)
        self.inspect_worker.finished.connect(self.inspect_worker.deleteLater)
        self.inspect_worker.start()

    # ─────────────────────────── Download ────────────────────────────────────

    def start_download(self):
        url = self.url_input.text()
        if hasattr(self, 'preview_widget') and hasattr(self.preview_widget, 'clean_title') and not self.is_playlist_mode:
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

        if format_code.startswith("audio:"):
            codec = audio_container
            filter_str = f"Audio Files (*.{codec})"
        else:
            all_filters = {
                "mp4": "MP4 Video (*.mp4)",
                "mkv": "MKV Video (*.mkv)",
                "mov": "MOV Video (*.mov)",
                "webm": "WebM Video (*.webm)"
            }
            pref_filter = all_filters.get(video_container, "MP4 Video (*.mp4)")
            other_filters = [f for k, f in all_filters.items() if k != video_container]
            filter_str = f"{pref_filter};;{';;'.join(other_filters)}"

        if self.is_playlist_mode:
            selected = self.playlist_widget.get_selected_entries()
            if not selected:
                QMessageBox.warning(self, tr("warning", "Warning"), tr("select_at_least_one", "Please select at least one video to download."))
                return
            self.selected_playlist_entries = selected
            if download_path_type == "always_ask":
                save_dir = QFileDialog.getExistingDirectory(self, tr("dialog_select_playlist", "Select Folder for Playlist"), target_dir)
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
                vid_url = entry['url']
                clean_vid_title = clean_and_shorten_title(entry['title'])
                if is_audio:
                    ext = f".{audio_container}"
                    final_title = clean_vid_title
                else:
                    ext = f".{video_container}"
                    original_index = entry.get('original_index', 1)
                    final_title = f"{original_index}. {clean_vid_title}"
                save_path = os.path.join(playlist_target_dir, f"{final_title}{ext}")
                counter = 1
                base, ext_orig = os.path.splitext(save_path)
                while os.path.exists(save_path):
                    save_path = f"{base}_{counter}{ext_orig}"
                    counter += 1
                thumb_pixmap = entry.get('thumb_pixmap')
                if not thumb_pixmap and hasattr(self, 'current_pl_image') and self.current_pl_image:
                    pix = QPixmap()
                    pix.loadFromData(self.current_pl_image)
                    thumb_pixmap = pix
                is_playlist_sub = self.playlist_widget.sub_cb.isVisible() and self.playlist_widget.sub_cb.isChecked()
                _sub_lang = mgr.get("primary_sub_lang", "ar") if is_playlist_sub else None
                
                create_download_card(
                    main_app=self.main_app,
                    url=vid_url,
                    title=final_title,
                    format_code=format_code,
                    save_path=save_path,
                    sub_lang=_sub_lang,
                    is_playlist_sub=is_playlist_sub,
                    media_type="audio" if format_code.startswith("audio:") else "video",
                    duration=tr("playlist_item_duration"),
                    thumbnail_pixmap=thumb_pixmap,
                    thumbnail_url=entry.get("thumbnail")
                )
            self.main_app.page_downloads.check_empty_state()
            self.is_playlist_mode = False
            self.selected_playlist_entries.clear()
        else:
            if download_path_type == "always_ask":
                save_path, selected_filter = QFileDialog.getSaveFileName(
                    self, tr("dialog_save_media_as", "Save Media As"),
                    os.path.join(target_dir, self.clean_title), filter_str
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
            duration_val = getattr(self.preview_widget, 'duration_str', '00:00') or '00:00'
            thumb_pix = self.thumb_label._pixmap if hasattr(self.thumb_label, '_pixmap') else None
            
            create_download_card(
                main_app=self.main_app,
                url=url,
                title=self.title_label.toolTip(),
                format_code=format_code,
                save_path=save_path,
                sub_lang=sub_lang,
                is_playlist_sub=False,
                media_type="audio" if format_code.startswith("audio:") else "video",
                duration=duration_val,
                thumbnail_pixmap=thumb_pix,
                thumbnail_url=getattr(self.preview_widget, "thumbnail_url", None)
            )
            self.main_app.page_downloads.check_empty_state()

        self.on_text_changed("")
        self.url_input.clear()
        self.main_app.download_manager.process_queue()

    def toggle_sub_combo(self, checked):
        self.preview_widget.toggle_sub_combo(checked)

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
        self.current_query = query
        self.video_offset = 1
        self.playlist_offset = 1
        self._current_mode = "search"

        self.load_more_btn.hide()
        self._clear_search_results()
        self.search_scroll_area.hide()

        self.search_empty_state.show_loading(tr("search_searching", "Searching YouTube..."))
        self.search_empty_state.show()
        self.download_btn.hide()
        self.result_stack.setCurrentIndex(2)

        self.search_worker = SearchWorker(self.current_query, self.video_offset, self.playlist_offset)
        self.search_worker.results_signal.connect(self.on_search_success)
        self.search_worker.error_signal.connect(self.on_search_error)
        self.search_worker.finished.connect(self.on_search_finished)
        self.search_worker.start()

    def load_more_results(self):
        if not self.current_query:
            return
        if hasattr(self, 'search_scroll_area'):
            self._saved_scroll_val = self.search_scroll_area.verticalScrollBar().value()
        self.load_more_btn.hide()
        
        btn_idx = self.search_results_layout.indexOf(self.load_more_btn)
        if btn_idx != -1:
            self.search_results_layout.insertWidget(btn_idx, self.load_more_spinner, alignment=Qt.AlignmentFlag.AlignCenter)
        else:
            self.search_results_layout.addWidget(self.load_more_spinner, alignment=Qt.AlignmentFlag.AlignCenter)
            
        self.load_more_spinner.show()
        self.load_more_spinner.start()
        
        self.video_offset += 10
        self.playlist_offset += 5
        self.search_worker = SearchWorker(self.current_query, self.video_offset, self.playlist_offset)
        self.search_worker.results_signal.connect(self.on_load_more_success)
        self.search_worker.error_signal.connect(self.on_search_error)
        self.search_worker.finished.connect(self.on_search_finished)
        self.search_worker.start()

    def on_search_success(self, results):
        self._clear_search_results()
        self.search_empty_state.hide_loading()
        if not results:
            self.search_empty_state.title_label.setText(tr("search_no_results", "No results found."))
            if hasattr(self.search_empty_state, 'subtitle_label'):
                self.search_empty_state.subtitle_label.setText("")
            self.search_empty_state.show()
            self.load_more_btn.hide()
            return
        self.search_empty_state.hide()
        self.search_scroll_area.show()
        self._append_search_cards(results)

    def on_load_more_success(self, results):
        if results:
            self._append_search_cards(results)

    def _append_search_cards(self, results):
        icon_color = get_current_theme_color()
        start_index = len(self.search_card_widgets)
        
        self.load_more_spinner.stop()
        self.search_results_layout.removeWidget(self.load_more_spinner)
        self.load_more_spinner.hide()
        
        btn_idx = self.search_results_layout.indexOf(self.load_more_btn)
        
        # نحدد مكان الإضافة: لو زرار "تحميل المزيد" مش موجود نضيف في الآخر، لو موجود نضيف قبله
        insert_idx = btn_idx if btn_idx != -1 else self.search_results_layout.count()
        
        for i, entry in enumerate(results):
            card = SearchResultCard(
                title=entry.get('title'),
                url=entry.get('url'),
                uploader=entry.get('uploader'),
                duration_sec=entry.get('duration'),
                view_count=entry.get('view_count'),
                thumbnail_url=entry.get('thumbnail'),
                download_callback=self.on_search_download_requested,
                is_playlist=entry.get('is_playlist', False),
                parent=self.search_results_container,
                inspect_callback=self.inspect_from_search,
                main_app=self.main_app
            )
            card.update_icon_colors(icon_color)
            self.search_results_layout.insertWidget(insert_idx, card)
            self.search_card_widgets.append(card)
            insert_idx += 1
            
            thumb_param = entry.get('thumbnail') or entry.get('id')
            if thumb_param:
                self._thumb_queue.append((self._thumb_generation, start_index + i, thumb_param))

        self._schedule_search_thumbnails()

        # لو الزرار مكانش موجود في الـ Layout، نضيفه دلوقتي في الآخر
        if btn_idx == -1:
            self.search_results_layout.addWidget(self.load_more_btn)
            
        self.load_more_btn.show()
        if hasattr(self, '_saved_scroll_val'):
            QTimer.singleShot(50, lambda: self.search_scroll_area.verticalScrollBar().setValue(self._saved_scroll_val))

    def _schedule_search_thumbnails(self):
        """Run a small, bounded number of search thumbnail requests at a time."""
        while (
            self._thumb_queue
            and len(self._thumb_runnables) < self._max_search_thumbnail_requests
        ):
            generation, index, thumbnail = self._thumb_queue.popleft()
            if generation != self._thumb_generation:
                continue
            if not 0 <= index < len(self.search_card_widgets):
                continue

            key = (generation, index)
            if key in self._thumb_runnables:
                continue

            runnable = ThumbnailRunnable(index, thumbnail)
            callback = SearchThumbnailCallback(self, generation, self)
            runnable.signals.thumb_loaded.connect(callback.on_loaded)
            runnable.signals.thumb_finished.connect(callback.on_finished)
            self._thumb_runnables[key] = (runnable, callback)
            self._thumbnail_pool.start(runnable)

    def _on_thumb_if_current(self, index, data, generation):
        if generation == self._thumb_generation:
            self.update_search_card_thumbnail(index, data)

    def _on_search_thumb_finished(self, index, generation):
        """Release the runnable after success or failure, then refill its slot."""
        active = self._thumb_runnables.pop((generation, index), None)
        if active:
            active[1].deleteLater()
        self._schedule_search_thumbnails()

    def _invalidate_search_thumbnails(self):
        """Drop queued requests but retain references to workers still running."""
        self._thumb_generation += 1
        self._thumb_queue.clear()

    def on_search_error(self, err_msg):
        self.load_more_spinner.stop()
        self.search_results_layout.removeWidget(self.load_more_spinner)
        self.load_more_spinner.hide()
        if not self.search_card_widgets:
            self.search_empty_state.hide_loading()
            self.search_empty_state.title_label.setText(
                tr("status_error_prefix", "Error: ") + tr("status_error_conn", "Check connection.")
            )
            if hasattr(self.search_empty_state, 'subtitle_label'):
                self.search_empty_state.subtitle_label.setText(err_msg)
            self.search_empty_state.show()
            self.load_more_btn.hide()
        else:
            self.load_more_btn.show()

    def on_search_finished(self):
        self.url_input.setEnabled(True)
        self.inspect_btn.setEnabled(True)
        self.search_empty_state.hide_loading()
        self.search_worker = None

    def update_search_card_thumbnail(self, index, data):
        if index < len(self.search_card_widgets):
            self.search_card_widgets[index].update_thumbnail(data)

    def on_search_download_requested(self, url, title, thumbnail_pixmap, is_playlist=False, extra_info=None):
        if is_playlist:
            dialog = PlaylistSelectionDialog(
                main_app=self.main_app,
                url=url,
                placeholder_title=title,
                placeholder_pixmap=thumbnail_pixmap,
                extra_info=extra_info,
                parent=self
            )
            dialog.exec()
        else:
            dialog = QualitySelectionDialog(
                main_app=self.main_app,
                url=url,
                placeholder_title=title,
                placeholder_pixmap=thumbnail_pixmap,
                extra_info=extra_info,
                parent=self
            )
            dialog.exec()

    def _clear_search_results(self):
        self.search_results_layout.removeWidget(self.load_more_btn)
        self.search_results_layout.removeWidget(self.load_more_spinner)
        while self.search_results_layout.count():
            item = self.search_results_layout.takeAt(0)
            widget = item.widget()
            if widget:
                if widget not in (self.load_more_btn, self.load_more_spinner):
                    widget.deleteLater()
            elif item.layout():
                while item.layout().count():
                    sub_item = item.layout().takeAt(0)
                    if sub_item.widget():
                        if sub_item.widget() not in (self.load_more_btn, self.load_more_spinner):
                            sub_item.widget().deleteLater()
        self.search_card_widgets.clear()
        self._invalidate_search_thumbnails()
        self.load_more_btn.hide()
        self.load_more_spinner.hide()

    # ──────────────────────────── Icons & Theme ──────────────────────────────

    def update_icon_colors(self, icon_color):
        if hasattr(self, 'package_btn') and self.package_btn:
            self.package_btn.setIcon(get_colored_icon("assets/icons/package.svg", icon_color))
        if hasattr(self, 'smart_paste_btn') and self.smart_paste_btn:
            self.smart_paste_btn.setIcon(get_colored_icon("assets/icons/clipboard.svg", icon_color))
        elif hasattr(self, 'paste_btn') and self.paste_btn:
            self.paste_btn.setIcon(get_colored_icon("assets/icons/clipboard.svg", icon_color))
        self.inspect_btn.setIcon(get_colored_icon("assets/icons/search-lens.svg", "#ffffff"))
        for button, icon_path in (
            (self.btn_quick_paste, "assets/icons/clipboard.svg"),
            (self.btn_quick_search, "assets/icons/search-lens.svg"),
            (self.btn_quick_settings, "assets/icons/settings.svg"),
        ):
            button.setIcon(get_colored_icon(icon_path, icon_color))
        if hasattr(self, 'download_btn') and self.download_btn:
            self.download_btn.setIcon(QIcon())
        self.empty_state_widget.update_icon_color("assets/icons/search-lens.svg", icon_color)
        self.search_empty_state.update_icon_color("assets/icons/search-lens.svg", icon_color)
        if hasattr(self, 'playlist_widget') and hasattr(self.playlist_widget, 'sub_info_icon'):
            self.playlist_widget.sub_info_icon.setPixmap(get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16))
        for card in self.search_card_widgets:
            card.update_icon_colors(icon_color)
        self.update_guide_theme()

    def update_accent_colors(self):
        if hasattr(self, 'empty_state_widget') and self.empty_state_widget:
            self.empty_state_widget.update_accent_color()
        if hasattr(self, 'search_empty_state') and self.search_empty_state:
            self.search_empty_state.update_accent_color()
        for card in self.search_card_widgets:
            if hasattr(card, 'update_theme'):
                card.update_theme()
        self.update_guide_theme()

    def update_guide_theme(self):
        if not hasattr(self, 'guide_dashboard'):
            return
        from utils.theme import load_accent_theme, ACCENTS
        is_dark = (self.main_app.theme_manager.get_actual_theme() == "dark")
        accent_hex = self.main_app.theme_manager.get_accent_hex()
        _accent_name = load_accent_theme()
        _acc_dict = ACCENTS.get(_accent_name, ACCENTS["blue"])
        accent_hover = _acc_dict["accent_hover_hex"]
        
        card_bg = "#1e293b" if is_dark else "#ffffff"
        border_color = "rgba(51, 65, 85, 0.6)" if is_dark else "#cbd5e1"
        text_color = "#f8fafc" if is_dark else "#1e293b"
        sub_text_color = "#94a3b8" if is_dark else "#64748b"
        btn_bg = "#0f172a" if is_dark else "#f8fafc"

        # Search Capsule Styling
        capsule_bg = "#0f172a" if is_dark else "#ffffff"
        capsule_border = "rgba(51, 65, 85, 0.8)" if is_dark else "#cbd5e1"
        if hasattr(self, 'search_capsule'):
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

        if hasattr(self, 'url_input'):
            self.url_input.setStyleSheet(f"""
                QLineEdit#CapsuleUrlInput {{
                    background: transparent;
                    border: none;
                    color: {text_color};
                    font-size: 13.5px;
                    padding: 0 4px;
                }}
            """)

        if hasattr(self, 'smart_paste_btn'):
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

        if hasattr(self, 'inspect_btn'):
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

        if hasattr(self, 'guide_welcome_title'):
            self.guide_welcome_title.setStyleSheet(f"font-size: 22px; font-weight: 800; color: {text_color}; background: transparent; border: none;")
        if hasattr(self, 'guide_welcome_sub'):
            self.guide_welcome_sub.setStyleSheet(f"font-size: 13px; color: {sub_text_color}; background: transparent; border: none;")

        # Clipboard Card
        if hasattr(self, 'clipboard_card'):
            clip_bg = hex_to_rgba(accent_hex, 0.08)
            clip_border = hex_to_rgba(accent_hex, 0.35)
            self.clipboard_card.setStyleSheet(f"""
                QFrame#ClipboardHeroCard {{
                    background-color: {clip_bg};
                    border: 1.5px solid {clip_border};
                    border-radius: 14px;
                }}
                QFrame#ClipboardHeroCard:hover {{
                    border-color: {accent_hex};
                }}
            """)
            if hasattr(self, 'clip_icon_lbl'):
                self.clip_icon_lbl.setPixmap(get_colored_icon("assets/icons/sparkles.svg", accent_hex).pixmap(20, 20))
            if hasattr(self, 'clip_badge_lbl'):
                self.clip_badge_lbl.setStyleSheet(f"font-weight: bold; font-size: 12.5px; color: {accent_hex}; background: transparent; border: none;")
            if hasattr(self, 'clipboard_url_lbl'):
                self.clipboard_url_lbl.setStyleSheet(f"font-size: 11.5px; color: {sub_text_color}; background: transparent; border: none;")
            if hasattr(self, 'btn_clip_action'):
                self.btn_clip_action.setStyleSheet(f"""
                    QPushButton#btn_clip_action {{
                        background-color: {accent_hex};
                        color: #ffffff;
                        border: none;
                        border-radius: 8px;
                        padding: 6px 14px;
                        font-weight: bold;
                        font-size: 12px;
                    }}
                    QPushButton#btn_clip_action:hover {{
                        opacity: 0.9;
                    }}
                """)

        # Quick Actions
        if hasattr(self, 'qactions_container'):
            self.qactions_container.setStyleSheet(f"""
                QFrame#QActionsContainer {{
                    background-color: {card_bg};
                    border: 1px solid {border_color};
                    border-radius: 10px;
                    padding: 4px;
                }}
            """)
            
        btn_style = f"""
            QPushButton {{
                background-color: {btn_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 500;
                font-size: 12px;
            }}
            QPushButton:hover {{
                border-color: {accent_hex};
                color: {accent_hex};
            }}
        """
        for btn in [getattr(self, 'btn_quick_paste', None), getattr(self, 'btn_quick_search', None), getattr(self, 'btn_quick_settings', None)]:
            if btn:
                btn.setStyleSheet(btn_style)

        # Platform Cards
        if hasattr(self, 'lbl_platforms_title'):
            self.lbl_platforms_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color}; background: transparent; border: none;")
        if hasattr(self, 'lbl_platforms_sub'):
            self.lbl_platforms_sub.setStyleSheet(f"font-size: 11.5px; color: {sub_text_color}; background: transparent; border: none;")

        platform_card_style = f"""
            QFrame#PlatformCard {{
                background-color: {card_bg};
                border: 1px solid {border_color};
                border-radius: 12px;
            }}
            QFrame#PlatformCard:hover {{
                border: 1.5px solid {accent_hex};
                background-color: {hex_to_rgba(accent_hex, 0.08) if is_dark else hex_to_rgba(accent_hex, 0.05)};
            }}
        """
        if hasattr(self, 'platform_cards'):
            for p_card, icon_lbl, name_lbl, p_icon, p_color in self.platform_cards:
                p_card.setStyleSheet(platform_card_style)
                name_lbl.setStyleSheet(f"font-weight: 600; font-size: 12px; color: {text_color}; background: transparent; border: none;")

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
        if hasattr(self, 'cancel_btn'):
            self.cancel_btn.setStyleSheet(action_btn_style)
        if hasattr(self, 'download_btn'):
            self.download_btn.setStyleSheet(action_btn_style)

        if hasattr(self, 'playlist_widget'):
            self.playlist_widget.update_theme()
        if hasattr(self, 'preview_widget'):
            self.preview_widget.update_theme()
        if hasattr(self, 'skeleton_card') and hasattr(self.skeleton_card, 'update_theme'):
            self.skeleton_card.update_theme()

    def retranslate_ui(self):
        if hasattr(self, 'url_input'):
            self.url_input.setPlaceholderText(tr("url_or_search_placeholder", "Enter media URL or search YouTube..."))
        if hasattr(self, 'guide_welcome_title'):
            self.guide_welcome_title.setText(tr("guide_welcome_title", "Welcome to AHS-MediaDL"))
        if hasattr(self, 'guide_welcome_sub'):
            self.guide_welcome_sub.setText(tr("guide_welcome_sub", "The fast and premium media downloader of your choice"))
        if hasattr(self, 'clip_badge_lbl'):
            self.clip_badge_lbl.setText(tr("clipboard_detected_badge", "Link Detected in Clipboard"))
        if hasattr(self, 'btn_clip_action'):
            self.btn_clip_action.setText(tr("clipboard_detected_action", "Inspect & Download Now"))
        if hasattr(self, 'lbl_platforms_title'):
            self.lbl_platforms_title.setText(tr("supported_platforms_title", "Supported Platforms"))
        if hasattr(self, 'lbl_platforms_sub'):
            self.lbl_platforms_sub.setText(tr("supported_platforms_sub", "Click any platform to focus and search"))
        if hasattr(self, 'btn_quick_paste'):
            self.btn_quick_paste.setText(tr("quick_action_paste", "Paste & Download"))
        if hasattr(self, 'btn_quick_search'):
            self.btn_quick_search.setText(tr("quick_action_search", "Search YouTube"))
        if hasattr(self, 'btn_quick_settings'):
            self.btn_quick_settings.setText(tr("quick_action_settings", "Open Settings"))

        if hasattr(self, 'download_btn'):
            self.download_btn.setText(tr("start_download", "Download Now"))
        
        if hasattr(self, 'cancel_btn'):
            self.cancel_btn.setText(tr("btn_cancel", "Cancel"))
        
        if hasattr(self, 'load_more_btn'):
            self.load_more_btn.setText(tr("search_load_more", "Load More"))
        
        if hasattr(self, 'search_empty_state'):
            self.search_empty_state.title_label.setText(tr("search_empty_title", "Search YouTube"))
            if hasattr(self.search_empty_state, 'subtitle_label'):
                self.search_empty_state.subtitle_label.setText(tr("search_empty_sub", "Enter keywords or phrases to search and download videos directly."))
                
    def show_package_dialog(self):
        dialog = PackagesDialog(self)
        dialog.exec()