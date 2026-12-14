"""Main application window assembled from focused behavior mixins."""
from .i18n import _, align_label, is_rtl

from gi.repository import Gtk, Adw, GLib, Gio, Pango
from ..constants import DEFAULT_DIR
from ..core.download_collections import DownloadHistory, DownloadSession
from ..services.queue_persistence import QueuePersistence
from ..services.runtime import create_download_runtime
from ..services.tool_installer import ToolInstaller
from ..storage.queue_store import QueueStore
from ..ui.sidebar import MainSidebar, SIDEBAR_WIDTH
from ..ui.theme import install_application_css
from ..ui.settings import normalize_settings
from ..ui.queue_event_bridge import QueueEventBridge
from .downloads_view import DownloadsViewMixin
from .queue_actions import QueueActionsMixin
from .tools_view import ToolsViewMixin
from .settings_view import SettingsViewMixin
from .about_view import AboutViewMixin


class MainWindow(Adw.ApplicationWindow, DownloadsViewMixin, QueueActionsMixin, ToolsViewMixin, SettingsViewMixin, AboutViewMixin):
    """Main window shell; behavior is divided among dedicated mixins."""

    def __init__(self, app, config):
        super().__init__(application=app)
        self.config = normalize_settings(config)
        if app is not None:
            app.config = self.config
        self.download_dir = self.config.get("download_dir", DEFAULT_DIR)
        self.history_selection_mode = False
        self.selected_history_ids = set()
        self._updating_history_selection = False
        self._search_active = False
        self.search_query = ""
        # The current session and the persistent completed archive are separate
        # collections. QueueStore is responsible only for recoverable work.
        self.session = DownloadSession()
        self.history = DownloadHistory()
        self.items = self.session.items  # Legacy UI compatibility during this phase.
        self.history_items = self.history.items
        self._history_save_warning_shown = False
        self._history_excluded_ids = set()
        self.current_page = "downloads"
        self.row_widgets = {}
        self.history_row_widgets = {}
        self.expanded_item_id = None
        self.thumbnail_cache = {}
        self.thumbnail_loading = set()
        self.thumbnail_failed = set()
        self.current_filter = "all"
        self._setting_filter = False
        concurrency = self.config.get("max_concurrent_downloads", 3)
        if isinstance(concurrency, bool) or not isinstance(concurrency, int) or not 1 <= concurrency <= 10:
            concurrency = 3
        self._queue_event_bridge = QueueEventBridge(GLib.idle_add, self._apply_queue_event)
        self.runtime = create_download_runtime(
            max_concurrent=concurrency,
            on_event=self._queue_event_bridge,
            yt_dlp_preference=self.config.get("yt_dlp_preference", "auto"),
            ffmpeg_preference=self.config.get("ffmpeg_preference", "auto"),
        )
        self.tool_installer = ToolInstaller(self.runtime.tools_manager)
        self._tool_operation_busy = False
        self._tool_pending_artifacts = {}
        self._tool_update_results = {}
        self._tool_status_labels = {}
        self._tool_progress_bars = {}
        self._tool_install_buttons = {}
        self._tool_preference_rows = {}
        self.queue_store = QueueStore()
        self.queue_persistence = QueuePersistence(self.runtime.queue, self.queue_store)
        self._allow_close = False
        self._close_dialog_open = False
        self.set_title("AHS MediaDL")
        self.set_default_size(1000, 660)
        self.set_size_request(760, 500)
        self.connect("close-request", self._on_close_request)
        self._build()
        self._load_history()
        GLib.timeout_add_seconds(8, self._start_startup_tool_update_check)

    def _update_main_page_title(self, page: str) -> None:
        """Show the active page name in the main content header bar."""
        titles = {
            "downloads": _('التنزيلات'),
            "history": _('سجل التنزيلات'),
            "settings": _('الإعدادات'),
            "about": _('حول التطبيق'),
        }
        self.page_title_label.set_text(titles.get(page, "AHS MediaDL"))

    def _build(self):
        install_application_css()

        # The window uses two aligned GNOME-style toolbar regions:
        # the sidebar header owns app identity/search/menu, while the main
        # header owns the title of the currently selected page.
        direction = Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR

        for name, callback in [
            ("clear_failed", self._on_clear_failed),
            ("open_folder", lambda *_: self._open_download_folder()),
            ("settings", self._on_settings),
            ("about", self._on_about),
            ("exit", self._on_exit_requested),
            ("add", self._on_add_clicked),
            ("search", self._toggle_search),
        ]:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)

        application = self.get_application()
        if application is not None:
            application.set_accels_for_action("win.add", ["<Control>n"])
            application.set_accels_for_action("win.search", ["<Control>f"])

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        shell.set_direction(direction)
        shell.set_hexpand(True)
        shell.set_vexpand(True)
        self.toast_overlay.set_child(shell)

        # Sidebar column: its toolbar and navigation share one width and one
        # background, so the sidebar visibly continues to the top of the window.
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_toolbar.set_size_request(SIDEBAR_WIDTH, -1)
        sidebar_toolbar.set_hexpand(False)
        sidebar_toolbar.set_vexpand(True)

        sidebar_header = Adw.HeaderBar()
        sidebar_header.set_direction(direction)
        sidebar_header.set_centering_policy(Adw.CenteringPolicy.STRICT)
        sidebar_header.set_show_start_title_buttons(False)
        sidebar_header.set_show_end_title_buttons(False)
        sidebar_header.add_css_class("ahs-sidebar-header")
        sidebar_header.add_css_class(
            "ahs-sidebar-header-rtl" if is_rtl() else "ahs-sidebar-header-ltr"
        )
        self.sidebar_header = sidebar_header

        self.search_button = Gtk.Button()
        self.search_button.set_icon_name("system-search-symbolic")
        self.search_button.add_css_class("flat")
        self.search_button.set_tooltip_text(_('بحث في التنزيلات (Ctrl+F)'))
        self.search_button.connect("clicked", self._toggle_search)
        sidebar_header.pack_start(self.search_button)

        self.app_title = Gtk.Label(label="AHS MediaDL")
        self.app_title.add_css_class("title-4")
        self.app_title.set_ellipsize(Pango.EllipsizeMode.END)
        sidebar_header.set_title_widget(self.app_title)

        menu = Gio.Menu()
        menu.append(_('مسح التحميلات الفاشلة'), "win.clear_failed")
        menu.append(_('فتح مجلد التنزيلات'), "win.open_folder")
        menu.append(_('خروج'), "win.exit")
        self.app_menu_button = Gtk.MenuButton()
        self.app_menu_button.set_icon_name("open-menu-symbolic")
        self.app_menu_button.add_css_class("flat")
        self.app_menu_button.set_tooltip_text(_('قائمة التطبيق'))
        self.app_menu_button.set_menu_model(menu)
        sidebar_header.pack_end(self.app_menu_button)

        sidebar_toolbar.add_top_bar(sidebar_header)
        self.sidebar = MainSidebar(
            self._switch_main_page,
            self._on_add_clicked,
            self._on_settings,
            self._on_about,
        )
        self.sidebar.set_vexpand(True)
        sidebar_toolbar.set_content(self.sidebar)
        shell.append(sidebar_toolbar)

        # Main content has its own HeaderBar. Its title always follows the
        # selected page; native window controls stay here, at the outer edge.
        self.content_toolbar = Adw.ToolbarView()
        self.content_toolbar.set_hexpand(True)
        self.content_toolbar.set_vexpand(True)
        content_header = Adw.HeaderBar()
        content_header.set_direction(direction)
        content_header.set_centering_policy(Adw.CenteringPolicy.STRICT)
        content_header.add_css_class("ahs-content-header")
        self.page_title_label = Gtk.Label(label=_('التنزيلات'))
        self.page_title_label.add_css_class("title-4")
        self.page_title_label.set_ellipsize(Pango.EllipsizeMode.END)
        content_header.set_title_widget(self.page_title_label)
        self.content_toolbar.add_top_bar(content_header)
        shell.append(self.content_toolbar)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        content.set_direction(direction)
        content.add_css_class("ahs-main-content")
        content.set_hexpand(True)
        content.set_vexpand(True)
        self.content_toolbar.set_content(content)

        self.search_revealer = Gtk.Revealer()
        self.search_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(_('ابحث في عناوين التنزيلات...'))
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_entry.connect("stop-search", self._close_search)
        self.search_revealer.set_child(self.search_entry)
        self.search_revealer.set_margin_start(16)
        self.search_revealer.set_margin_end(16)
        self.search_revealer.set_margin_top(8)
        self.search_revealer.set_margin_bottom(6)
        content.append(self.search_revealer)

        self.main_page_stack = Gtk.Stack()
        self.main_page_stack.set_direction(direction)
        self.main_page_stack.set_vexpand(True)
        self.main_page_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        content.append(self.main_page_stack)

        # Downloads page: the four existing filters and queue controls remain
        # together, while completed items stay visible for this session.
        downloads_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        downloads_page.set_direction(direction)
        self.main_page_stack.add_named(downloads_page, "downloads")

        filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        filter_box.set_direction(direction)
        filter_box.set_halign(Gtk.Align.START)
        filter_box.set_margin_start(16)
        filter_box.set_margin_end(16)
        filter_box.set_margin_top(10)
        filter_box.set_margin_bottom(8)
        filter_box.add_css_class("linked")

        self.filter_buttons = {}
        self.filter_base_labels = {
            "all": _('الكل'),
            "downloading": _('جارية'),
            "completed": _('مكتملة'),
            "failed": _('فاشلة'),
        }
        self._setting_filter = True
        try:
            for key, label in self.filter_base_labels.items():
                button = Gtk.ToggleButton(label=label)
                button.connect("toggled", self._on_filter_toggled, key)
                if key == "all":
                    button.set_active(True)
                filter_box.append(button)
                self.filter_buttons[key] = button
        finally:
            self._setting_filter = False
        downloads_page.append(filter_box)

        queue_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        queue_controls.set_direction(direction)
        queue_controls.set_halign(Gtk.Align.START)
        queue_controls.set_margin_start(16)
        queue_controls.set_margin_end(16)
        queue_controls.set_margin_bottom(8)
        queue_controls.set_visible(False)
        self.queue_controls = queue_controls

        self.pause_resume_all_button = self._make_labeled_button(
            "media-playback-pause-symbolic", _('إيقاف الكل')
        )
        self.pause_resume_all_button.set_tooltip_text(_('إيقاف كل التحميلات مؤقتًا'))
        self.pause_resume_all_button.connect("clicked", self._on_toggle_pause_resume_all)
        queue_controls.append(self.pause_resume_all_button)

        self.cancel_all_button = self._make_labeled_button(
            "process-stop-symbolic", _('إلغاء الكل')
        )
        self.cancel_all_button.set_tooltip_text(_('إلغاء كل التحميلات والمهام المنتظرة'))
        self.cancel_all_button.connect("clicked", self._on_cancel_all)
        queue_controls.append(self.cancel_all_button)

        self.clear_queue_button = self._make_labeled_button(
            "edit-clear-all-symbolic", _('مسح المنتظر')
        )
        self.clear_queue_button.set_tooltip_text(_('إزالة المهام المنتظرة فقط من القائمة'))
        self.clear_queue_button.connect("clicked", self._on_clear_queue)
        queue_controls.append(self.clear_queue_button)
        downloads_page.append(queue_controls)

        self.stack = Gtk.Stack()
        self.stack.set_direction(direction)
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        downloads_page.append(self.stack)

        downloads_scroll = Gtk.ScrolledWindow()
        downloads_scroll.set_direction(direction)
        downloads_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        downloads_scroll.add_css_class("ahs-list-scroll")
        self.list_box = Gtk.ListBox()
        self.list_box.set_direction(direction)
        self.list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        for side in ("top", "bottom", "start", "end"):
            getattr(self.list_box, f"set_margin_{side}")(12)
        downloads_scroll.set_child(self.list_box)
        self.stack.add_named(downloads_scroll, "list")

        downloads_empty = Adw.StatusPage()
        downloads_empty.set_direction(direction)
        downloads_empty.set_icon_name("folder-download-symbolic")
        downloads_empty.set_title(_('لا توجد تنزيلات في هذه الجلسة'))
        downloads_empty.set_description(_('اضغط على زر «إضافة تحميل» في القائمة الجانبية لإضافة تحميل جديد'))
        self.downloads_empty_page = downloads_empty
        self.stack.add_named(downloads_empty, "empty")
        self.stack.set_visible_child_name("empty")

        # History is a separate page backed only by DownloadHistory. It does
        # not reuse the current-session list or its status filters.
        history_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        history_page.set_direction(direction)
        self.main_page_stack.add_named(history_page, "history")

        history_toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        history_toolbar.set_direction(direction)
        history_toolbar.set_halign(Gtk.Align.START)
        history_toolbar.set_margin_start(16)
        history_toolbar.set_margin_end(16)
        history_toolbar.set_margin_top(16)
        history_toolbar.set_margin_bottom(8)
        self.history_controls = history_toolbar

        self.history_manage_button = Gtk.Button(label=_('تحديد'))
        self.history_manage_button.connect("clicked", self._toggle_history_selection_mode)
        history_toolbar.append(self.history_manage_button)
        self.history_select_all_button = Gtk.Button(label=_('تحديد الكل'))
        self.history_select_all_button.connect("clicked", self._select_all_history)
        history_toolbar.append(self.history_select_all_button)
        self.history_delete_selected_button = Gtk.Button(label=_('حذف المحدد'))
        self.history_delete_selected_button.add_css_class("destructive-action")
        self.history_delete_selected_button.connect("clicked", self._delete_selected_history)
        history_toolbar.append(self.history_delete_selected_button)
        self.history_cancel_selection_button = Gtk.Button(label=_('إلغاء التحديد'))
        self.history_cancel_selection_button.connect("clicked", self._cancel_history_selection)
        history_toolbar.append(self.history_cancel_selection_button)
        self.history_clear_all_button = Gtk.Button(label=_('مسح السجل'))
        self.history_clear_all_button.add_css_class("destructive-action")
        self.history_clear_all_button.connect("clicked", self._clear_all_history)
        history_toolbar.append(self.history_clear_all_button)

        history_page.append(history_toolbar)

        self.history_stack = Gtk.Stack()
        self.history_stack.set_direction(direction)
        self.history_stack.set_vexpand(True)
        self.history_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        history_page.append(self.history_stack)

        history_scroll = Gtk.ScrolledWindow()
        history_scroll.set_direction(direction)
        history_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        history_scroll.add_css_class("ahs-list-scroll")
        self.history_list_box = Gtk.ListBox()
        self.history_list_box.set_direction(direction)
        self.history_list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.history_list_box.add_css_class("boxed-list")
        for side in ("top", "bottom", "start", "end"):
            getattr(self.history_list_box, f"set_margin_{side}")(12)
        history_scroll.set_child(self.history_list_box)
        self.history_stack.add_named(history_scroll, "list")

        history_empty = Adw.StatusPage()
        history_empty.set_direction(direction)
        history_empty.set_icon_name("document-open-recent-symbolic")
        history_empty.set_title(_('السجل فارغ'))
        history_empty.set_description(_('ستظهر هنا التنزيلات بعد اكتمالها بنجاح'))
        self.history_empty_page = history_empty
        self.history_stack.add_named(history_empty, "empty")
        self.history_stack.set_visible_child_name("empty")

        self.main_page_stack.set_visible_child_name("downloads")
        self._update_filter_counts()
        self._update_bulk_controls()
        self._update_history_controls()
