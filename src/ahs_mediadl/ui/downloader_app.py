"""GTK application lifecycle for AHS-MediaDL."""
from .i18n import _, set_language, is_rtl

from gi.repository import Gtk, Adw
from ..constants import APP_ID
from ..storage.json_store import load_config, get_storage_load_errors
from ..storage.migrations import StorageSchemaError



class DownloaderApp(Adw.Application):
    """Owns application activation and the main-window lifecycle."""

    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.connect("activate", self.on_activate)
        self._storage_startup_warnings = []
        try:
            self.config = load_config()
        except StorageSchemaError:
            # Continue with defaults, but the store blocks writes so the original
            # unsupported file is not silently replaced.
            self.config = {}
        set_language(self.config.get("language", "ar"))
        Gtk.Widget.set_default_direction(
            Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        )
        for store_name, error in get_storage_load_errors():
            if store_name == "configuration":
                self._storage_startup_warnings.append(
                    _('تعذرت قراءة ملف الإعدادات؛ سيُستخدم الوضع الافتراضي مع الاحتفاظ بالملف الأصلي')
                )
        self.win = None

    def on_activate(self, app):
        if self.win and self.win.get_visible():
            self.win.present()
            return
        # Import after selecting the language: some presentation metadata is
        # translated when its module is imported.
        from .main_window import MainWindow

        self.win = MainWindow(app, self.config)
        self.win.present()
        for warning in self._storage_startup_warnings:
            self.win._toast(warning)
        self._storage_startup_warnings.clear()
