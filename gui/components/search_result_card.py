"""Search result card widget and presentation logic."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from gui.components.common import ElidedLabel, ResponsiveImage
from gui.icons import get_colored_icon
from utils.locales import tr


class SearchResultCard(QFrame):
    def __init__(
        self,
        title,
        url,
        uploader,
        duration_sec,
        view_count,
        thumbnail_url,
        download_callback,
        is_playlist=False,
        parent=None,
        inspect_callback=None,
        main_app=None,
    ):
        super().__init__(parent)
        self.url = url
        self.thumbnail_url = thumbnail_url
        self.download_callback = download_callback
        self.inspect_callback = inspect_callback
        self.main_app = main_app
        self.theme_manager = getattr(main_app, "theme_manager", None)
        if self.theme_manager is None:
            raise ValueError("SearchResultCard requires a theme manager")
        self.is_playlist = is_playlist
        self.duration_sec = duration_sec
        self.view_count = view_count
        self.has_real_thumbnail = False

        self.setObjectName("SearchResultCard")
        self.setMinimumHeight(84)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 14, 8)
        layout.setSpacing(12)

        # Thumbnail label
        self.thumb_lbl = ResponsiveImage(
            min_height=56, spinner_size=18, theme_manager=self.theme_manager
        )
        self.thumb_label = self.thumb_lbl  # Alias for compatibility
        self.thumb_lbl.setFixedSize(100, 56)
        self.thumb_lbl.setStyleSheet(
            "border-radius: 6px; background-color: #1a2035; border: 1px solid #1e293b;"
        )
        self.thumb_lbl.show_loading()
        layout.addWidget(self.thumb_lbl)

        # Details layout
        details_layout = QVBoxLayout()
        details_layout.setSpacing(4)

        # Video title
        self.title_label = ElidedLabel(title)
        self.title_label.setToolTip(title)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        details_layout.addWidget(self.title_label)

        # Metadata layout
        meta_layout = QHBoxLayout()
        meta_layout.setSpacing(10)

        # Playlist or Video Badge
        self.badge = QLabel()
        if is_playlist:
            self.badge.setText(tr("badge_playlist"))
            from utils.theme import hex_to_rgb

            acc = self.theme_manager.get_accent_hex()
            rgb = hex_to_rgb(acc)
            self.badge.setStyleSheet(f"""
                background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.12);
                color: {acc};
                border: 1px solid rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.25);
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 10px;
                font-weight: bold;
            """)
        else:
            self.badge.setText(tr("badge_video"))
            from utils.theme import hex_to_rgb

            _acc = self.theme_manager.get_accent_hex()
            _rgb = hex_to_rgb(_acc)
            self.badge.setStyleSheet(f"""
                background-color: rgba({_rgb[0]}, {_rgb[1]}, {_rgb[2]}, 0.12);
                color: {_acc};
                border: 1px solid rgba({_rgb[0]}, {_rgb[1]}, {_rgb[2]}, 0.25);
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 10px;
                font-weight: bold;
            """)
        meta_layout.addWidget(self.badge)

        # Channel name
        self.uploader_lbl = QLabel(uploader)
        self.uploader_lbl.setStyleSheet("color: gray; font-size: 11px;")
        meta_layout.addWidget(self.uploader_lbl)

        # Duration label
        duration_str = ""
        if duration_sec and not is_playlist:
            try:
                sec = int(duration_sec)
                m, s = divmod(sec, 60)
                h, m = divmod(m, 60)
                duration_str = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
            except (TypeError, ValueError, OverflowError):
                pass

        if duration_str:
            self.thumb_lbl.set_duration_text(duration_str)

        # Views/Count label
        if is_playlist:
            if view_count:
                v_text = tr("videos_plural")
                self.thumb_lbl.set_duration_text(f"▶ {view_count} {v_text}")
            views_str = ""
        else:
            views_str = ""
            if view_count:
                try:
                    vc = int(view_count)
                    if vc >= 1_000_000:
                        views_str = f"{vc / 1_000_000:.1f}M views"
                    elif vc >= 1_000:
                        views_str = f"{vc / 1_000:.1f}K views"
                    else:
                        views_str = f"{vc} views"
                except (TypeError, ValueError, OverflowError):
                    views_str = str(view_count)

        if views_str:
            self.views_lbl = QLabel(views_str)
            self.views_lbl.setStyleSheet("color: gray; font-size: 11px;")
            meta_layout.addWidget(self.views_lbl)

        meta_layout.addStretch()
        details_layout.addLayout(meta_layout)
        layout.addLayout(details_layout)
        layout.setStretch(1, 1)

        # Actions layout: Inspect & Choose Quality + Quick Download
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(6)

        # Inspect button (gear/settings icon)
        self.btn_inspect = QPushButton()
        self.btn_inspect.setToolTip(tr("search_inspect_tooltip"))
        self.btn_inspect.setFixedSize(34, 34)
        self.btn_inspect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inspect.setStyleSheet("""
            QPushButton {
                border-radius: 8px;
                border: 1px solid rgba(148, 163, 184, 0.2);
                background: rgba(15, 23, 42, 0.4);
            }
            QPushButton:hover {
                background-color: rgba(59, 130, 246, 0.18);
                border-color: #3b82f6;
            }
        """)
        self.btn_inspect.setIcon(
            get_colored_icon("assets/icons/settings.svg", self.theme_manager.get_theme_color())
        )
        self.btn_inspect.setIconSize(QSize(17, 17))
        self.btn_inspect.clicked.connect(self.action_inspect)
        actions_layout.addWidget(self.btn_inspect)

        # Download button
        self.btn_download = QPushButton()
        self.btn_download.setToolTip(tr("search_quick_download_tooltip"))
        self.btn_download.setFixedSize(34, 34)
        self.btn_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download.setStyleSheet("""
            QPushButton {
                border-radius: 8px;
                border: 1px solid rgba(59, 130, 246, 0.4);
                background: rgba(59, 130, 246, 0.15);
            }
            QPushButton:hover {
                background-color: #3b82f6;
                border-color: #60a5fa;
            }
        """)
        self.btn_download.setIcon(get_colored_icon("assets/icons/download.svg", "#3b82f6"))
        self.btn_download.setIconSize(QSize(17, 17))
        self.btn_download.clicked.connect(self.action_download)
        actions_layout.addWidget(self.btn_download)

        layout.addLayout(actions_layout)
        self.update_theme()

    def action_inspect(self):
        if self.inspect_callback:
            self.inspect_callback(self.url)
        elif self.download_callback:
            self.action_download()

    def action_download(self):
        if self.download_callback:
            extra = {
                "uploader": self.uploader_lbl.text() if hasattr(self, "uploader_lbl") else "",
                "view_count": self.views_lbl.text()
                if hasattr(self, "views_lbl")
                else (str(self.view_count) if getattr(self, "view_count", None) else ""),
                "duration": getattr(self, "duration_sec", 0),
                "entries_count": str(self.view_count)
                if getattr(self, "is_playlist", False)
                else "",
                "thumbnail_url": self.thumbnail_url,
            }

            import inspect

            try:
                # نتحقق من بصمة الدالة بأمان قبل النداء بدل ما نمسك TypeError
                sig = inspect.signature(self.download_callback)
                params = list(sig.parameters.values())
                accepts_extra = (
                    any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
                    or len(params) >= 5
                )

                if accepts_extra:
                    self.download_callback(
                        self.url,
                        self.title_label._full_text,
                        self.thumb_lbl.pixmap(),
                        self.is_playlist,
                        extra,
                    )
                else:
                    self.download_callback(
                        self.url,
                        self.title_label._full_text,
                        self.thumb_lbl.pixmap(),
                        self.is_playlist,
                    )
            except Exception as e:
                from utils.logger import logger

                logger.error(f"Error calling download_callback: {e}")

    def update_thumbnail(self, image_data):
        if image_data:
            from PySide6.QtGui import QPixmap

            pixmap = QPixmap()
            if pixmap.loadFromData(image_data):
                scaled_thumb = pixmap.scaled(
                    100,
                    56,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.thumb_lbl.setPixmap(scaled_thumb)
                self.has_real_thumbnail = True
                self.update_theme()
                return

        self.thumb_lbl.hide_loading()
        icon_name = "package.svg" if self.is_playlist else "video.svg"
        placeholder_icon = get_colored_icon(
            f"assets/icons/{icon_name}", self.theme_manager.get_theme_color()
        )
        self.thumb_lbl.setPixmap(placeholder_icon.pixmap(QSize(24, 24)))

    def update_icon_colors(self, icon_color=None):
        self.update_theme(is_dark=self.theme_manager.is_dark())

    def update_theme(self, is_dark=None):
        from utils.theme import hex_to_rgb

        if is_dark is None:
            is_dark = self.theme_manager.is_dark()

        accent = self.theme_manager.get_accent_hex()
        rgb = hex_to_rgb(accent)

        if is_dark:
            card_bg = "#1e293b"
            card_border = "rgba(51, 65, 85, 0.7)"
            card_hover_bg = "#243249"
            card_hover_border = accent
            title_color = "#f8fafc"
            meta_color = "#94a3b8"
            thumb_border = "rgba(51, 65, 85, 0.8)"
            btn_inspect_bg = "rgba(15, 23, 42, 0.6)"
            btn_inspect_border = "rgba(148, 163, 184, 0.25)"
            btn_inspect_hover_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.2)"
            btn_dl_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.18)"
            btn_dl_border = accent
            btn_dl_hover_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.35)"
        else:
            card_bg = "#ffffff"
            card_border = "#cbd5e1"
            card_hover_bg = "#f8fafc"
            card_hover_border = accent
            title_color = "#0f172a"
            meta_color = "#64748b"
            thumb_border = "#cbd5e1"
            btn_inspect_bg = "#f8fafc"
            btn_inspect_border = "#cbd5e1"
            btn_inspect_hover_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.15)"
            btn_dl_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.12)"
            btn_dl_border = accent
            btn_dl_hover_bg = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.28)"

        self.setStyleSheet(f"""
            QFrame#SearchResultCard {{
                background-color: {card_bg};
                border: 1.5px solid {card_border};
                border-radius: 12px;
            }}
            QFrame#SearchResultCard:hover {{
                background-color: {card_hover_bg};
                border: 1.5px solid {card_hover_border};
            }}
        """)

        self.title_label.setStyleSheet(
            f"color: {title_color}; font-weight: bold; background: transparent; border: none;"
        )
        self.uploader_lbl.setStyleSheet(
            f"color: {meta_color}; font-size: 11px; background: transparent; border: none;"
        )
        if hasattr(self, "views_lbl"):
            self.views_lbl.setStyleSheet(
                f"color: {meta_color}; font-size: 11px; background: transparent; border: none;"
            )

        if hasattr(self, "thumb_lbl"):
            self.thumb_lbl.setStyleSheet(
                f"border-radius: 6px; border: 1px solid {thumb_border}; background-color: {'#111827' if is_dark else '#f1f5f9'};"
            )
            if not self.has_real_thumbnail and not self.thumb_lbl.spinner.isVisible():
                icon_name = "package.svg" if self.is_playlist else "video.svg"
                self.thumb_lbl.setPixmap(
                    get_colored_icon(f"assets/icons/{icon_name}", meta_color).pixmap(QSize(24, 24))
                )

        if hasattr(self, "btn_inspect"):
            self.btn_inspect.setObjectName("btn_search_inspect")
            self.btn_inspect.setStyleSheet(f"""
                QPushButton#btn_search_inspect {{
                    border-radius: 8px;
                    border: 1.5px solid {btn_inspect_border};
                    background-color: {btn_inspect_bg};
                }}
                QPushButton#btn_search_inspect:hover {{
                    background-color: {btn_inspect_hover_bg};
                    border-color: {accent};
                }}
            """)
            self.btn_inspect.setIcon(get_colored_icon("assets/icons/settings.svg", meta_color))

        if hasattr(self, "btn_download"):
            self.btn_download.setObjectName("btn_search_download")
            self.btn_download.setStyleSheet(f"""
                QPushButton#btn_search_download {{
                    border-radius: 8px;
                    border: 1.5px solid {btn_dl_border};
                    background-color: {btn_dl_bg};
                }}
                QPushButton#btn_search_download:hover {{
                    background-color: {btn_dl_hover_bg};
                    border-color: {accent};
                }}
            """)
            self.btn_download.setIcon(get_colored_icon("assets/icons/download.svg", accent))

        if hasattr(self, "badge"):
            badge_text = tr("badge_playlist") if self.is_playlist else tr("badge_video")
            self.badge.setText(badge_text)
            self.badge.setStyleSheet(f"""
                background-color: rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.12);
                color: {accent};
                border: 1px solid rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.35);
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 10px;
                font-weight: bold;
            """)
