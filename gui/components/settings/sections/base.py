"""Shared primitives for the settings page sections."""

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class SettingsSectionBase(QWidget):
    """Base widget that provides consistent settings group boxes."""

    def __init__(self, theme_manager, parent=None, *, settings_manager=None, main_app=None):
        super().__init__(parent)
        self.theme_manager = theme_manager
        self.settings_manager = settings_manager
        self.main_app = main_app
        self.group_box_titles = []

    def create_group_box(self, title_text):
        box = QFrame(self)
        box.setObjectName("GroupBox")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        title = QLabel(title_text, box)
        title.setStyleSheet(
            "font-size: 13px; font-weight: bold; "
            f"color: {self.theme_manager.get_accent_hex()}; "
            "margin-bottom: 5px; background: transparent; border: none;"
        )
        self.group_box_titles.append(title)
        layout.addWidget(title)
        return box, layout


    def update_accent_colors(self):
        """Refresh section group titles with the active accent color."""
        accent = self.theme_manager.get_accent_hex()
        for title in self.group_box_titles:
            title.setStyleSheet(
                "font-size: 13px; font-weight: bold; "
                f"color: {accent}; margin-bottom: 5px; background: transparent; border: none;"
            )
