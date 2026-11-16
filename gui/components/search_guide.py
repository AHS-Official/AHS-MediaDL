"""Welcome dashboard shown on the idle search page."""

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui.icons import get_colored_icon
from utils.formatting import hex_to_rgba
from utils.locales import tr


class SearchGuideWidget(QWidget):
    """Present quick actions, clipboard detection, and supported platforms."""

    quick_paste_requested = pyqtSignal()
    quick_search_requested = pyqtSignal()
    quick_settings_requested = pyqtSignal()
    platform_selected = pyqtSignal(str)
    clipboard_link_requested = pyqtSignal(str)

    PLATFORMS = (
        ("YouTube", "assets/icons/youtube.svg", "#ef4444"),
        ("TikTok", "assets/icons/tiktok.svg", "#06b6d4"),
        ("Instagram", "assets/icons/instagram.svg", "#ec4899"),
        ("Facebook", "assets/icons/facebook.svg", "#3b82f6"),
        ("X / Twitter", "assets/icons/x-twitter.svg", "#38bdf8"),
        ("SoundCloud", "assets/icons/soundcloud.svg", "#f97316"),
    )

    QUICK_ACTIONS = (
        ("quick_action_paste", "assets/icons/clipboard.svg", "quick_paste_requested"),
        ("quick_action_search", "assets/icons/search-lens.svg", "quick_search_requested"),
        ("quick_action_settings", "assets/icons/settings.svg", "quick_settings_requested"),
    )

    def __init__(self, theme_manager, parent=None):
        super().__init__(parent)
        if theme_manager is None:
            raise ValueError("SearchGuideWidget requires a theme manager")

        self.theme_manager = theme_manager
        self._cached_clipboard_url = ""
        self.platform_cards = []
        self.quick_action_buttons = []
        self._build_ui()
        self.update_icon_colors(self.theme_manager.get_theme_color())
        self.update_theme()
        self.retranslate_ui()

    def _build_ui(self):
        guide_layout = QVBoxLayout(self)
        guide_layout.setContentsMargins(20, 16, 20, 16)
        guide_layout.setSpacing(16)
        guide_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        header_layout = QVBoxLayout()
        header_layout.setSpacing(4)
        header_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.welcome_title = QLabel(self)
        self.welcome_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(self.welcome_title)

        self.welcome_subtitle = QLabel(self)
        self.welcome_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(self.welcome_subtitle)
        guide_layout.addLayout(header_layout)

        self.clipboard_card = QFrame(self)
        self.clipboard_card.setObjectName("ClipboardHeroCard")
        self.clipboard_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clipboard_card.setFixedHeight(58)
        self.clipboard_card.hide()

        clipboard_layout = QHBoxLayout(self.clipboard_card)
        clipboard_layout.setContentsMargins(14, 8, 14, 8)
        clipboard_layout.setSpacing(12)

        self.clipboard_icon = QLabel(self.clipboard_card)
        self.clipboard_icon.setFixedSize(28, 28)
        self.clipboard_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        clipboard_layout.addWidget(self.clipboard_icon)

        clipboard_text_layout = QVBoxLayout()
        clipboard_text_layout.setContentsMargins(0, 0, 0, 0)
        clipboard_text_layout.setSpacing(2)

        self.clipboard_badge = QLabel(self.clipboard_card)
        clipboard_text_layout.addWidget(self.clipboard_badge)

        self.clipboard_url = QLabel(self.clipboard_card)
        clipboard_text_layout.addWidget(self.clipboard_url)
        clipboard_layout.addLayout(clipboard_text_layout, stretch=1)

        self.clipboard_action = QPushButton(self.clipboard_card)
        self.clipboard_action.setObjectName("btn_clip_action")
        self.clipboard_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clipboard_action.setFixedHeight(32)
        self.clipboard_action.clicked.connect(self._emit_clipboard_link)
        clipboard_layout.addWidget(self.clipboard_action)
        self.clipboard_card.mousePressEvent = lambda event: self._emit_clipboard_link()
        guide_layout.addWidget(self.clipboard_card)

        self.quick_actions_container = QFrame(self)
        self.quick_actions_container.setObjectName("QActionsContainer")
        quick_actions_layout = QHBoxLayout(self.quick_actions_container)
        quick_actions_layout.setContentsMargins(8, 4, 8, 4)
        quick_actions_layout.setSpacing(10)

        for translation_key, icon_path, signal_name in self.QUICK_ACTIONS:
            button = QPushButton(self)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIconSize(QSize(15, 15))
            button.setFixedHeight(32)
            button.clicked.connect(getattr(self, f"_emit_{signal_name}"))
            button.setProperty("translation_key", translation_key)
            button.setProperty("icon_path", icon_path)
            quick_actions_layout.addWidget(button)
            self.quick_action_buttons.append(button)

        guide_layout.addWidget(self.quick_actions_container)

        platforms_section = QVBoxLayout()
        platforms_section.setSpacing(8)
        platforms_section.setAlignment(Qt.AlignmentFlag.AlignCenter)

        platforms_header = QVBoxLayout()
        platforms_header.setSpacing(2)
        platforms_header.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.platforms_title = QLabel(self)
        self.platforms_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        platforms_header.addWidget(self.platforms_title)

        self.platforms_subtitle = QLabel(self)
        self.platforms_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        platforms_header.addWidget(self.platforms_subtitle)
        platforms_section.addLayout(platforms_header)

        self.platforms_grid = QGridLayout()
        self.platforms_grid.setSpacing(10)
        self.platforms_grid.setContentsMargins(4, 4, 4, 4)

        for index, (name, icon_path, color) in enumerate(self.PLATFORMS):
            card = QFrame(self)
            card.setObjectName("PlatformCard")
            card.setFixedSize(148, 64)
            card.setCursor(Qt.CursorShape.PointingHandCursor)

            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(12, 8, 12, 8)
            card_layout.setSpacing(10)

            icon_label = QLabel(card)
            icon_label.setFixedSize(26, 26)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_label.setPixmap(get_colored_icon(icon_path, color).pixmap(22, 22))
            card_layout.addWidget(icon_label)

            name_label = QLabel(name, card)
            card_layout.addWidget(name_label, stretch=1)
            card.mousePressEvent = lambda event, platform=name: self.platform_selected.emit(platform)

            self.platforms_grid.addWidget(card, index // 3, index % 3)
            self.platform_cards.append((card, name_label))

        platforms_section.addLayout(self.platforms_grid)
        guide_layout.addLayout(platforms_section)

    def _emit_quick_paste_requested(self):
        self.quick_paste_requested.emit()

    def _emit_quick_search_requested(self):
        self.quick_search_requested.emit()

    def _emit_quick_settings_requested(self):
        self.quick_settings_requested.emit()

    def check_clipboard_link(self):
        try:
            text = QApplication.clipboard().text().strip()
            if text.startswith(("http://", "https://")) and len(text) > 10:
                self._cached_clipboard_url = text
                short_text = text if len(text) < 50 else text[:47] + "..."
                self.clipboard_url.setText(short_text)
                self.clipboard_url.setToolTip(text)
                self.clipboard_card.show()
                return
        except Exception:
            pass

        self._cached_clipboard_url = ""
        self.clipboard_card.hide()

    def _emit_clipboard_link(self):
        if self._cached_clipboard_url:
            self.clipboard_link_requested.emit(self._cached_clipboard_url)

    def update_icon_colors(self, icon_color):
        for button in self.quick_action_buttons:
            button.setIcon(
                get_colored_icon(button.property("icon_path"), icon_color)
            )

    def update_theme(self):
        is_dark = self.theme_manager.get_actual_theme() == "dark"
        accent = self.theme_manager.get_accent_hex()

        card_bg = "#1e293b" if is_dark else "#ffffff"
        border_color = "rgba(51, 65, 85, 0.6)" if is_dark else "#cbd5e1"
        text_color = "#f8fafc" if is_dark else "#1e293b"
        sub_text_color = "#94a3b8" if is_dark else "#64748b"
        button_bg = "#0f172a" if is_dark else "#f8fafc"

        self.welcome_title.setStyleSheet(
            f"font-size: 22px; font-weight: 800; color: {text_color}; "
            "background: transparent; border: none;"
        )
        self.welcome_subtitle.setStyleSheet(
            f"font-size: 13px; color: {sub_text_color}; "
            "background: transparent; border: none;"
        )

        clip_bg = hex_to_rgba(accent, 0.08)
        clip_border = hex_to_rgba(accent, 0.35)
        self.clipboard_card.setStyleSheet(f"""
            QFrame#ClipboardHeroCard {{
                background-color: {clip_bg};
                border: 1.5px solid {clip_border};
                border-radius: 14px;
            }}
            QFrame#ClipboardHeroCard:hover {{
                border-color: {accent};
            }}
        """)
        self.clipboard_icon.setPixmap(
            get_colored_icon("assets/icons/sparkles.svg", accent).pixmap(20, 20)
        )
        self.clipboard_badge.setStyleSheet(
            f"font-weight: bold; font-size: 12.5px; color: {accent}; "
            "background: transparent; border: none;"
        )
        self.clipboard_url.setStyleSheet(
            f"font-size: 11.5px; color: {sub_text_color}; "
            "background: transparent; border: none;"
        )
        self.clipboard_action.setStyleSheet(f"""
            QPushButton#btn_clip_action {{
                background-color: {accent};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 6px 14px;
                font-weight: bold;
                font-size: 12px;
            }}
            QPushButton#btn_clip_action:hover {{ opacity: 0.9; }}
        """)

        self.quick_actions_container.setStyleSheet(f"""
            QFrame#QActionsContainer {{
                background-color: {card_bg};
                border: 1px solid {border_color};
                border-radius: 10px;
                padding: 4px;
            }}
        """)
        button_style = f"""
            QPushButton {{
                background-color: {button_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 500;
                font-size: 12px;
            }}
            QPushButton:hover {{
                border-color: {accent};
                color: {accent};
            }}
        """
        for button in self.quick_action_buttons:
            button.setStyleSheet(button_style)

        self.platforms_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {text_color}; "
            "background: transparent; border: none;"
        )
        self.platforms_subtitle.setStyleSheet(
            f"font-size: 11.5px; color: {sub_text_color}; "
            "background: transparent; border: none;"
        )
        platform_hover = hex_to_rgba(accent, 0.08 if is_dark else 0.05)
        platform_style = f"""
            QFrame#PlatformCard {{
                background-color: {card_bg};
                border: 1px solid {border_color};
                border-radius: 12px;
            }}
            QFrame#PlatformCard:hover {{
                border: 1.5px solid {accent};
                background-color: {platform_hover};
            }}
        """
        for card, name_label in self.platform_cards:
            card.setStyleSheet(platform_style)
            name_label.setStyleSheet(
                f"font-weight: 600; font-size: 12px; color: {text_color}; "
                "background: transparent; border: none;"
            )

    def retranslate_ui(self):
        self.welcome_title.setText(tr("guide_welcome_title"))
        self.welcome_subtitle.setText(tr("guide_welcome_sub"))
        self.clipboard_badge.setText(tr("clipboard_detected_badge"))
        self.clipboard_action.setText(tr("clipboard_detected_action"))
        self.platforms_title.setText(tr("supported_platforms_title"))
        self.platforms_subtitle.setText(tr("supported_platforms_sub"))
        for button in self.quick_action_buttons:
            button.setText(tr(button.property("translation_key")))
