from utils.logger import logger
import os
import sys
import json
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QStackedWidget, QApplication, QSystemTrayIcon, QMenu
from PyQt6.QtCore import Qt, QSize, QTimer
from PyQt6.QtGui import QIcon, QFont
from gui.pages.search_page import SearchPage
from gui.pages.downloads_page import DownloadsPage
from gui.pages.history_page import HistoryPage
from gui.pages.settings_page import SettingsPage
from core.downloader import DownloadWorker
from gui.components.buttons import (
    DownloadProgressButton, NotificationBellButton, NetworkSpeedWidget,
    SidebarNavButton,
)
from gui.components.dialogs import NotificationsPopup, DownloadsPopup, InteractiveToast
from utils.helpers import resource_path, get_colored_icon, get_current_theme_color, get_data_path, get_masked_app_icon
from utils.locales import tr                                 
from utils.theme import get_style_sheet, get_accent_hex                                            

class VideoDownloader(QWidget):

    def __init__(self):
        super().__init__()
        from managers.settings_manager import SettingsManager
        from utils.theme import ThemeManager
        from managers.history_manager import HistoryManager
        from managers.notification_manager import NotificationManager
        from managers.download_manager import DownloadManager
        from managers.network_manager import NetworkManager

        self.settings_manager = SettingsManager()
        self.network_manager = NetworkManager(self)
        self.network_manager.status_changed.connect(self._on_network_status_changed)
        self.network_manager.start_polling(3000)
        self.theme_manager = ThemeManager(self.settings_manager)
        self.history_manager = HistoryManager()
        self.notification_manager = NotificationManager(self.settings_manager)
        self.download_manager = DownloadManager(self.settings_manager, self.network_manager)
        self.download_manager.worker_added.connect(self._on_global_worker_added)
        
        from managers.ui_manager import UIManager
        from managers.system_manager import SystemManager
        self.ui_manager = UIManager(self)
        self.system_manager = SystemManager(self)

        self.is_playlist_mode = False
        self.selected_playlist_entries = []
        self.settings_file = self.settings_manager.settings_file
        self.notifications_list = self.notification_manager.notifications_list
        self.pending_subtitle_reports = []
        self.pending_fallback_reports = []
        self.last_save_dir = self.settings_manager.get("last_save_dir")
        self.sidebar_expanded = True
        self.bypass_close_event = False
        self.is_exiting = False
        self._shutdown_complete = False
        self._shutdown_timer = None
        self.initUI()

    def initUI(self):
        self.setWindowTitle('AHS-MediaDL')
        icon_path = resource_path(os.path.join('assets', 'icon.ico'))
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.resize(1000, 720) 
        self.setMinimumSize(880, 580)

        self.tray_icon = QSystemTrayIcon(self)
        if os.path.exists(icon_path):
            self.tray_icon.setIcon(QIcon(icon_path))
        self.tray_icon.setToolTip('AHS-MediaDL')

        from PyQt6.QtWidgets import QMenu
        self.tray_menu = QMenu(self)
        self.action_restore = self.tray_menu.addAction(tr("tray_restore", "Restore Window"))
        self.action_restore.triggered.connect(self.restore_window)
        self.tray_menu.addSeparator()
        self.action_exit = self.tray_menu.addAction(tr("tray_exit", "Exit Application"))
        self.action_exit.triggered.connect(self.quit_application)
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(self.on_tray_activated)
        self.tray_icon.show()

        window_layout = QVBoxLayout(self)
        window_layout.setContentsMargins(0, 0, 0, 0)
        window_layout.setSpacing(0)
        self.main_stack = QStackedWidget()
        window_layout.addWidget(self.main_stack)
        self.main_app_widget = QWidget()
        app_layout = QHBoxLayout(self.main_app_widget)
        app_layout.setContentsMargins(0, 0, 0, 0)
        app_layout.setSpacing(0)
        self.sidebar = QWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(215)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(10, 12, 8, 12)
        sidebar_layout.setSpacing(8)
        self.header_widget = QWidget()
        self.header_widget.setFixedHeight(52)
        self.header_widget.setStyleSheet("background: transparent; border: none;")
        self.header_layout = QHBoxLayout(self.header_widget)
        self.header_layout.setContentsMargins(2, 2, 2, 2)
        self.header_layout.setSpacing(8)
        
        self.lbl_logo = QLabel()
        self.lbl_logo.setFixedSize(34, 34)
        self.lbl_logo.setScaledContents(True)
        self.lbl_logo.setStyleSheet("background: transparent; border: none;")
        self.lbl_logo.setPixmap(get_masked_app_icon(34, 8))
        self.lbl_logo.setToolTip("AHS-MediaDL — Click to toggle sidebar")
        self.lbl_logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_logo.mousePressEvent = lambda e: self.logo_clicked()
        self.header_layout.addWidget(self.lbl_logo, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        
        self.logo_text = QLabel("AHS-MediaDL")
        self.logo_text.setStyleSheet(f"color: {get_accent_hex()}; font-size: 16px; font-weight: 800; background: transparent; border: none;")
        self.header_layout.addWidget(self.logo_text)
        from PyQt6.QtWidgets import QSizePolicy
        self.header_spacer = QWidget()
        self.header_spacer.setStyleSheet("background: transparent; border: none;")
        self.header_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.header_layout.addWidget(self.header_spacer)
        self.btn_menu = QPushButton()
        self.btn_menu.setObjectName("btn_menu")
        self.btn_menu.setIcon(get_colored_icon("assets/icons/collapse.svg", get_current_theme_color()))
        self.btn_menu.setIconSize(QSize(16, 16))
        self.btn_menu.setFixedSize(28, 28)
        self.btn_menu.clicked.connect(self.ui_manager.toggle_sidebar)
        self.header_layout.addWidget(self.btn_menu)
        sidebar_layout.addWidget(self.header_widget)
        sidebar_layout.addSpacing(10)
        icon_color = get_current_theme_color()
        accent_color = get_accent_hex()
        self.btn_nav_home = SidebarNavButton(tr("nav_home", "Dashboard"))
        self.btn_nav_home.setIcon(get_colored_icon("assets/icons/search-lens.svg", accent_color))
        self.btn_nav_home.setIconSize(QSize(20, 20))
        self.btn_nav_home.setFixedHeight(42)
        self.btn_nav_home.setCheckable(True)
        self.btn_nav_home.setChecked(True)
        self.btn_nav_home.setToolTip(tr("nav_home"))
        self.btn_nav_home.clicked.connect(lambda: self.ui_manager.change_page(0))
        self.btn_nav_downloads = SidebarNavButton(tr("nav_downloads", "Downloads"))
        self.btn_nav_downloads.setIcon(get_colored_icon("assets/icons/download.svg", icon_color))
        self.btn_nav_downloads.setIconSize(QSize(20, 20))
        self.btn_nav_downloads.setFixedHeight(42)
        self.btn_nav_downloads.setCheckable(True)
        self.btn_nav_downloads.setToolTip(tr("nav_downloads"))
        self.btn_nav_downloads.clicked.connect(lambda: self.ui_manager.change_page(1))
        self.btn_nav_history = SidebarNavButton(tr("nav_history", "History"))
        self.btn_nav_history.setIcon(get_colored_icon("assets/icons/history.svg", icon_color))
        self.btn_nav_history.setIconSize(QSize(20, 20))
        self.btn_nav_history.setFixedHeight(42)
        self.btn_nav_history.setCheckable(True)
        self.btn_nav_history.setToolTip(tr("nav_history"))
        self.btn_nav_history.clicked.connect(lambda: self.ui_manager.change_page(2))
        sidebar_layout.addWidget(self.btn_nav_home)
        sidebar_layout.addWidget(self.btn_nav_downloads)
        sidebar_layout.addWidget(self.btn_nav_history)
        sidebar_layout.addStretch()
        self.btn_nav_settings = SidebarNavButton(tr("nav_settings", "Settings"))
        self.btn_nav_settings.setIcon(get_colored_icon("assets/icons/settings.svg", icon_color))
        self.btn_nav_settings.setIconSize(QSize(20, 20))
        self.btn_nav_settings.setFixedHeight(42)
        self.btn_nav_settings.setCheckable(True)
        self.btn_nav_settings.setToolTip(tr("nav_settings"))
        self.btn_nav_settings.clicked.connect(lambda: self.ui_manager.change_page(3))
        sidebar_layout.addWidget(self.btn_nav_settings)
        sidebar_layout.addSpacing(10)
        app_layout.addWidget(self.sidebar)
        content_container = QWidget()
        content_layout = QVBoxLayout(content_container)
        content_layout.setContentsMargins(15, 10, 15, 15)
        content_layout.setSpacing(10)
        self.top_header_bar = QWidget()
        self.top_header_bar.setFixedHeight(50)
        self.top_header_bar.setObjectName("TopHeaderBar")
        self.top_header_bar.setStyleSheet("""
            QWidget#TopHeaderBar {
                background: transparent;
                border-bottom: 1px solid rgba(59, 130, 246, 0.18);
            }
        """)
        top_header_layout = QHBoxLayout(self.top_header_bar)
        top_header_layout.setContentsMargins(5, 5, 5, 5)
        top_header_layout.setSpacing(10)
        self.page_title_lbl = QLabel(tr("nav_home"))
        self.page_title_lbl.setObjectName("PageTitleLabel")
        self.page_title_lbl.setStyleSheet("""
            QLabel#PageTitleLabel {
                font-size: 20px;
                font-weight: bold;
            }
        """)
        top_header_layout.addWidget(self.page_title_lbl)
        top_header_layout.addStretch()
        self.btn_network_speed = NetworkSpeedWidget(self)
        self.btn_network_speed.clicked.connect(self.show_network_stats_dialog)
        top_header_layout.addWidget(self.btn_network_speed)
        self.btn_dl_progress = DownloadProgressButton(self)
        self.btn_dl_progress.setIcon(get_colored_icon("assets/icons/download.svg", get_current_theme_color()))
        self.btn_dl_progress.setIconSize(QSize(18, 18))
        self.btn_dl_progress.setToolTip(tr("active_downloads_summary", "Downloads Progress"))
        self.btn_dl_progress.clicked.connect(self.show_downloads_popup)
        top_header_layout.addWidget(self.btn_dl_progress)
        self.btn_bell = NotificationBellButton(self)
        self.btn_bell.setIcon(get_colored_icon("assets/icons/bell.svg", get_current_theme_color()))
        self.btn_bell.setIconSize(QSize(18, 18))
        self.btn_bell.setToolTip(tr("notifications_title", "Notifications"))
        self.btn_bell.clicked.connect(self.show_bell_popup)
        top_header_layout.addWidget(self.btn_bell)
        content_layout.addWidget(self.top_header_bar)
        self.pages_stack = QStackedWidget()
        content_layout.addWidget(self.pages_stack)
        app_layout.addWidget(content_container)
        self.page_search = SearchPage(self)
        self.page_downloads = DownloadsPage(self)
        self.page_history = HistoryPage(self)
        self.page_settings = SettingsPage(self)
        self.cards_layout = self.page_downloads.cards_layout
        self.pages_stack.addWidget(self.page_search)
        self.pages_stack.addWidget(self.page_downloads)
        self.pages_stack.addWidget(self.page_history)
        from gui.pages.onboarding_page import OnboardingPage
        self.page_onboarding = OnboardingPage(self)
        self.main_stack.addWidget(self.main_app_widget)                                      
        self.main_stack.addWidget(self.page_settings)
        self.main_stack.addWidget(self.page_onboarding)
        
        theme_mode = self.settings_manager.get("theme", "auto")
        font_family = self.settings_manager.get("font_family", "System Default")
        font_size = self.settings_manager.get("font_size", 12)
        self.apply_appearance(theme_mode, font_family, font_size)
        self.ui_manager.change_page(0, animate=False) 
        self.global_progress_timer = QTimer(self)
        self.global_progress_timer.timeout.connect(self.update_global_progress_ui)
        self.global_progress_timer.setInterval(500)
        self.download_manager.download_started.connect(self._on_global_download_activity_changed)
        self.download_manager.download_finished.connect(self._on_global_download_activity_changed)
        self._global_state_refresh_timer = QTimer(self)
        self._global_state_refresh_timer.setSingleShot(True)
        self._global_state_refresh_timer.setInterval(50)
        self._global_state_refresh_timer.timeout.connect(self._flush_global_download_state)
        self._on_network_status_changed(self.network_manager.is_connected)
        
        first_launch = self.settings_manager.get("first_launch", True)
        if first_launch:
            self.main_stack.setCurrentWidget(self.page_onboarding)
        else:
            self.main_stack.setCurrentWidget(self.main_app_widget)
            
        QTimer.singleShot(200, self.load_incomplete_downloads)
        
        # Clipboard monitoring for foreground app
        self.last_monitored_url = ""
        clipboard = QApplication.clipboard()
        clipboard.dataChanged.connect(self.system_manager.on_clipboard_changed)

    def resizeEvent(self, event):
        super().resizeEvent(event)

    def show_network_stats_dialog(self):
        if not hasattr(self, 'network_stats_dialog'):
            from gui.components.dialogs import NetworkStatsDialog
            self.network_stats_dialog = NetworkStatsDialog(self)
        
        from PyQt6.QtCore import QPoint
        btn_pos = self.btn_network_speed.mapToGlobal(QPoint(0, self.btn_network_speed.height()))
        dialog_x = btn_pos.x() - self.network_stats_dialog.width() + self.btn_network_speed.width()
        dialog_y = btn_pos.y() + 5
        self.network_stats_dialog.move(dialog_x, dialog_y)
        
        if self.network_stats_dialog.isVisible():
            self.network_stats_dialog.hide()
        else:
            self.network_stats_dialog.show()
            self.network_stats_dialog.raise_()
            self.network_stats_dialog.activateWindow()

    def logo_clicked(self):
        self.ui_manager.toggle_sidebar()


    def _refresh_nav_icons(self):
        """يلوّن أيقونات الـ sidebar: الـ active بالأكسنت والباقي بلون الثيم."""
        icon_color = get_current_theme_color()
        accent_color = get_accent_hex()
        nav_map = [
            (self.btn_nav_home,      "assets/icons/search-lens.svg"),
            (self.btn_nav_downloads, "assets/icons/download.svg"),
            (self.btn_nav_history,   "assets/icons/history.svg"),
            (self.btn_nav_settings,  "assets/icons/settings.svg"),
        ]
        for btn, icon_path in nav_map:
            color = accent_color if btn.isChecked() else icon_color
            btn.setIcon(get_colored_icon(icon_path, color))

    def load_incomplete_downloads(self):
        inc_file = get_data_path(os.path.join('data', 'incomplete_downloads.json'))
        if not os.path.exists(inc_file):
            return
        try:
            with open(inc_file, 'r', encoding='utf-8') as f:
                incomplete = json.load(f)

            if not isinstance(incomplete, list):
                raise ValueError("Incomplete downloads recovery data must be a list")

            if not incomplete:
                os.remove(inc_file)
                return

            from utils.download_factory import create_download_card
            from utils.download_recovery import should_restore_manual_pause

            self.ui_manager.change_page(1)

            for item in incomplete:
                url = item.get('url')
                format_code = item.get('format_code')
                save_path = item.get('save_path')
                sub_lang = item.get('sub_lang')
                is_playlist_sub = item.get('is_playlist_sub', False)
                title = item.get('title', 'Video')
                media_type = item.get('media_type', 'video')
                duration = item.get('duration', '00:00')
                
                card, _worker = create_download_card(
                    main_app=self,
                    url=url,
                    title=title,
                    format_code=format_code,
                    save_path=save_path,
                    sub_lang=sub_lang,
                    is_playlist_sub=is_playlist_sub,
                    media_type=media_type,
                    duration=duration,
                    thumbnail_pixmap=None,
                    thumbnail_url=item.get("thumbnail_url"),
                )

                # Restore an explicit user pause before the queue is allowed to start.
                if should_restore_manual_pause(item):
                    card.action_pause_resume()

            self.download_manager.process_queue()

            # Remove the recovery file only after all records were restored.
            os.remove(inc_file)
        except Exception as e:
            logger.warning(f"Error loading incomplete downloads: {e}")

    def load_settings(self):
        return self.settings_manager.get("last_save_dir", os.path.expanduser("~"))

    def save_settings(self, path):
        self.last_save_dir = path
        self.settings_manager.set("last_save_dir", path)

    def restore_window(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()
        if sys.platform == 'win32':
            try:
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                hwnd = wintypes.HWND(int(self.winId()))
                user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
                user32.ShowWindow.restype = wintypes.BOOL
                user32.SetForegroundWindow.argtypes = [wintypes.HWND]
                user32.SetForegroundWindow.restype = wintypes.BOOL
                user32.ShowWindow(hwnd, 9)  # 9 = SW_RESTORE
                user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    def toggle_window_visibility(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
            from utils.helpers import trim_working_set_memory
            trim_working_set_memory()
        else:
            self.restore_window()

    def on_tray_activated(self, reason):
        from PyQt6.QtWidgets import QSystemTrayIcon
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.toggle_window_visibility()

    def quit_application(self):
        # Explicit tray-menu exit bypasses the "run in background" close action.
        self.bypass_close_event = True
        self.close()



    def handle_incoming_url(self, url):
        self.system_manager.handle_incoming_url(url)

    def show_final_downloads_report(self):
        if not self.pending_subtitle_reports and not self.pending_fallback_reports:
            return
        report_text = ""
        if self.pending_subtitle_reports:
            report_text += tr("report_subtitles_header")
            for title, desc_key, lang_name in self.pending_subtitle_reports:
                if lang_name:
                    desc = tr(desc_key).format(lang=lang_name)
                else:
                    desc = tr(desc_key)
                report_text += f"• {title}:\n  ← {desc}\n\n"
        if self.pending_fallback_reports:
            report_text += tr("report_fallback_header")
            for title, req, down in self.pending_fallback_reports:
                desc = tr("report_fallback_desc").format(req=req, down=down)
                report_text += f"• {title}:\n  ← {desc}\n\n"
        self.pending_subtitle_reports.clear()
        self.pending_fallback_reports.clear()
        from PyQt6.QtWidgets import QMessageBox
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(tr("playlist_detected_title", "تقرير التنزيل النهائي (Download Summary)"))
        msg_box.setText(report_text.strip())
        msg_box.setIcon(QMessageBox.Icon.Information)
        msg_box.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg_box.button(QMessageBox.StandardButton.Ok).setText(tr("btn_done", "Done"))
        msg_box.show()

    def show_notification(self, title, message, icon=None):
        """ إظهار إشعار سطح المكتب للمستخدم عند اكتمال التنزيل (إذا تم تفعيلها) """
        tray = getattr(self, 'tray_icon', None)
        self.notification_manager.add_notification(title, message, tray, icon)
        if hasattr(self, 'btn_bell') and self.btn_bell:
            self.btn_bell.set_has_notifications(self.notification_manager.has_unread())

    def _apply_layout_direction(self, is_rtl):
        """Apply the selected language direction to the window and sidebar controls."""
        direction = (
            Qt.LayoutDirection.RightToLeft
            if is_rtl else Qt.LayoutDirection.LeftToRight
        )
        self.setLayoutDirection(direction)
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(direction)

        # Explicitly set direction on the sidebar subtree. Some styles/platforms
        # keep QPushButton icon/text placement from the widget creation direction.
        for name in (
            "main_app_widget", "sidebar", "btn_nav_home",
            "btn_nav_downloads", "btn_nav_history", "btn_nav_settings",
        ):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setLayoutDirection(direction)

    def _refresh_directional_stylesheet(self, is_rtl):
        """Rebuild direction-dependent QSS after the application language changes."""
        theme_name = self.settings_manager.get("theme", "auto")
        font_family = self.settings_manager.get("font_family", "System Default")
        font_size = self.settings_manager.get("font_size", 12)
        try:
            stylesheet = get_style_sheet(
                theme_name, font_family, font_size, is_rtl=is_rtl
            )
            self.setStyleSheet(stylesheet)
        except Exception as exc:
            logger.warning("Failed to refresh language-dependent styles: %s", exc)

    def apply_appearance(self, theme_name, font_family="System Default", font_size=12):
        """ تطبيق الثيم ونوع وحجم الخط فوراً ديناميكياً من ملف بايثون الثيمات """
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtGui import QFont
        if font_family == "System Default":
            font = QApplication.font()
            font.setPointSize(font_size)
        else:
            font = QFont(font_family, font_size)
        QApplication.setFont(font)
        lang = self.settings_manager.get("language", "system")
        from utils.locales import resolve_lang
        lang = resolve_lang(lang)
        is_rtl = (lang == "ar")
        self._apply_layout_direction(is_rtl)
        if hasattr(self, 'theme_manager'):
            self.theme_manager.set_theme_mode(theme_name)
        try:
            qss_content = get_style_sheet(theme_name, font_family, font_size, is_rtl=is_rtl)
            self.setStyleSheet(qss_content)
        except Exception:
            pass
        from utils.theme import DARK, LIGHT
        actual_theme = theme_name
        if theme_name == "auto":
            from utils.helpers import detect_system_theme
            actual_theme = detect_system_theme()
        icon_color = DARK["text_primary"] if actual_theme == "dark" else LIGHT["text_primary"]
        # Refresh nav icons with accent for active button
        self._refresh_nav_icons()
        menu_icon = "assets/icons/collapse.svg" if self.sidebar_expanded else "assets/icons/expand.svg"
        self.btn_menu.setIcon(get_colored_icon(menu_icon, icon_color))
        if hasattr(self, 'btn_dl_progress') and self.btn_dl_progress:
            self.btn_dl_progress.setIcon(get_colored_icon("assets/icons/download.svg", icon_color))
        if hasattr(self, 'btn_bell') and self.btn_bell:
            self.btn_bell.setIcon(get_colored_icon("assets/icons/bell.svg", icon_color))
        if hasattr(self, 'btn_network_speed') and self.btn_network_speed:
            self.btn_network_speed.update_style()
        if hasattr(self, 'lbl_logo') and self.lbl_logo:
            self.lbl_logo.setPixmap(get_masked_app_icon(34, 8))
        if hasattr(self, 'logo_text') and self.logo_text:
            self.logo_text.setStyleSheet(f"color: {get_accent_hex()}; font-size: 16px; font-weight: 800; background: transparent; border: none;")
        if hasattr(self, 'page_search') and hasattr(self.page_search, 'update_icon_colors'):
            self.page_search.update_icon_colors(icon_color)
        if hasattr(self, 'page_downloads') and hasattr(self.page_downloads, 'update_icon_colors'):
            self.page_downloads.update_icon_colors(icon_color)
        if hasattr(self, 'page_history') and hasattr(self.page_history, 'update_icon_colors'):
            self.page_history.update_icon_colors(icon_color)
        if hasattr(self, 'page_settings') and hasattr(self.page_settings, 'update_icon_colors'):
            self.page_settings.update_icon_colors(icon_color)
            
        # Update accent colors
        if hasattr(self, 'page_search') and hasattr(self.page_search, 'update_accent_colors'):
            self.page_search.update_accent_colors()
        if hasattr(self, 'page_downloads') and hasattr(self.page_downloads, 'update_accent_colors'):
            self.page_downloads.update_accent_colors()
        if hasattr(self, 'page_history') and hasattr(self.page_history, 'update_accent_colors'):
            self.page_history.update_accent_colors()
        if hasattr(self, 'page_settings') and hasattr(self.page_settings, 'update_accent_colors'):
            self.page_settings.update_accent_colors()

        if hasattr(self, 'cards_layout') and self.cards_layout:
            for i in range(self.cards_layout.count()):
                widget = self.cards_layout.itemAt(i).widget()
                if widget and hasattr(widget, 'update_icon_colors'):
                    widget.update_icon_colors(icon_color)
        if hasattr(self, 'page_history') and hasattr(self.page_history, 'cards_layout') and self.page_history.cards_layout:
            layout = self.page_history.cards_layout
            for i in range(layout.count()):
                widget = layout.itemAt(i).widget()
                if widget and hasattr(widget, 'update_icon_colors'):
                    widget.update_icon_colors(icon_color)

    def update_app_download_rules(self, data):
        """ تحديث القواعد والحد الأقصى للتحميلات المتزامنة فوراً عند الضغط على حفظ """
        c_type = data.get("concurrent_type", "3")
        if c_type == "custom":
            self.download_manager.max_concurrent = data.get("custom_concurrent_value", 3)
        else:
            self.download_manager.max_concurrent = int(c_type)
        self.download_manager.process_queue()
        self.update_active_speed_limits()

    def update_active_speed_limits(self):
        """ 🧠 إدارة النطاق الترددي التفاعلية من الذاكرة مباشرة دون قراءة القرص """
        limit_bps = None
        speed_type = self.settings_manager.get("speed_limit_type", "unlimited")
        if speed_type == "2M":
            limit_bps = 2 * 1024 * 1024
        elif speed_type == "1M":
            limit_bps = 1024 * 1024
        elif speed_type == "500K":
            limit_bps = 500 * 1024
        elif speed_type == "custom":
            val = self.settings_manager.get("custom_speed_value", 100)
            unit = self.settings_manager.get("custom_speed_unit", "KB")
            mult = 1024 * 1024 if unit == "MB" else 1024
            limit_bps = int(val * mult)

        active = self._get_live_active_workers()
        num_active = len(active)
        if num_active > 0 and limit_bps is not None:
            divided_limit = int(limit_bps / num_active)
            for worker in active:
                worker.update_rate_limit(divided_limit)
        elif num_active > 0:
            for worker in active:
                worker.update_rate_limit(None)

    def show_bell_popup(self):
        self.bell_popup = NotificationsPopup(self, self)
        btn_pos = self.btn_bell.mapToGlobal(self.btn_bell.rect().bottomLeft())
        is_rtl = (self.layoutDirection() == Qt.LayoutDirection.RightToLeft)
        if is_rtl:
            popup_x = btn_pos.x()
        else:
            popup_x = btn_pos.x() - 300 + 32
        popup_y = btn_pos.y() + 5
        self.bell_popup.move(popup_x, popup_y)
        self.bell_popup.show()
        self.btn_bell.set_has_notifications(False)
        self.notification_manager.mark_all_read()

    def show_downloads_popup(self):
        self.downloads_popup = DownloadsPopup(self, self)
        btn_pos = self.btn_dl_progress.mapToGlobal(self.btn_dl_progress.rect().bottomLeft())
        is_rtl = (self.layoutDirection() == Qt.LayoutDirection.RightToLeft)
        if is_rtl:
            popup_x = btn_pos.x()
        else:
            popup_x = btn_pos.x() - 260 + 32
        popup_y = btn_pos.y() + 5
        self.downloads_popup.move(popup_x, popup_y)
        self.downloads_popup.show()

    def _get_live_active_workers(self):
        """Return only live, unpaused workers currently downloading."""
        from PyQt6 import sip

        active = []
        for worker in list(getattr(self.download_manager, "active_workers", ())):
            try:
                if sip.isdeleted(worker) or not worker.isRunning():
                    continue
                if getattr(worker, "is_paused", False) or getattr(worker, "is_cancelled", False):
                    continue
                active.append(worker)
            except (AttributeError, RuntimeError, TypeError):
                continue
        return active

    def _sync_global_progress_timer(self):
        """Poll global progress only while at least one download is running."""
        timer = getattr(self, "global_progress_timer", None)
        if timer is None:
            return

        has_active_downloads = bool(self._get_live_active_workers())
        if has_active_downloads:
            if not timer.isActive():
                timer.start(500)
        elif timer.isActive():
            timer.stop()

    def _on_global_worker_added(self, worker):
        """Observe pause/resume/cancel events, including queued workers."""
        state_signal = getattr(worker, "state_changed", None)
        if state_signal is None:
            return

        try:
            state_signal.disconnect(self._on_global_worker_state_changed)
        except (TypeError, RuntimeError):
            pass
        try:
            state_signal.connect(self._on_global_worker_state_changed)
        except (TypeError, RuntimeError):
            pass

    def _schedule_global_download_state_refresh(self):
        """Coalesce bursts of worker state changes into one UI refresh."""
        timer = getattr(self, "_global_state_refresh_timer", None)
        if timer is None:
            self._flush_global_download_state()
        elif not timer.isActive():
            timer.start()

    def _on_global_worker_state_changed(self):
        """Schedule a refresh after a worker pause, resume or cancellation."""
        self._schedule_global_download_state_refresh()

    def _on_global_download_activity_changed(self, _worker=None):
        """Schedule a refresh when a download starts or finishes."""
        self._schedule_global_download_state_refresh()

    def _flush_global_download_state(self):
        """Apply coalesced queue, speed-limit and global-indicator updates."""
        if hasattr(self, "page_downloads"):
            self.page_downloads.check_empty_state()
        self.update_active_speed_limits()
        self._sync_global_progress_timer()
        self.update_global_progress_ui()

    def _on_network_status_changed(self, _is_connected):
        """Update the network indicator when connectivity changes."""
        self._sync_global_progress_timer()
        self.update_global_progress_ui()

    def update_global_progress_ui(self):
        if not hasattr(self, "btn_dl_progress") or not hasattr(self, "download_manager"):
            return

        active_workers = self._get_live_active_workers()
        progress_values = []
        for worker in active_workers:
            try:
                percent = int(getattr(worker, "last_percent", 0) or 0)
            except (TypeError, ValueError):
                percent = 0
            if percent < 100:
                progress_values.append(max(0, percent))

        if progress_values:
            avg_progress = sum(progress_values) / len(progress_values)
            self.btn_dl_progress.set_progress(avg_progress, is_active=True)
        else:
            self.btn_dl_progress.set_progress(0.0, is_active=False)

        if hasattr(self, "btn_network_speed"):
            is_connected = self.network_manager.is_connected
            total_speed_bps = sum(
                float(getattr(worker, "current_speed_bps", 0) or 0)
                for worker in active_workers
            ) if is_connected else 0.0

            from managers.network_manager import NetworkTracker
            tracker = NetworkTracker()
            tracker.set_current_speed(total_speed_bps)
            stats = tracker.get_stats()
            self.btn_network_speed.update_speed(is_connected, stats.get("rx_speed", 0))


    def retranslate_app(self):
        from utils.locales import set_current_language, resolve_lang, tr
        lang = self.settings_manager.get("language", "system")
        set_current_language(lang)
        
        actual_lang = resolve_lang(lang)
        is_rtl = (actual_lang == "ar")
        self._apply_layout_direction(is_rtl)
        # Refresh QSS too: its sidebar text alignment and border side depend on RTL/LTR.
        self._refresh_directional_stylesheet(is_rtl)
        
        if self.sidebar_expanded:
            self.btn_nav_home.setText(tr("nav_home"))
            self.btn_nav_downloads.setText(tr("nav_downloads"))
            self.btn_nav_history.setText(tr("nav_history"))
            self.btn_nav_settings.setText(tr("nav_settings"))
        else:
            self.btn_nav_home.setText("")
            self.btn_nav_downloads.setText("")
            self.btn_nav_history.setText("")
            self.btn_nav_settings.setText("")
            
        self.btn_nav_home.setToolTip(tr("nav_home"))
        self.btn_nav_downloads.setToolTip(tr("nav_downloads"))
        self.btn_nav_history.setToolTip(tr("nav_history"))
        self.btn_nav_settings.setToolTip(tr("nav_settings"))
        
        if hasattr(self, 'action_restore') and self.action_restore:
            self.action_restore.setText(tr("tray_restore", "Restore Window"))
        if hasattr(self, 'action_exit') and self.action_exit:
            self.action_exit.setText(tr("tray_exit", "Exit Application"))

        pages = [
            getattr(self, 'page_search', None),
            getattr(self, 'page_downloads', None),
            getattr(self, 'page_history', None),
            getattr(self, 'page_settings', None),
            getattr(self, 'page_onboarding', None)
        ]
        for page in pages:
            if page:
                if not hasattr(page, 'retranslate_ui'):
                    logger.warning(f"{page.__class__.__name__} is missing retranslate_ui method!")
                else:
                    page.retranslate_ui()

    def finish_onboarding(self):
        self.retranslate_app()
        self.main_stack.setCurrentWidget(self.main_app_widget)

    def _has_pending_downloads(self):
        manager = getattr(self, "download_manager", None)
        if manager is None:
            return False

        from PyQt6 import sip
        for worker in list(manager.active_workers) + list(manager.waiting_workers):
            try:
                if not sip.isdeleted(worker) and not getattr(worker, "is_cancelled", False):
                    return True
            except (RuntimeError, TypeError):
                continue
        return False

    def _confirm_exit_with_downloads(self):
        if not self._has_pending_downloads():
            return True

        from PyQt6.QtWidgets import QMessageBox
        dialog = QMessageBox(self)
        dialog.setWindowTitle(tr("confirm_exit_downloads_title", "Downloads in progress"))
        dialog.setText(
            tr(
                "confirm_exit_downloads_message",
                "There are downloads in progress. Exit and save them to resume next time?",
            )
        )
        dialog.setIcon(QMessageBox.Icon.Warning)
        exit_button = dialog.addButton(
            tr("btn_exit_save_downloads", "Exit and save downloads"),
            QMessageBox.ButtonRole.AcceptRole,
        )
        cancel_button = dialog.addButton(
            tr("btn_cancel", "Cancel"),
            QMessageBox.ButtonRole.RejectRole,
        )
        dialog.setDefaultButton(cancel_button)
        dialog.setEscapeButton(cancel_button)
        dialog.exec()
        return dialog.clickedButton() == exit_button

    def closeEvent(self, event):
        run_in_background = self.settings_manager.get("run_in_background", False)
        if run_in_background and not getattr(self, 'bypass_close_event', False):
            event.ignore()
            self.hide()
            from utils.helpers import trim_working_set_memory
            trim_working_set_memory()
            return

        if self._shutdown_complete:
            event.accept()
            QApplication.quit()
            return

        # Keep the window and Qt event loop alive until all download threads stop.
        event.ignore()
        if self.is_exiting:
            return

        if not self._confirm_exit_with_downloads():
            # The tray Exit action bypasses run-in-background; reset it when the
            # user cancels the confirmation so the next close behaves normally.
            self.bypass_close_event = False
            return

        self.is_exiting = True
        self._begin_graceful_shutdown()

    def _begin_graceful_shutdown(self):
        """Persist resumable work, request cancellation and poll thread status."""
        # Save truly incomplete downloads before cancellation changes their state.
        incomplete = []
        from gui.components.cards import DownloadCard
        from utils.download_recovery import get_persisted_pause_reason
        for i in range(self.cards_layout.count()):
            item = self.cards_layout.itemAt(i)
            if item:
                widget = item.widget()
                if isinstance(widget, DownloadCard):
                    worker = getattr(widget, 'worker', None)
                    is_cancelled = getattr(worker, 'is_cancelled', False) if worker else False
                    is_finished_or_failed = (
                        not widget.btn_open.isHidden() or
                        not widget.btn_reload.isHidden() or
                        is_cancelled
                    )
                    if not is_finished_or_failed:
                        incomplete.append({
                            'title': widget.title_label._full_text,
                            'url': widget.url,
                            'format_code': widget.format_code,
                            'save_path': widget.save_path,
                            'sub_lang': widget.sub_lang,
                            'is_playlist_sub': widget.is_playlist_sub,
                            'media_type': getattr(widget, 'media_type', 'video'),
                            'duration': getattr(widget, 'duration', '00:00'),
                            'thumbnail_url': getattr(widget, 'thumbnail_url', None),
                            'pause_reason': get_persisted_pause_reason(worker),
                        })

        inc_file = get_data_path(os.path.join('data', 'incomplete_downloads.json'))
        try:
            if incomplete:
                os.makedirs(os.path.dirname(inc_file), exist_ok=True)
                temp_file = inc_file + ".tmp"
                with open(temp_file, 'w', encoding='utf-8') as f:
                    json.dump(incomplete, f, ensure_ascii=False, indent=4)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temp_file, inc_file)
            elif os.path.exists(inc_file):
                os.remove(inc_file)
        except Exception as e:
            logger.warning(f"Error saving incomplete downloads: {e}")
            temp_file = locals().get("temp_file")
            if temp_file and os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except OSError:
                    pass

            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(
                self,
                tr("recovery_save_failed_title", "Could not save download recovery"),
                tr(
                    "recovery_save_failed_message",
                    "The recovery information could not be saved. The application will stay open so your downloads are not lost.",
                ).format(error=e),
            )
            self.is_exiting = False
            self.bypass_close_event = False
            return

        # Stop sources that could enqueue more work during shutdown.
        if hasattr(self, 'network_manager'):
            self.network_manager.stop_polling()
        if hasattr(self, 'global_progress_timer') and self.global_progress_timer.isActive():
            self.global_progress_timer.stop()
        if hasattr(self, '_global_state_refresh_timer') and self._global_state_refresh_timer.isActive():
            self._global_state_refresh_timer.stop()
        if hasattr(self, '_ipc_server'):
            self._ipc_server.close()
        if hasattr(self, 'tray_icon'):
            self.tray_icon.hide()

        if hasattr(self, 'download_manager'):
            self.download_manager.cancel_all(preserve_partial_files=True)

        self._shutdown_timer = QTimer(self)
        self._shutdown_timer.setInterval(100)
        self._shutdown_timer.timeout.connect(self._poll_graceful_shutdown)
        self._shutdown_timer.start()

    def _poll_graceful_shutdown(self):
        manager = getattr(self, 'download_manager', None)
        if manager is not None and manager.has_running_workers():
            return

        if self._shutdown_timer is not None:
            self._shutdown_timer.stop()

        # Flush deferred network-usage statistics after downloads have stopped.
        from managers.network_manager import NetworkTracker
        tracker = getattr(NetworkTracker, "_instance", None)
        if tracker is not None:
            try:
                if not tracker.flush_pending_stats():
                    logger.warning("Failed to flush pending network-usage statistics during shutdown")
            except Exception:
                logger.exception("Unexpected error while flushing network-usage statistics")
            finally:
                tracker.save_timer.stop()

        self._shutdown_complete = True
        self.close()
