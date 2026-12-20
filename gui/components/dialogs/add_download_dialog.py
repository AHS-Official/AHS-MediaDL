"""Polished modal shell for the existing URL inspection and YouTube search workflow."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStyle,
    QVBoxLayout,
)

from gui.icons import get_colored_icon
from utils.locales import tr


class AddDownloadDialog(QDialog):
    """Present the existing SearchPage in a focused, themed modal window."""

    def __init__(self, main_window, search_page):
        super().__init__(main_window)
        self.main_window = main_window
        self.search_page = search_page
        self.theme_manager = getattr(main_window, "theme_manager", None)

        self.setObjectName("AddDownloadDialog")
        self.setWindowTitle(tr("add_new_download"))
        self.setModal(True)
        self.resize(940, 700)
        self.setMinimumSize(760, 560)
        self.setLayoutDirection(QApplication.layoutDirection())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 16)
        layout.setSpacing(8)

        self.header = QFrame(self)
        self.header.setObjectName("AddDownloadHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(2, 0, 2, 12)
        header_layout.setSpacing(12)

        self.icon_well = QFrame(self.header)
        self.icon_well.setObjectName("AddDownloadIconWell")
        self.icon_well.setFixedSize(42, 42)
        icon_layout = QVBoxLayout(self.icon_well)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        self.icon_label = QLabel(self.icon_well)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setPixmap(
            get_colored_icon("assets/icons/plus.svg", self._accent_color()).pixmap(
                QSize(21, 21)
            )
        )
        icon_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.icon_well)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(3)

        self.title_label = QLabel(tr("add_new_download"), self.header)
        self.title_label.setObjectName("AddDownloadTitle")
        title_layout.addWidget(self.title_label)

        self.subtitle_label = QLabel(tr("add_download_dialog_subtitle"), self.header)
        self.subtitle_label.setObjectName("AddDownloadSubtitle")
        self.subtitle_label.setWordWrap(True)
        title_layout.addWidget(self.subtitle_label)
        header_layout.addLayout(title_layout, 1)

        self.close_button = QPushButton(self.header)
        self.close_button.setObjectName("AddDownloadClose")
        self.close_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarCloseButton)
        )
        self.close_button.setIconSize(QSize(16, 16))
        self.close_button.setFixedSize(34, 34)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip(tr("btn_cancel"))
        self.close_button.clicked.connect(self.close)
        header_layout.addWidget(self.close_button)

        layout.addWidget(self.header)
        layout.addWidget(self.search_page, 1)

        self.update_theme()
        self.retranslate_ui()

    def _accent_color(self):
        if self.theme_manager is not None:
            return self.theme_manager.get_accent_hex()
        return "#3b82f6"

    def update_theme(self):
        """Refresh the dialog shell when the application theme or accent changes."""
        manager = self.theme_manager
        is_dark = manager.is_dark() if manager is not None else True
        accent = self._accent_color()
        rgb = tuple(int(accent[index : index + 2], 16) for index in (1, 3, 5))

        title_color = "#f8fafc" if is_dark else "#0f172a"
        subtitle_color = "#94a3b8" if is_dark else "#64748b"
        border_color = "#334155" if is_dark else "#e2e8f0"
        close_hover = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.14)"
        icon_background = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.14)"

        self.header.setStyleSheet(
            f"""
            QFrame#AddDownloadHeader {{
                background: transparent;
                border: none;
                border-bottom: 1px solid {border_color};
            }}
            """
        )
        self.icon_well.setStyleSheet(
            f"""
            QFrame#AddDownloadIconWell {{
                background-color: {icon_background};
                border: none;
                border-radius: 10px;
            }}
            """
        )
        self.icon_label.setPixmap(
            get_colored_icon("assets/icons/plus.svg", accent).pixmap(QSize(21, 21))
        )
        self.title_label.setStyleSheet(
            f"color: {title_color}; background: transparent; font-size: 16px; font-weight: 700;"
        )
        self.subtitle_label.setStyleSheet(
            f"color: {subtitle_color}; background: transparent; font-size: 11px;"
        )
        self.close_button.setStyleSheet(
            f"""
            QPushButton#AddDownloadClose {{
                background: transparent;
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 0;
            }}
            QPushButton#AddDownloadClose:hover {{
                background-color: {close_hover};
                border-color: {accent};
            }}
            QPushButton#AddDownloadClose:pressed {{
                background-color: {icon_background};
            }}
            """
        )

    def retranslate_ui(self):
        """Refresh all dialog-owned text and follow the application's text direction."""
        self.setWindowTitle(tr("add_new_download"))
        self.title_label.setText(tr("add_new_download"))
        self.subtitle_label.setText(tr("add_download_dialog_subtitle"))
        self.close_button.setToolTip(tr("btn_cancel"))
        self.setLayoutDirection(QApplication.layoutDirection())

    def closeEvent(self, event):
        """Stop outstanding inspection/search work when the dialog is dismissed."""
        self.search_page.cancel_active_workers()
        super().closeEvent(event)
