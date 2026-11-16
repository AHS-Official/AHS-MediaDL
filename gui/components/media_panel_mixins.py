"""Shared behavior and visual styling for single-video and playlist panels."""

from gui.icons import get_colored_icon


class MediaPanelSharedMixin:
    """Behavior shared by media preview panels with the same action controls."""

    def _load_remember_state(self):
        remember_checked = self.main_app.settings_manager.get(
            "remember_format_choice", False
        )
        self.remember_choice_cb.setChecked(remember_checked)

    def _on_cancel_clicked(self):
        self.cancel_requested.emit()

    def _on_download_clicked(self):
        self.download_requested.emit()

    def _apply_tab_styles(self):
        is_dark = self.main_app.theme_manager.get_actual_theme() == "dark"
        bg_container = "#080e1b" if is_dark else "#f1f5f9"
        border_container = "#1e293b" if is_dark else "#e2e8f0"
        self.tab_container.setStyleSheet(f"""
            QFrame#SegmentedTabContainer {{
                background-color: {bg_container};
                border: 1px solid {border_container};
                border-radius: 12px;
            }}
        """)
        active_style = f"""
            QPushButton {{
                background-color: {'#152238' if is_dark else '#ffffff'};
                color: {'#ffffff' if is_dark else '#0f172a'};
                border: 1px solid {'#334155' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                font-weight: bold;
                padding: 4px 14px;
            }}
        """
        inactive_style = f"""
            QPushButton {{
                background: transparent;
                color: {'#94a3b8' if is_dark else '#64748b'};
                border: none;
                border-radius: 8px;
                font-weight: 500;
                padding: 4px 14px;
            }}
            QPushButton:hover {{
                color: {'#ffffff' if is_dark else '#0f172a'};
            }}
        """
        self.tab_video_btn.setStyleSheet(
            active_style if self.tab_video_btn.isChecked() else inactive_style
        )
        self.tab_audio_btn.setStyleSheet(
            active_style if self.tab_audio_btn.isChecked() else inactive_style
        )

        text_active = "#ffffff" if is_dark else "#0f172a"
        text_inactive = "#94a3b8" if is_dark else "#64748b"
        self.tab_video_btn.setIcon(
            get_colored_icon(
                "assets/icons/video.svg",
                text_active if self.tab_video_btn.isChecked() else text_inactive,
            )
        )
        self.tab_audio_btn.setIcon(
            get_colored_icon(
                "assets/icons/music.svg",
                text_active if self.tab_audio_btn.isChecked() else text_inactive,
            )
        )

    def _apply_shared_visual_theme(self, badge_label):
        """Apply the common card, folder, footer, and text styles.

        Panel-specific controls (quality grids, playlist list, subtitle widgets,
        metadata rows and playlist pills) remain styled by each concrete panel.
        """
        theme_manager = self.main_app.theme_manager
        is_dark = theme_manager.is_dark()
        accent = theme_manager.get_accent_hex()
        accent_palette = theme_manager.get_accent_palette()
        accent_gradient = accent_palette["accent"]
        accent_gradient_hover = accent_palette["accent_hover"]
        text_primary = "#f1f5f9" if is_dark else "#0f172a"
        text_secondary = "#94a3b8" if is_dark else "#64748b"

        bg_card = "#0d1527" if is_dark else "#ffffff"
        border_card = "rgba(51, 65, 85, 0.6)" if is_dark else "#cbd5e1"
        if getattr(self, "is_dialog", False):
            self.hero_card.setStyleSheet("""
                QFrame#MediaHeroCard {
                    background-color: transparent;
                    border: none;
                }
            """)
        else:
            self.hero_card.setStyleSheet(f"""
                QFrame#MediaHeroCard {{
                    background-color: {bg_card};
                    border: 1.5px solid {border_card};
                    border-radius: 16px;
                }}
            """)

        self.badge_frame.setStyleSheet(f"""
            QFrame#QualitySummaryBadge {{
                background-color: rgba(249, 115, 22, 0.12);
                border: 1px solid {accent};
                border-radius: 14px;
            }}
        """)
        badge_label.setStyleSheet(f"color: {accent}; font-weight: bold;")

        self._apply_tab_styles()

        divider_color = "#243249" if is_dark else "#e2e8f0"
        divider_style = f"background-color: {divider_color}; border: none;"
        for divider_name in ("divider_top", "divider_middle", "divider_bottom"):
            divider = getattr(self, divider_name, None)
            if divider is not None:
                divider.setStyleSheet(divider_style)

        self.folder_path_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {'#080e1b' if is_dark else '#f8fafc'};
                color: {'#94a3b8' if is_dark else '#475569'};
                border: 1px solid {'#1e293b' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                padding: 6px 14px;
                font-size: 13px;
            }}
        """)
        self.folder_change_btn.setStyleSheet(f"""
            QPushButton#FolderChangeBtn {{
                background-color: {'#152238' if is_dark else '#e2e8f0'};
                color: {'#f8fafc' if is_dark else '#1e293b'};
                border: 1px solid {'#1e293b' if is_dark else '#cbd5e1'};
                border-radius: 8px;
                padding: 6px 18px;
                font-weight: 600;
                font-size: 13px;
            }}
            QPushButton#FolderChangeBtn:hover {{
                background-color: {'#1e293b' if is_dark else '#cbd5e1'};
                border-color: {'#334155' if is_dark else '#94a3b8'};
            }}
        """)

        self.cancel_btn.setStyleSheet(f"""
            QPushButton#btn_cancel_hero {{
                background: transparent;
                color: {'#94a3b8' if is_dark else '#64748b'};
                border: 1.5px solid {'#334155' if is_dark else '#cbd5e1'};
                border-radius: 19px;
                padding: 6px 24px;
                font-weight: 600;
                font-size: 13px;
            }}
            QPushButton#btn_cancel_hero:hover {{
                background: {'rgba(51, 65, 85, 0.3)' if is_dark else '#f1f5f9'};
                color: {'#ffffff' if is_dark else '#0f172a'};
                border-color: {'#64748b' if is_dark else '#94a3b8'};
            }}
        """)
        self.download_btn.setStyleSheet(f"""
            QPushButton#btn_download_hero {{
                background: {accent_gradient};
                color: #ffffff;
                border: 1px solid transparent;
                border-radius: 19px;
                padding: 6px 28px;
                font-weight: bold;
                font-size: 13px;
            }}
            QPushButton#btn_download_hero:hover {{
                background: {accent_gradient_hover};
            }}
            QPushButton#btn_download_hero:disabled {{
                background: {'#334155' if is_dark else '#cbd5e1'};
                color: {'#64748b' if is_dark else '#94a3b8'};
            }}
        """)

        self.title_label.setStyleSheet(f"color: {text_primary};")
        self.folder_header_lbl.setStyleSheet(f"color: {text_primary};")
        self.remember_choice_cb.setStyleSheet(
            f"color: {text_secondary}; font-size: 12px;"
        )
        self.folder_header_icon.setPixmap(
            get_colored_icon("assets/icons/folder.svg", text_primary).pixmap(16, 16)
        )
        self.folder_change_btn.setIcon(
            get_colored_icon("assets/icons/folder-open.svg", text_primary)
        )
        self.cancel_btn.setIcon(
            get_colored_icon("assets/icons/cancel.svg", text_secondary)
        )
        self.download_btn.setIcon(
            get_colored_icon("assets/icons/download.svg", "#ffffff")
        )

        return (
            is_dark,
            accent,
            accent_gradient,
            accent_gradient_hover,
            text_primary,
            text_secondary,
        )
