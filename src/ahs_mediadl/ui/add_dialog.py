"""Add-download dialog assembled from focused workflow mixins."""
from .i18n import _, is_rtl

from gi.repository import Gtk, Adw
import threading
from ..services.multi_url_service import MultiURLScanService
from .add_dialog_input import AddDialogInputMixin
from .add_dialog_multi import AddDialogMultiMixin
from .add_dialog_scan import AddDialogScanMixin
from .add_dialog_results import AddDialogResultsMixin


class AddDialog(Adw.Window, AddDialogInputMixin, AddDialogMultiMixin, AddDialogScanMixin, AddDialogResultsMixin):
    """Dialog shell; input, multi-URL, scan, and result behavior are separate."""

    def __init__(self, main_window, on_add, scan_service, *, initial_url=""):
        super().__init__(transient_for=main_window, modal=True)
        self.main_window = main_window
        self.initial_url = str(initial_url or "")
        self._redownload_failure_recorded = False
        self.input_mode = "single"
        self.download_mode = "scan"
        self.on_add = on_add
        self.scan_service = scan_service
        self.set_title(_('تحميل جديد'))
        self.set_default_size(600, 560)
        self._closed = False
        self.formats = []
        self.video_format_choices = []
        self.audio_format_choices = []
        self._result_directory_user_modified = False
        self.fetched_data = None
        self.selected_subtitles = set()
        self._subtitle_rows = []
        self.playlist_entries = []
        self.selected_playlist_ids = set()
        self.playlist_rows = {}
        self._playlist_quick_options = None
        self.multi_scan_service = MultiURLScanService(scan_service, max_parallel_platforms=3)
        self._multi_cancel_event = threading.Event()
        self._multi_generation = 0
        self.multi_results = []
        self.multi_rows = {}
        self.multi_selected_ids = set()
        self.multi_selected_subtitles = set()
        self._multi_subtitle_rows = []
        self._multi_subtitle_row_map = {}
        self._multi_quality_sync = False
        self._multi_platform_filter = _('كل المنصات')
        self.connect("close-request", self._on_close)

        self._build()
        if initial_url:
            self.url_entry.set_text(str(initial_url))
        self._update_action_button()

    def _on_close(self, *_):
        self._closed = True
        self._multi_cancel_event.set()
        self._multi_generation += 1
        return False

    def _get_download_dir(self):
        return self.main_window.download_dir

    def _build(self):
        tb = Adw.ToolbarView()

        self.header = Adw.HeaderBar()
        tb.add_top_bar(self.header)

        self.cancel_btn = Gtk.Button(label=_('إلغاء'))
        self.cancel_btn.connect("clicked", lambda *_: self.close())

        self.back_btn = Gtk.Button()
        self.back_btn.set_icon_name(
            "go-next-symbolic" if is_rtl() else "go-previous-symbolic"
        )
        self.back_btn.set_tooltip_text(_('رجوع'))
        self.back_btn.connect("clicked", self._on_back)

        self.header.set_title_widget(
            Adw.WindowTitle(title=_('تحميل جديد'), subtitle="")
        )
        self.header.pack_start(self.cancel_btn)

        self.main_stack = Gtk.Stack()
        self.main_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        tb.set_content(self.main_stack)

        self._build_input_page()
        self._build_loading_page()
        self._build_results_page()
        self._build_multi_results_page()

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(tb)
        self.set_content(self.toast_overlay)
        self.main_stack.set_visible_child_name("input")
