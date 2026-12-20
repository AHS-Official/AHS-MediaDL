import json
import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.components.buttons import (
    DownloadProgressButton,
    NetworkSpeedWidget,
    NotificationBellButton,
    SidebarNavButton,
)
from gui.components.dialogs import DownloadsPopup, NotificationsPopup
from gui.components.dialogs.add_download_dialog import AddDownloadDialog
from gui.components.dialogs.about_dialog import AboutDialog
from gui.controllers.global_download_progress_controller import GlobalDownloadProgressController
from gui.controllers.main_window_shutdown_controller import MainWindowShutdownController
from gui.controllers.window_appearance_controller import MainWindowAppearanceController
from gui.controllers.window_tray_controller import WindowTrayController
from gui.icons import get_app_icon, get_colored_icon, get_masked_app_icon
from gui.pages.downloads_page import DownloadsPage
from gui.pages.history_page import HistoryPage
from gui.pages.search_page import SearchPage
from gui.pages.settings_page import SettingsPage
from services.binary_manager import BinaryManager
from utils.locales import tr
from utils.logger import logger
from utils.paths import get_data_path


class VideoDownloader(QWidget):
    def __init__(self, application_services):
        super().__init__()
        if application_services is None:
            raise ValueError("VideoDownloader requires application services")

        self.application_services = application_services
        self.application_services.attach_to(self)
        self.settings_manager = application_services.settings_manager
        BinaryManager.set_preferences(
            yt_dlp=self.settings_manager.get("yt_dlp_preference", "auto"),
            ffmpeg=self.settings_manager.get("ffmpeg_preference", "auto"),
        )
        self.settings_manager.setting_changed.connect(self._on_tool_setting_changed)
        self.theme_manager = application_services.theme_manager
        self.network_manager = application_services.network_manager
        self.network_tracker = application_services.network_tracker
        self.history_manager = application_services.history_manager
        self.notification_manager = application_services.notification_manager
        self.download_manager = application_services.download_manager
        self.network_manager.status_changed.connect(self._on_network_status_changed)
        self.network_manager.start_polling(3000)
        self.download_manager.worker_added.connect(self._on_global_worker_added)

        from gui.controllers.download_controller import DownloadController
        from gui.controllers.navigation_controller import NavigationController
        from gui.controllers.system_controller import SystemController

        self.navigation_controller = NavigationController(self)
        self.download_controller = DownloadController(self)
        self.system_controller = SystemController(self)

        self.is_playlist_mode = False
        self.selected_playlist_entries = []
        self.settings_file = self.settings_manager.settings_file
        self.notifications_list = self.notification_manager.notifications_list
        self.last_save_dir = self.settings_manager.get("last_save_dir")
        self.bypass_close_event = False
        self.is_exiting = False
        self._shutdown_complete = False
        self._ipc_server: QLocalServer | None = None
        self._shutdown_timer = None
        self.initUI()

    def initUI(self):
        self.setWindowTitle("AHS-MediaDL")
        app_icon = get_app_icon(self.theme_manager)
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.resize(1000, 720)
        self.setMinimumSize(880, 580)

        WindowTrayController.setup(self, app_icon)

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
        self.lbl_logo.setPixmap(get_masked_app_icon(34, 8, self.theme_manager))
        self.header_layout.addWidget(
            self.lbl_logo, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.logo_text = QLabel("AHS-MediaDL")
        self.logo_text.setStyleSheet(
            f"color: {self.theme_manager.get_accent_hex()}; font-size: 16px; font-weight: 800; background: transparent; border: none;"
        )
        self.header_layout.addWidget(self.logo_text)
        from PySide6.QtWidgets import QSizePolicy

        self.header_spacer = QWidget()
        self.header_spacer.setStyleSheet("background: transparent; border: none;")
        self.header_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.header_layout.addWidget(self.header_spacer)
        sidebar_layout.addWidget(self.header_widget)
        sidebar_layout.addSpacing(10)
        icon_color = self.theme_manager.get_theme_color()
        # Main add action: keep the existing SearchPage workflow, but present
        # it in a focused modal instead of treating it as a navigation page.
        self.btn_nav_home = SidebarNavButton(tr("add_new_download"), self.sidebar)
        self.btn_nav_home.setObjectName("btn_add_download")
        self.btn_nav_home.setIcon(get_colored_icon("assets/icons/plus.svg", "#ffffff"))
        self.btn_nav_home.setIconSize(QSize(18, 18))
        self.btn_nav_home.setFixedHeight(50)
        self.btn_nav_home.setCheckable(False)
        self.btn_nav_home.setToolTip(tr("add_new_download"))
        self.btn_nav_home.clicked.connect(self.open_add_download_dialog)

        self.sidebar_separators = []

        def create_sidebar_separator():
            separator = QFrame(self.sidebar)
            separator.setObjectName("SidebarSeparator")
            separator.setFrameShape(QFrame.Shape.HLine)
            separator.setFrameShadow(QFrame.Shadow.Plain)
            separator.setFixedHeight(1)
            self.sidebar_separators.append(separator)
            return separator

        self.btn_nav_downloads = SidebarNavButton(tr("nav_downloads"))
        self.btn_nav_downloads.setIcon(get_colored_icon("assets/icons/download.svg", icon_color))
        self.btn_nav_downloads.setIconSize(QSize(20, 20))
        self.btn_nav_downloads.setFixedHeight(42)
        self.btn_nav_downloads.setCheckable(True)
        self.btn_nav_downloads.setToolTip(tr("nav_downloads"))
        self.btn_nav_downloads.clicked.connect(lambda: self.navigation_controller.change_page(1))
        self.btn_nav_history = SidebarNavButton(tr("nav_history"))
        self.btn_nav_history.setIcon(get_colored_icon("assets/icons/history.svg", icon_color))
        self.btn_nav_history.setIconSize(QSize(20, 20))
        self.btn_nav_history.setFixedHeight(42)
        self.btn_nav_history.setCheckable(True)
        self.btn_nav_history.setToolTip(tr("nav_history"))
        self.btn_nav_history.clicked.connect(lambda: self.navigation_controller.change_page(2))
        sidebar_layout.addWidget(self.btn_nav_home)
        sidebar_layout.addWidget(create_sidebar_separator())
        sidebar_layout.addWidget(self.btn_nav_downloads)
        sidebar_layout.addWidget(self.btn_nav_history)
        sidebar_layout.addStretch()
        sidebar_layout.addWidget(create_sidebar_separator())
        self.btn_nav_settings = SidebarNavButton(tr("nav_settings"))
        self.btn_nav_settings.setIcon(get_colored_icon("assets/icons/settings.svg", icon_color))
        self.btn_nav_settings.setIconSize(QSize(20, 20))
        self.btn_nav_settings.setFixedHeight(42)
        self.btn_nav_settings.setCheckable(True)
        self.btn_nav_settings.setToolTip(tr("nav_settings"))
        self.btn_nav_settings.clicked.connect(lambda: self.navigation_controller.change_page(3))
        self.btn_nav_about = SidebarNavButton(tr("nav_about"))
        self.btn_nav_about.setIcon(get_colored_icon("assets/icons/info.svg", icon_color))
        self.btn_nav_about.setIconSize(QSize(20, 20))
        self.btn_nav_about.setFixedHeight(42)
        self.btn_nav_about.setToolTip(tr("nav_about"))
        self.btn_nav_about.clicked.connect(self.show_about_dialog)
        sidebar_layout.addWidget(self.btn_nav_settings)
        sidebar_layout.addWidget(self.btn_nav_about)
        sidebar_layout.addSpacing(10)
        app_layout.addWidget(self.sidebar)
        content_container = QWidget()
        content_layout = QVBoxLayout(content_container)
        content_layout.setContentsMargins(15, 10, 15, 15)
        content_layout.setSpacing(10)
        self.top_header_bar = QWidget()
        self.top_header_bar.setFixedHeight(50)
        self.top_header_bar.setObjectName("TopHeaderBar")
        self.top_header_bar.setStyleSheet("background: transparent; border: none;")
        top_header_layout = QHBoxLayout(self.top_header_bar)
        top_header_layout.setContentsMargins(5, 5, 5, 5)
        top_header_layout.setSpacing(10)
        self.page_title_lbl = QLabel(tr("nav_downloads"))
        self.page_title_lbl.setObjectName("PageTitleLabel")
        self.page_title_lbl.setStyleSheet("""
            QLabel#PageTitleLabel {
                font-size: 20px;
                font-weight: bold;
            }
        """)
        top_header_layout.addStretch()
        top_header_layout.addWidget(self.page_title_lbl)
        top_header_layout.addStretch()
        self.btn_network_speed = NetworkSpeedWidget(
            self, settings_provider=self.settings_manager, theme_manager=self.theme_manager
        )
        self.btn_network_speed.clicked.connect(self.show_network_stats_dialog)
        top_header_layout.addWidget(self.btn_network_speed)
        self.btn_dl_progress = DownloadProgressButton(self, theme_manager=self.theme_manager)
        self.btn_dl_progress.setIcon(
            get_colored_icon("assets/icons/download.svg", self.theme_manager.get_theme_color())
        )
        self.btn_dl_progress.setIconSize(QSize(18, 18))
        self.btn_dl_progress.setToolTip(tr("active_downloads_summary"))
        self.btn_dl_progress.clicked.connect(self.show_downloads_popup)
        top_header_layout.addWidget(self.btn_dl_progress)
        self.btn_bell = NotificationBellButton(self)
        self.btn_bell.setIcon(
            get_colored_icon("assets/icons/bell.svg", self.theme_manager.get_theme_color())
        )
        self.btn_bell.setIconSize(QSize(18, 18))
        self.btn_bell.setToolTip(tr("notifications_title"))
        self.btn_bell.clicked.connect(self.show_bell_popup)
        top_header_layout.addWidget(self.btn_bell)
        content_layout.addWidget(self.top_header_bar)
        self.pages_stack = QStackedWidget()
        content_layout.addWidget(self.pages_stack)
        app_layout.addWidget(content_container)
        self.page_search = SearchPage(self)
        self._add_download_dialog = None
        self.page_downloads = DownloadsPage(self)
        self.page_history = HistoryPage(self)
        self.page_settings = SettingsPage(self)
        self.cards_layout = self.page_downloads.cards_layout
        self._queue_save_timer = QTimer(self)
        self._queue_save_timer.setSingleShot(True)
        self._queue_save_timer.setInterval(800)
        self._queue_save_timer.timeout.connect(self._save_incomplete_download_snapshot)
        self._queue_periodic_save_timer = QTimer(self)
        self._queue_periodic_save_timer.setInterval(15000)
        self._queue_periodic_save_timer.timeout.connect(self._save_incomplete_download_snapshot)
        self._queue_periodic_save_timer.start()
        self.download_manager.queue_updated.connect(self._schedule_incomplete_download_save)
        self.download_manager.worker_added.connect(self._schedule_incomplete_download_save)
        self.download_manager.download_started.connect(self._schedule_incomplete_download_save)
        self.download_manager.download_finished.connect(self._schedule_incomplete_download_save)

        # Retain index 0 as a compatibility slot for the old Search navigation
        # target. The actual search workflow now lives in AddDownloadDialog.
        self.page_add_placeholder = QWidget(self.pages_stack)
        self.pages_stack.addWidget(self.page_add_placeholder)  # 0: Add Download dialog
        self.pages_stack.addWidget(self.page_downloads)         # 1: Downloads
        self.pages_stack.addWidget(self.page_history)           # 2: History
        self.pages_stack.addWidget(self.page_settings)           # 3: Settings

        from gui.pages.onboarding_page import OnboardingPage

        self.page_onboarding = OnboardingPage(self)
        self.main_stack.addWidget(self.main_app_widget)
        self.main_stack.addWidget(self.page_onboarding)

        theme_mode = self.settings_manager.get("theme", "auto")
        font_family = self.settings_manager.get("font_family", "System Default")
        font_size = self.settings_manager.get("font_size", 12)
        self.apply_appearance(theme_mode, font_family, font_size)
        self.navigation_controller.change_page(1, animate=False)
        GlobalDownloadProgressController.install(self)

        first_launch = self.settings_manager.get("first_launch", True)
        if first_launch:
            self.main_stack.setCurrentWidget(self.page_onboarding)
        else:
            self.main_stack.setCurrentWidget(self.main_app_widget)

        QTimer.singleShot(200, self.load_incomplete_downloads)

        # Clipboard monitoring for foreground app
        self.last_monitored_url = ""
        clipboard = QApplication.clipboard()
        clipboard.dataChanged.connect(self.system_controller.on_clipboard_changed)

    def _on_tool_setting_changed(self, key, value):
        if key == "yt_dlp_preference":
            BinaryManager.set_preferences(yt_dlp=value)
        elif key == "ffmpeg_preference":
            BinaryManager.set_preferences(ffmpeg=value)

    def _schedule_incomplete_download_save(self, *_args):
        if getattr(self, "is_exiting", False) or not hasattr(self, "_queue_save_timer"):
            return
        self._queue_save_timer.start()

    def _save_incomplete_download_snapshot(self):
        if getattr(self, "is_exiting", False):
            return
        MainWindowShutdownController.save_incomplete_downloads(self)

    def resizeEvent(self, event):
        super().resizeEvent(event)

    def show_network_stats_dialog(self):
        if not hasattr(self, "network_stats_dialog"):
            from gui.components.dialogs import NetworkStatsDialog

            self.network_stats_dialog = NetworkStatsDialog(
                self,
                network_tracker=self.network_tracker,
                theme_manager=self.theme_manager,
            )

        from PySide6.QtCore import QPoint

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

    def open_add_download_dialog(self, initial_url=""):
        """Open the dedicated single/multiple URL workflow in a modal dialog."""
        if self._add_download_dialog is None:
            self._add_download_dialog = AddDownloadDialog(self, self.page_search)

        if self._add_download_dialog.isVisible():
            if initial_url:
                self._add_download_dialog.prepare_for_show(initial_url)
                self._add_download_dialog.submit_initial_url()
            self._add_download_dialog.raise_()
            self._add_download_dialog.activateWindow()
            return None

        self._add_download_dialog.prepare_for_show(initial_url)
        if initial_url:
            self._add_download_dialog.submit_initial_url()
        else:
            self._add_download_dialog.input_page.url_entry.setFocus()
        return self._add_download_dialog.exec()

    def show_about_dialog(self):
        """Show the application information and copyable diagnostics report."""
        dialog = AboutDialog(self, theme_manager=self.theme_manager)
        dialog.exec()

    def _refresh_nav_icons(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowAppearanceController._refresh_nav_icons(self)

    def load_incomplete_downloads(self):
        inc_file = get_data_path(os.path.join("data", "incomplete_downloads.json"))
        if not os.path.exists(inc_file):
            return
        try:
            with open(inc_file, encoding="utf-8") as f:
                incomplete = json.load(f)

            if not isinstance(incomplete, list):
                raise ValueError("Incomplete downloads recovery data must be a list")

            if not incomplete:
                os.remove(inc_file)
                return

            from core.downloads.recovery import should_restore_manual_pause

            self.navigation_controller.change_page(1)

            for item in incomplete:
                url = item.get("url")
                format_code = item.get("format_code")
                save_path = item.get("save_path")
                sub_lang = item.get("sub_lang")
                is_playlist_sub = item.get("is_playlist_sub", False)
                title = item.get("title", "Video")
                media_type = item.get("media_type", "video")
                duration = item.get("duration", "00:00")

                card, _worker = self.download_controller.create_download_card(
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
                    download_options=item.get("download_options"),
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
        """Compatibility delegate to the dedicated main-window controller."""
        return WindowTrayController.restore_window(self)

    def toggle_window_visibility(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return WindowTrayController.toggle_window_visibility(self)

    def on_tray_activated(self, reason):
        """Compatibility delegate to the dedicated main-window controller."""
        return WindowTrayController.on_tray_activated(self, reason)

    def quit_application(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return WindowTrayController.quit_application(self)

    def handle_incoming_url(self, url):
        self.system_controller.handle_incoming_url(url)

    def show_notification(self, title, message, icon=None):
        """إظهار إشعار سطح المكتب للمستخدم عند اكتمال التنزيل (إذا تم تفعيلها)"""
        tray = getattr(self, "tray_icon", None)
        self.notification_manager.add_notification(title, message, tray, icon)
        if hasattr(self, "btn_bell") and self.btn_bell:
            self.btn_bell.set_has_notifications(self.notification_manager.has_unread())

    def _apply_layout_direction(self, is_rtl):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowAppearanceController._apply_layout_direction(self, is_rtl)

    def _refresh_directional_stylesheet(self, is_rtl):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowAppearanceController._refresh_directional_stylesheet(self, is_rtl)

    def apply_appearance(self, theme_name, font_family="System Default", font_size=12):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowAppearanceController.apply_appearance(
            self, theme_name, font_family, font_size
        )

    def update_app_download_rules(self, data):
        """تحديث القواعد والحد الأقصى للتحميلات المتزامنة فوراً عند الضغط على حفظ"""
        c_type = data.get("concurrent_type", "3")
        if c_type == "custom":
            self.download_manager.max_concurrent = data.get("custom_concurrent_value", 3)
        else:
            self.download_manager.max_concurrent = int(c_type)
        self.download_manager.process_queue()
        self.update_active_speed_limits()

    def update_active_speed_limits(self):
        """🧠 إدارة النطاق الترددي التفاعلية من الذاكرة مباشرة دون قراءة القرص"""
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
        is_rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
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
        is_rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        if is_rtl:
            popup_x = btn_pos.x()
        else:
            popup_x = btn_pos.x() - 260 + 32
        popup_y = btn_pos.y() + 5
        self.downloads_popup.move(popup_x, popup_y)
        self.downloads_popup.show()

    def _get_live_active_workers(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._get_live_active_workers(self)

    def _sync_global_progress_timer(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._sync_global_progress_timer(self)

    def _on_global_worker_added(self, worker):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._on_global_worker_added(self, worker)

    def _schedule_global_download_state_refresh(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._schedule_global_download_state_refresh(self)

    def _on_global_worker_state_changed(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._on_global_worker_state_changed(self)

    def _on_global_download_activity_changed(self, _worker=None):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._on_global_download_activity_changed(self, _worker)

    def _flush_global_download_state(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._flush_global_download_state(self)

    def _on_network_status_changed(self, _is_connected):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController._on_network_status_changed(self, _is_connected)

    def update_global_progress_ui(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return GlobalDownloadProgressController.update_global_progress_ui(self)

    def retranslate_app(self):
        from utils.locales import resolve_lang, set_current_language, tr

        lang = self.settings_manager.get("language", "system")
        set_current_language(lang)

        actual_lang = resolve_lang(lang)
        is_rtl = actual_lang == "ar"
        self._apply_layout_direction(is_rtl)
        # Refresh QSS too: its sidebar text alignment and border side depend on RTL/LTR.
        self._refresh_directional_stylesheet(is_rtl)

        self.btn_nav_home.setText(tr("add_new_download"))
        self.btn_nav_downloads.setText(tr("nav_downloads"))
        self.btn_nav_history.setText(tr("nav_history"))
        self.btn_nav_settings.setText(tr("nav_settings"))
        if hasattr(self, "btn_nav_about"):
            self.btn_nav_about.setText(tr("nav_about"))

        self.btn_nav_home.setToolTip(tr("add_new_download"))
        self.btn_nav_downloads.setToolTip(tr("nav_downloads"))
        self.btn_nav_history.setToolTip(tr("nav_history"))
        self.btn_nav_settings.setToolTip(tr("nav_settings"))
        if hasattr(self, "btn_nav_about"):
            self.btn_nav_about.setToolTip(tr("nav_about"))

        WindowTrayController.retranslate(self)

        pages = [
            getattr(self, "page_search", None),
            getattr(self, "page_downloads", None),
            getattr(self, "page_history", None),
            getattr(self, "page_settings", None),
            getattr(self, "page_onboarding", None),
            getattr(self, "_add_download_dialog", None),
        ]
        for page in pages:
            if page:
                if not hasattr(page, "retranslate_ui"):
                    logger.warning(f"{page.__class__.__name__} is missing retranslate_ui method!")
                else:
                    page.retranslate_ui()

    def finish_onboarding(self):
        self.retranslate_app()
        self.main_stack.setCurrentWidget(self.main_app_widget)

    def _has_pending_downloads(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowShutdownController._has_pending_downloads(self)

    def _confirm_exit_with_downloads(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowShutdownController._confirm_exit_with_downloads(self)

    def closeEvent(self, event):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowShutdownController.closeEvent(self, event)

    def _begin_graceful_shutdown(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowShutdownController._begin_graceful_shutdown(self)

    def _poll_graceful_shutdown(self):
        """Compatibility delegate to the dedicated main-window controller."""
        return MainWindowShutdownController._poll_graceful_shutdown(self)
