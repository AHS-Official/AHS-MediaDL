"""Main Adw.Application class coordinating settings, notifications, theme, RTL/LTR, and window."""

from __future__ import annotations

import os
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import __app_id__, __app_name__, __version__
from .clipboard import ClipboardWatcher
from .config import ConfigManager
from .downloader import DownloadManager
from .history import HistoryStore
from .i18n import Translator
from .models import DownloadItem, DownloadStatus
from .ui.preferences import PreferencesDialog
from .ui.window import MainWindow


class AhsMediaDlApp(Adw.Application):
    """Top-level Libadwaita application."""

    def __init__(self) -> None:
        super().__init__(
            application_id=__app_id__,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self._config = ConfigManager()
        self._history = HistoryStore()
        self._translator = Translator(self._config.settings.language)
        self._clipboard_watcher = ClipboardWatcher(on_detected=self._on_clipboard_detected)
        self._clipboard_watcher.enabled = self._config.settings.clipboard_monitoring
        self._manager = DownloadManager(
            get_settings=lambda: self._config.settings,
            history=self._history,
            on_item_updated=self._on_item_updated,
            on_item_finished=self._on_item_finished,
            on_queue_changed=self._on_queue_changed,
        )
        self._window: MainWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self._register_actions()
        self._load_css()
        self._register_icons()
        self._apply_theme(self._config.settings.theme)
        self._apply_direction(self._config.settings.language)

    def do_activate(self) -> None:
        if self._window is None:
            self._create_window()
        assert self._window is not None
        self._window.present()

    def do_shutdown(self) -> None:
        self._manager.shutdown()
        Adw.Application.do_shutdown(self)

    def _create_window(self) -> None:
        self._window = MainWindow(
            app=self,
            config=self._config,
            history=self._history,
            manager=self._manager,
            translator=self._translator,
            clipboard_watcher=self._clipboard_watcher,
            on_open_preferences=self.open_preferences,
            on_open_about=self.open_about,
            on_open_path=self._open_file,
            on_open_folder=self._open_folder,
        )

    def _register_actions(self) -> None:
        actions = [
            ("preferences", lambda *_: self.open_preferences()),
            ("open-downloads-dir", lambda *_: self._open_folder(self._config.settings.download_dir, is_dir=True)),
            ("clear-completed", lambda *_: self._manager.clear_completed()),
            ("about", lambda *_: self.open_about()),
            ("quit", lambda *_: self.quit()),
        ]
        for name, cb in actions:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", cb)
            self.add_action(action)

        self.set_accels_for_action("app.preferences", ["<Primary>comma"])
        self.set_accels_for_action("app.quit", ["<Primary>q"])

    def _load_css(self) -> None:
        css_path = Path(__file__).resolve().parent / "ui" / "style.css"
        if not css_path.exists():
            return
        provider = Gtk.CssProvider()
        provider.load_from_path(str(css_path))
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

    def _register_icons(self) -> None:
        display = Gdk.Display.get_default()
        if not display:
            return
        project_icons = Path(__file__).resolve().parents[2] / "data" / "icons"
        if project_icons.exists():
            theme = Gtk.IconTheme.get_for_display(display)
            theme.add_search_path(str(project_icons))

    def _apply_theme(self, theme: str) -> None:
        style_mgr = Adw.StyleManager.get_default()
        if theme == "light":
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        elif theme == "dark":
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            style_mgr.set_color_scheme(Adw.ColorScheme.DEFAULT)

    def _apply_direction(self, language: str) -> None:
        direction = Gtk.TextDirection.RTL if language == "ar" else Gtk.TextDirection.LTR
        Gtk.Widget.set_default_direction(direction)

    def open_preferences(self) -> None:
        if not self._window:
            return
        dlg = PreferencesDialog(
            config=self._config,
            translator=self._translator,
            parent_window=self._window,
            on_settings_changed=self._on_settings_changed,
            on_language_changed=self._on_language_changed,
            on_theme_changed=self._apply_theme,
        )
        dlg.present(self._window)

    def open_about(self) -> None:
        if not self._window:
            return
        about = Adw.AboutDialog(
            application_name=__app_name__,
            application_icon=__app_id__,
            version=__version__,
            developer_name="AHS",
            comments=self._translator("about_comments"),
            website="https://github.com/yt-dlp/yt-dlp",
        )
        about.present(self._window)

    def _on_settings_changed(self) -> None:
        self._clipboard_watcher.enabled = self._config.settings.clipboard_monitoring
        if self._window:
            self._window.refresh_preset_labels()

    def _on_language_changed(self, lang: str) -> None:
        self._translator.set_language(lang)
        self._apply_direction(lang)
        if self._window is not None:
            old_win = self._window
            self._create_window()
            assert self._window is not None
            self._window.present()
            old_win.destroy()

    def _on_clipboard_detected(self, url: str) -> None:
        if self._window:
            GLib.idle_add(self._window.show_clipboard_banner, url)

    def _on_item_updated(self, item: DownloadItem) -> None:
        if self._window:
            GLib.idle_add(self._window.update_item_row, item)

    def _on_queue_changed(self) -> None:
        if self._window:
            GLib.idle_add(self._window.rebuild_queue)

    def _on_item_finished(self, item: DownloadItem) -> None:
        def ui_handle() -> bool:
            if self._window:
                self._window.refresh_history()
                if item.status == DownloadStatus.COMPLETED:
                    self._window.show_toast(self._translator("toast_completed", title=item.title))
                elif item.status == DownloadStatus.FAILED:
                    self._window.show_toast(self._translator("toast_failed", title=item.title))

            if self._config.settings.desktop_notifications and item.status in (
                DownloadStatus.COMPLETED,
                DownloadStatus.FAILED,
            ):
                notif = Gio.Notification.new(
                    self._translator(
                        "notif_done_title" if item.status == DownloadStatus.COMPLETED else "notif_fail_title"
                    )
                )
                notif.set_body(item.title)
                self.send_notification(f"dl-{item.id}", notif)
            return False

        GLib.idle_add(ui_handle)

    def _open_file(self, path: str) -> None:
        if not path or not os.path.exists(path):
            if self._window:
                self._window.show_toast(self._translator("toast_file_missing"))
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(path))
        launcher.launch(self._window, None, None)

    def _open_folder(self, path: str, is_dir: bool = False) -> None:
        target = path if is_dir else os.path.dirname(path)
        if not target:
            target = self._config.settings.download_dir
        os.makedirs(target, exist_ok=True)
        gfile = Gio.File.new_for_path(path if (not is_dir and os.path.exists(path)) else target)
        launcher = Gtk.FileLauncher.new(gfile)
        if not is_dir and os.path.exists(path):
            launcher.open_containing_folder(self._window, None, None)
        else:
            launcher.launch(self._window, None, None)
