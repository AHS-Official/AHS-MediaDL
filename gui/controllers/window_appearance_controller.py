"""Runtime appearance, theme and layout-direction behavior for the main window."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from gui.icons import get_app_icon, get_colored_icon, get_masked_app_icon
from utils.logger import logger
from utils.theme import hex_to_rgb


class MainWindowAppearanceController:
    """Apply the selected theme, accent and language layout to the main window."""

    @staticmethod
    def _refresh_nav_icons(window):
        """يلوّن أيقونات الـ sidebar: الـ active بالأكسنت والباقي بلون الثيم."""
        icon_color = window.theme_manager.get_theme_color()
        accent_color = window.theme_manager.get_accent_hex()
        nav_map = [
            (window.btn_nav_home, "assets/icons/plus.svg", "#ffffff"),
            (window.btn_nav_downloads, "assets/icons/download.svg", None),
            (window.btn_nav_history, "assets/icons/history.svg", None),
            (window.btn_nav_settings, "assets/icons/settings.svg", None),
        ]
        about_button = getattr(window, "btn_nav_about", None)
        if about_button is not None:
            nav_map.append((about_button, "assets/icons/info.svg", None))
        for btn, icon_path, forced_color in nav_map:
            color = forced_color or (accent_color if btn.isChecked() else icon_color)
            btn.setIcon(get_colored_icon(icon_path, color))

    @staticmethod
    def _refresh_add_download_button(window):
        """Keep the primary sidebar action synchronized with the chosen accent."""
        button = getattr(window, "btn_nav_home", None)
        if button is None:
            return
        accent = window.theme_manager.get_accent_hex()
        hover_getter = getattr(window.theme_manager, "get_accent_hover_hex", None)
        hover = hover_getter() if callable(hover_getter) else accent
        button.setStyleSheet(
            f"""
            QPushButton#btn_add_download {{
                background-color: {accent};
                color: #ffffff;
                border: none;
                border-radius: 9px;
                font-weight: 700;
                padding: 7px 10px;
            }}
            QPushButton#btn_add_download:hover {{
                background-color: {hover};
            }}
            QPushButton#btn_add_download:pressed {{
                background-color: {accent};
            }}
            """
        )

    @staticmethod
    def _refresh_top_header_style(window):
        """Keep the main header divider aligned with the selected accent color."""
        header = getattr(window, "top_header_bar", None)
        if header is None:
            return

        red, green, blue = hex_to_rgb(window.theme_manager.get_accent_hex())
        opacity = 0.22 if window.theme_manager.is_dark() else 0.28
        header.setStyleSheet(
            f"""
            QWidget#TopHeaderBar {{
                background: transparent;
                border-bottom: 1px solid rgba({red}, {green}, {blue}, {opacity});
            }}
            """
        )

    @staticmethod
    def _refresh_sidebar_separator_style(window):
        """Keep both navigation group dividers visible in light and dark themes."""
        border_color = "#334155" if window.theme_manager.is_dark() else "#e2e8f0"
        for separator in getattr(window, "sidebar_separators", ()):
            separator.setStyleSheet(
                f"QFrame#SidebarSeparator {{ background-color: {border_color}; border: none; }}"
            )

    @staticmethod
    def _apply_layout_direction(window, is_rtl):
        """Apply the selected language direction to the window and sidebar controls."""
        direction = Qt.LayoutDirection.RightToLeft if is_rtl else Qt.LayoutDirection.LeftToRight
        window.setLayoutDirection(direction)
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(direction)

        # Explicitly set direction on the sidebar subtree. Some styles/platforms
        # keep QPushButton icon/text placement from the widget creation direction.
        for name in (
            "main_app_widget",
            "sidebar",
            "btn_nav_home",
            "btn_nav_downloads",
            "btn_nav_history",
            "btn_nav_settings",
            "btn_nav_about",
        ):
            widget = getattr(window, name, None)
            if widget is not None:
                widget.setLayoutDirection(direction)

    @staticmethod
    def _refresh_directional_stylesheet(window, is_rtl):
        """Rebuild direction-dependent QSS after the application language changes."""
        font_family = window.settings_manager.get("font_family", "System Default")
        font_size = window.settings_manager.get("font_size", 12)
        try:
            stylesheet = window.theme_manager.get_style(font_family, font_size, is_rtl=is_rtl)
            window.setStyleSheet(stylesheet)
        except Exception as exc:
            logger.warning("Failed to refresh language-dependent styles: %s", exc)

    @staticmethod
    def apply_appearance(window, theme_name, font_family="System Default", font_size=12):
        """تطبيق الثيم ونوع وحجم الخط فوراً ديناميكياً من ملف بايثون الثيمات"""
        if font_family == "System Default":
            font = QApplication.font()
            font.setPointSize(font_size)
        else:
            font = QFont(font_family, font_size)
        QApplication.setFont(font)
        lang = window.settings_manager.get("language", "system")
        from utils.locales import resolve_lang

        lang = resolve_lang(lang)
        is_rtl = lang == "ar"
        window._apply_layout_direction(is_rtl)
        if hasattr(window, "theme_manager"):
            window.theme_manager.set_theme_mode(theme_name)

        app_icon = get_app_icon(window.theme_manager)
        if not app_icon.isNull():
            window.setWindowIcon(app_icon)
            app = QApplication.instance()
            if app is not None:
                app.setWindowIcon(app_icon)
            tray_icon = getattr(window, "tray_icon", None)
            if tray_icon is not None:
                tray_icon.setIcon(app_icon)

        try:
            from services.platform_integration import update_linux_desktop_icon

            update_linux_desktop_icon(window.theme_manager)
        except Exception as exc:
            logger.warning("Failed to refresh Linux desktop icon: %s", exc)

        try:
            qss_content = window.theme_manager.get_style(font_family, font_size, is_rtl=is_rtl)
            window.setStyleSheet(qss_content)
        except Exception:
            pass
        icon_color = window.theme_manager.get_theme_color()
        # Refresh nav icons with accent for active button
        window._refresh_nav_icons()
        MainWindowAppearanceController._refresh_add_download_button(window)
        MainWindowAppearanceController._refresh_top_header_style(window)
        MainWindowAppearanceController._refresh_sidebar_separator_style(window)
        if hasattr(window, "btn_dl_progress") and window.btn_dl_progress:
            window.btn_dl_progress.setIcon(
                get_colored_icon("assets/icons/download.svg", icon_color)
            )
        if hasattr(window, "btn_bell") and window.btn_bell:
            window.btn_bell.setIcon(get_colored_icon("assets/icons/bell.svg", icon_color))
        if hasattr(window, "btn_network_speed") and window.btn_network_speed:
            window.btn_network_speed.update_style()
        if hasattr(window, "lbl_logo") and window.lbl_logo:
            window.lbl_logo.setPixmap(get_masked_app_icon(34, 8, window.theme_manager))
        if hasattr(window, "logo_text") and window.logo_text:
            window.logo_text.setStyleSheet(
                f"color: {window.theme_manager.get_accent_hex()}; font-size: 16px; font-weight: 800; background: transparent; border: none;"
            )
        if hasattr(window, "page_search") and hasattr(window.page_search, "update_icon_colors"):
            window.page_search.update_icon_colors(icon_color)
        if hasattr(window, "page_downloads") and hasattr(
            window.page_downloads, "update_icon_colors"
        ):
            window.page_downloads.update_icon_colors(icon_color)
        if hasattr(window, "page_history") and hasattr(window.page_history, "update_icon_colors"):
            window.page_history.update_icon_colors(icon_color)
        if hasattr(window, "page_settings") and hasattr(window.page_settings, "update_icon_colors"):
            window.page_settings.update_icon_colors(icon_color)

        # Update accent colors
        if hasattr(window, "page_search") and hasattr(window.page_search, "update_accent_colors"):
            window.page_search.update_accent_colors()
        if hasattr(window, "page_downloads") and hasattr(
            window.page_downloads, "update_accent_colors"
        ):
            window.page_downloads.update_accent_colors()
        if hasattr(window, "page_history") and hasattr(window.page_history, "update_accent_colors"):
            window.page_history.update_accent_colors()
        if hasattr(window, "page_settings") and hasattr(
            window.page_settings, "update_accent_colors"
        ):
            window.page_settings.update_accent_colors()

        add_download_dialog = getattr(window, "_add_download_dialog", None)
        if add_download_dialog is not None and hasattr(add_download_dialog, "update_theme"):
            add_download_dialog.update_theme()

        if hasattr(window, "cards_layout") and window.cards_layout:
            for i in range(window.cards_layout.count()):
                widget = window.cards_layout.itemAt(i).widget()
                if widget and hasattr(widget, "update_icon_colors"):
                    widget.update_icon_colors(icon_color)
        if (
            hasattr(window, "page_history")
            and hasattr(window.page_history, "cards_layout")
            and window.page_history.cards_layout
        ):
            layout = window.page_history.cards_layout
            for i in range(layout.count()):
                widget = layout.itemAt(i).widget()
                if widget and hasattr(widget, "update_icon_colors"):
                    widget.update_icon_colors(icon_color)
