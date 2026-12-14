"""Main Libadwaita application window for AHS-MediaDL."""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Callable, Dict, List

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from ..clipboard import ClipboardWatcher
from ..config import ConfigManager
from ..downloader import (
    DownloadManager,
    check_dependencies,
    is_valid_url,
    is_video_in_playlist_url,
    probe_media_info,
    strip_playlist_from_url,
)
from ..history import HistoryStore
from ..i18n import Translator
from ..models import (
    DownloadItem,
    DownloadOptions,
    MediaInfo,
    PlaylistEntry,
    PresetType,
)
from .download_row import DownloadRow
from .format_dialog import FormatDialog
from .history_view import HistoryView
from .playlist_dialog import PRESET_CHOICES, PlaylistDialog, preset_labels


class MainWindow(Adw.ApplicationWindow):
    """Primary window featuring quick add, queue management, smart clipboard banner, and history."""

    def __init__(
        self,
        app: Adw.Application,
        config: ConfigManager,
        history: HistoryStore,
        manager: DownloadManager,
        translator: Translator,
        clipboard_watcher: ClipboardWatcher,
        on_open_preferences: Callable[[], None],
        on_open_about: Callable[[], None],
        on_open_path: Callable[[str], None],
        on_open_folder: Callable[[str], None],
    ) -> None:
        super().__init__(application=app, title=translator("app_name"))
        self._config = config
        self._history = history
        self._manager = manager
        self._t = translator
        self._clipboard = clipboard_watcher
        self._on_open_preferences = on_open_preferences
        self._on_open_about = on_open_about
        self._on_open_path = on_open_path
        self._on_open_folder = on_open_folder

        self._rows: Dict[str, DownloadRow] = {}
        self._detected_clip_url: str = ""
        self._probing = False
        self._clip_timer_id: int = 0

        self.set_default_size(900, 660)
        self.set_size_request(560, 480)

        self._build_ui()
        self.rebuild_queue()

        # Check clipboard gently on focus and every 1.5s while active
        self.connect("notify::is-active", lambda *_: self._poll_clipboard() if self.is_active() else None)
        self._clip_timer_id = GLib.timeout_add(1500, self._on_clipboard_tick)
        self.connect("close-request", self._on_close_request)

    def _on_close_request(self, *_: object) -> bool:
        if self._clip_timer_id:
            GLib.source_remove(self._clip_timer_id)
            self._clip_timer_id = 0
        return False

    def _build_ui(self) -> None:
        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self._toast_overlay.set_child(toolbar_view)

        # HeaderBar + ViewSwitcher
        header = Adw.HeaderBar()
        toolbar_view.add_top_bar(header)

        self._view_stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=self._view_stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        # Menu button
        menu = Gio.Menu()
        menu.append(self._t("menu_preferences"), "app.preferences")
        menu.append(self._t("menu_open_folder"), "app.open-downloads-dir")
        menu.append(self._t("menu_clear_completed"), "app.clear-completed")
        menu_sec = Gio.Menu()
        menu_sec.append(self._t("menu_about"), "app.about")
        menu_sec.append(self._t("menu_quit"), "app.quit")
        menu.append_section(None, menu_sec)

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        header.pack_end(menu_btn)

        prefs_quick_btn = Gtk.Button.new_from_icon_name("emblem-system-symbolic")
        prefs_quick_btn.set_tooltip_text(self._t("menu_preferences"))
        prefs_quick_btn.connect("clicked", lambda *_: self._on_open_preferences())
        header.pack_end(prefs_quick_btn)

        # Root vertical box containing banners + ViewStack
        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        toolbar_view.set_content(root_box)

        # Missing binary dependency banner
        missing = check_dependencies()
        if missing:
            dep_banner = Adw.Banner(title=f"{self._t('missing_deps_banner')} {', '.join(missing)}")
            dep_banner.set_revealed(True)
            root_box.append(dep_banner)

        # Smart quiet clipboard detection banner
        self._clip_revealer = Gtk.Revealer()
        self._clip_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        root_box.append(self._clip_revealer)

        clip_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        clip_box.add_css_class("clipboard-banner-box")
        self._clip_revealer.set_child(clip_box)

        clip_icon = Gtk.Image.new_from_icon_name("edit-paste-symbolic")
        clip_box.append(clip_icon)

        clip_text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        clip_text_box.set_hexpand(True)
        clip_box.append(clip_text_box)

        clip_title = Gtk.Label(label=self._t("clipboard_banner_title"), xalign=0)
        clip_title.add_css_class("caption")
        clip_title.add_css_class("heading")
        clip_text_box.append(clip_title)

        self._clip_url_lbl = Gtk.Label(xalign=0)
        self._clip_url_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self._clip_url_lbl.add_css_class("caption")
        self._clip_url_lbl.add_css_class("dim-label")
        clip_text_box.append(self._clip_url_lbl)

        clip_use_btn = Gtk.Button(label=self._t("clipboard_banner_use"))
        clip_use_btn.connect("clicked", self._on_clip_fill)
        clip_box.append(clip_use_btn)

        clip_dl_btn = Gtk.Button(label=self._t("clipboard_banner_download"))
        clip_dl_btn.add_css_class("suggested-action")
        clip_dl_btn.connect("clicked", self._on_clip_download)
        clip_box.append(clip_dl_btn)

        clip_dismiss_btn = Gtk.Button.new_from_icon_name("window-close-symbolic")
        clip_dismiss_btn.set_tooltip_text(self._t("clipboard_banner_dismiss"))
        clip_dismiss_btn.add_css_class("flat")
        clip_dismiss_btn.connect("clicked", self._on_clip_dismiss)
        clip_box.append(clip_dismiss_btn)

        root_box.append(self._view_stack)
        self._view_stack.set_vexpand(True)

        # Tab 1: Downloads
        downloads_page = self._build_downloads_tab()
        self._view_stack.add_titled_with_icon(
            downloads_page,
            "downloads",
            self._t("tab_downloads"),
            "folder-download-symbolic",
        )

        # Tab 2: History
        self._history_view = HistoryView(
            history=self._history,
            translator=self._t,
            on_redownload=self._on_redownload_from_history,
            on_open_file=self._on_open_path,
            on_open_folder=self._on_open_folder,
        )
        self._view_stack.add_titled_with_icon(
            self._history_view,
            "history",
            self._t("tab_history"),
            "document-open-recent-symbolic",
        )

    def _build_downloads_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(14)
        box.set_margin_bottom(14)
        box.set_margin_start(16)
        box.set_margin_end(16)

        # Input Card
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("card-panel")
        box.append(card)

        url_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        card.append(url_row)

        self._url_entry = Gtk.Entry(placeholder_text=self._t("url_placeholder"))
        self._url_entry.set_hexpand(True)
        self._url_entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "edit-clear-symbolic")
        self._url_entry.connect(
            "icon-press",
            lambda entry, pos: entry.set_text("") if pos == Gtk.EntryIconPosition.SECONDARY else None,
        )
        self._url_entry.connect("activate", lambda *_: self._on_quick_download())
        url_row.append(self._url_entry)

        paste_btn = Gtk.Button(label=self._t("btn_paste"))
        paste_btn.set_icon_name("edit-paste-symbolic")
        paste_btn.connect("clicked", self._on_paste_clicked)
        url_row.append(paste_btn)

        self._inspect_btn = Gtk.Button()
        inspect_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._inspect_spinner = Gtk.Spinner()
        self._inspect_spinner.set_visible(False)
        inspect_box.append(self._inspect_spinner)
        inspect_box.append(Gtk.Label(label=self._t("btn_inspect")))
        self._inspect_btn.set_child(inspect_box)
        self._inspect_btn.connect("clicked", lambda *_: self._on_inspect_clicked())
        url_row.append(self._inspect_btn)

        self._dl_btn = Gtk.Button(label=self._t("btn_download"))
        self._dl_btn.add_css_class("suggested-action")
        self._dl_btn.connect("clicked", lambda *_: self._on_quick_download())
        url_row.append(self._dl_btn)

        # Quick Preset & Options Row
        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.append(opts_row)

        preset_lbl = Gtk.Label(label=self._t("preset_label"))
        preset_lbl.add_css_class("dim-label")
        opts_row.append(preset_lbl)

        settings = self._config.settings
        self._preset_dd = Gtk.DropDown(model=Gtk.StringList.new(preset_labels(self._t, settings)))
        p_idx = next(
            (i for i, (p, _) in enumerate(PRESET_CHOICES) if p.value == settings.default_preset),
            0,
        )
        self._preset_dd.set_selected(p_idx)
        self._preset_dd.set_hexpand(True)
        opts_row.append(self._preset_dd)

        self._subs_chk = Gtk.CheckButton(label=self._t("quick_opts_subtitles"))
        self._subs_chk.set_active(settings.default_subtitles)
        opts_row.append(self._subs_chk)

        self._thumb_chk = Gtk.CheckButton(label=self._t("quick_opts_thumbnail"))
        self._thumb_chk.set_active(settings.embed_thumbnail)
        opts_row.append(self._thumb_chk)

        self._meta_chk = Gtk.CheckButton(label=self._t("quick_opts_metadata"))
        self._meta_chk.set_active(settings.embed_metadata)
        opts_row.append(self._meta_chk)

        # Queue Header
        q_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(q_header)

        q_title = Gtk.Label(label=self._t("queue_section_title"), xalign=0)
        q_title.add_css_class("title-4")
        q_header.append(q_title)

        self._stats_label = Gtk.Label(xalign=0)
        self._stats_label.set_hexpand(True)
        self._stats_label.add_css_class("dim-label")
        self._stats_label.add_css_class("caption")
        q_header.append(self._stats_label)

        pause_all_btn = Gtk.Button(label=self._t("btn_pause_all"))
        pause_all_btn.add_css_class("flat")
        pause_all_btn.connect("clicked", lambda *_: self._manager.pause_all())
        q_header.append(pause_all_btn)

        resume_all_btn = Gtk.Button(label=self._t("btn_resume_all"))
        resume_all_btn.add_css_class("flat")
        resume_all_btn.connect("clicked", lambda *_: self._manager.resume_all())
        q_header.append(resume_all_btn)

        # Queue Stack (empty vs listbox)
        self._queue_stack = Gtk.Stack()
        self._queue_stack.set_vexpand(True)
        box.append(self._queue_stack)

        empty_status = Adw.StatusPage(
            icon_name="folder-download-symbolic",
            title=self._t("queue_empty_title"),
            description=self._t("queue_empty_desc"),
        )
        self._queue_stack.add_named(empty_status, "empty")

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)
        self._queue_stack.add_named(scrolled, "list")

        self._queue_listbox = Gtk.ListBox()
        self._queue_listbox.add_css_class("boxed-list")
        self._queue_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.set_child(self._queue_listbox)

        return box

    def refresh_preset_labels(self) -> None:
        """Refresh preset dropdown labels when audio format preference changes."""
        selected = self._preset_dd.get_selected()
        self._preset_dd.set_model(Gtk.StringList.new(preset_labels(self._t, self._config.settings)))
        self._preset_dd.set_selected(selected)

    def _current_quick_options(self) -> DownloadOptions:
        settings = self._config.settings
        preset = PRESET_CHOICES[self._preset_dd.get_selected()][0]
        return DownloadOptions(
            preset=preset,
            container=settings.default_container,
            subtitles=self._subs_chk.get_active(),
            subtitle_langs=settings.subtitle_langs,
            embed_thumbnail=self._thumb_chk.get_active(),
            embed_metadata=self._meta_chk.get_active(),
        )

    def _on_paste_clicked(self, *_: object) -> None:
        display = Gdk.Display.get_default()
        if not display:
            return
        clip = display.get_clipboard()

        def on_text(cb: Gdk.Clipboard, res: Gio.AsyncResult) -> None:
            try:
                text = cb.read_text_finish(res)
            except GLib.Error:
                return
            if text:
                clean = text.strip()
                self._url_entry.set_text(clean)
                self._clipboard.mark_consumed(clean)
                self._clip_revealer.set_reveal_child(False)

        clip.read_text_async(None, on_text)

    def _prompt_video_or_playlist(self, url: str, from_inspect: bool) -> None:
        alert = Adw.AlertDialog(
            heading=self._t("playlist_prompt_title"),
            body=self._t("playlist_prompt_body"),
        )
        alert.add_response("cancel", self._t("confirm_cancel"))
        alert.add_response("video", self._t("playlist_prompt_video_only"))
        alert.add_response("playlist", self._t("playlist_prompt_full_list"))
        alert.set_response_appearance("playlist", Adw.ResponseAppearance.SUGGESTED)
        alert.set_default_response("video")
        alert.set_close_response("cancel")

        def on_resp(_dlg: Adw.AlertDialog, response: str) -> None:
            if response == "cancel":
                return
            self._clipboard.mark_consumed(url)
            self._clip_revealer.set_reveal_child(False)
            if response == "video":
                single_url = strip_playlist_from_url(url)
                if from_inspect:
                    self._probe_and_open_dialog(single_url, force_inspect=True)
                else:
                    self._url_entry.set_text("")
                    self._manager.enqueue(url=single_url, options=self._current_quick_options())
                    self.show_toast(self._t("toast_added"))
            elif response == "playlist":
                if not from_inspect:
                    self._url_entry.set_text("")
                self._probe_and_open_dialog(url, force_inspect=False)

        alert.connect("response", on_resp)
        alert.present(self)

    def _on_quick_download(self) -> None:
        url = self._url_entry.get_text().strip()
        if not is_valid_url(url):
            self.show_toast(self._t("toast_invalid_url"))
            return
        if is_video_in_playlist_url(url):
            self._prompt_video_or_playlist(url, from_inspect=False)
            return

        self._clipboard.mark_consumed(url)
        self._clip_revealer.set_reveal_child(False)
        self._url_entry.set_text("")

        # Check quickly if URL clearly carries a playlist parameter or inspect if needed
        if "list=" in url or "/playlist" in url:
            self._probe_and_open_dialog(url, force_inspect=False)
            return

        self._manager.enqueue(url=url, options=self._current_quick_options())
        self.show_toast(self._t("toast_added"))

    def _on_inspect_clicked(self) -> None:
        url = self._url_entry.get_text().strip()
        if not is_valid_url(url):
            self.show_toast(self._t("toast_invalid_url"))
            return
        if is_video_in_playlist_url(url):
            self._prompt_video_or_playlist(url, from_inspect=True)
            return
        self._probe_and_open_dialog(url, force_inspect=True)

    def _probe_and_open_dialog(self, url: str, force_inspect: bool) -> None:
        if self._probing:
            return
        self._probing = True
        self._inspect_btn.set_sensitive(False)
        self._dl_btn.set_sensitive(False)
        self._inspect_spinner.set_visible(True)
        self._inspect_spinner.start()

        settings = self._config.settings

        def worker() -> None:
            try:
                info = probe_media_info(url, settings, flat_playlist=True)
                GLib.idle_add(self._on_probe_success, info, force_inspect)
            except Exception as exc:
                GLib.idle_add(self._on_probe_error, url, str(exc), force_inspect)

        threading.Thread(target=worker, daemon=True).start()

    def _stop_probe_spinner(self) -> None:
        self._probing = False
        self._inspect_btn.set_sensitive(True)
        self._dl_btn.set_sensitive(True)
        self._inspect_spinner.stop()
        self._inspect_spinner.set_visible(False)

    def _on_probe_success(self, info: MediaInfo, force_inspect: bool) -> bool:
        self._stop_probe_spinner()
        self._clipboard.mark_consumed(info.url)
        self._clip_revealer.set_reveal_child(False)

        if info.is_playlist and info.entries:
            dlg = PlaylistDialog(
                media_info=info,
                settings=self._config.settings,
                translator=self._t,
                on_confirm=self._on_playlist_confirmed,
                initial_options=self._current_quick_options(),
            )
            dlg.present(self)
        elif force_inspect:
            dlg = FormatDialog(
                media_info=info,
                settings=self._config.settings,
                translator=self._t,
                on_start=self._on_custom_format_start,
            )
            dlg.present(self)
        else:
            self._manager.enqueue(
                url=info.url,
                options=self._current_quick_options(),
                title=info.title,
                uploader=info.uploader,
                thumbnail_url=info.thumbnail,
                fetch_title=False,
            )
            self.show_toast(self._t("toast_added"))
        return False

    def _on_probe_error(self, url: str, error: str, force_inspect: bool) -> bool:
        self._stop_probe_spinner()
        if not force_inspect:
            # Fallback to direct enqueue if playlist probe failed
            self._manager.enqueue(url=url, options=self._current_quick_options())
            self.show_toast(self._t("toast_added"))
        else:
            self.show_toast(self._t("toast_fetch_error", error=error[:120]))
        return False

    def _on_playlist_confirmed(
        self,
        entries: List[PlaylistEntry],
        options: DownloadOptions,
    ) -> None:
        max_index = max((entry.index for entry in entries), default=len(entries))
        index_width = max(2, len(str(max_index)))
        batch = [
            {
                "url": entry.url,
                "options": replace(
                    options,
                    playlist_index=entry.index if options.number_playlist_items else None,
                    playlist_index_width=index_width,
                ),
                "title": entry.title,
                "uploader": entry.uploader,
                "thumbnail_url": entry.thumbnail,
            }
            for entry in entries
        ]
        self._manager.enqueue_batch(batch)
        self._url_entry.set_text("")
        self.show_toast(self._t("toast_playlist_added", count=len(entries)))

    def _on_custom_format_start(self, info: MediaInfo, options: DownloadOptions) -> None:
        self._manager.enqueue(
            url=info.url,
            options=options,
            title=info.title,
            uploader=info.uploader,
            thumbnail_url=info.thumbnail,
            fetch_title=False,
        )
        self._url_entry.set_text("")
        self.show_toast(self._t("toast_added"))

    def _on_redownload_from_history(self, url: str) -> None:
        self._view_stack.set_visible_child_name("downloads")
        self._url_entry.set_text(url)
        self._on_quick_download()

    # Smart clipboard watcher integration
    def _on_clipboard_tick(self) -> bool:
        if self.is_active() and self._config.settings.clipboard_monitoring:
            self._poll_clipboard()
        return True

    def _poll_clipboard(self) -> None:
        if not self._config.settings.clipboard_monitoring:
            return
        display = Gdk.Display.get_default()
        if not display:
            return
        clip = display.get_clipboard()

        def on_text(cb: Gdk.Clipboard, res: Gio.AsyncResult) -> None:
            try:
                text = cb.read_text_finish(res)
            except GLib.Error:
                return
            self._clipboard.feed_text(text)

        clip.read_text_async(None, on_text)

    def show_clipboard_banner(self, url: str) -> None:
        self._detected_clip_url = url
        self._clip_url_lbl.set_text(url)
        self._clip_revealer.set_reveal_child(True)

    def _on_clip_fill(self, *_: object) -> None:
        if self._detected_clip_url:
            self._url_entry.set_text(self._detected_clip_url)
            self._clipboard.mark_consumed(self._detected_clip_url)
        self._clip_revealer.set_reveal_child(False)

    def _on_clip_download(self, *_: object) -> None:
        if self._detected_clip_url:
            self._url_entry.set_text(self._detected_clip_url)
            self._clip_revealer.set_reveal_child(False)
            self._on_quick_download()

    def _on_clip_dismiss(self, *_: object) -> None:
        if self._detected_clip_url:
            self._clipboard.mark_ignored(self._detected_clip_url)
        self._clip_revealer.set_reveal_child(False)

    # Queue UI synchronization
    def rebuild_queue(self) -> None:
        while True:
            row = self._queue_listbox.get_row_at_index(0)
            if row is None:
                break
            self._queue_listbox.remove(row)
        self._rows.clear()

        items = self._manager.list_items()
        if not items:
            self._queue_stack.set_visible_child_name("empty")
        else:
            self._queue_stack.set_visible_child_name("list")
            for item in items:
                row = DownloadRow(
                    item=item,
                    translator=self._t,
                    on_pause=self._manager.pause_item,
                    on_resume=self._manager.resume_item,
                    on_cancel=self._manager.cancel_item,
                    on_remove=self._manager.remove_item,
                    on_open_file=self._on_open_path,
                    on_open_folder=self._on_open_folder,
                )
                self._rows[item.id] = row
                self._queue_listbox.append(row)

        self._refresh_stats()

    def update_item_row(self, item: DownloadItem) -> None:
        row = self._rows.get(item.id)
        if row is not None:
            row.update_from_item(item)
        else:
            self.rebuild_queue()
        self._refresh_stats()

    def refresh_history(self) -> None:
        self._history_view.refresh()

    def _refresh_stats(self) -> None:
        active, queued, completed = self._manager.stats()
        self._stats_label.set_text(
            self._t("queue_stats", active=active, queued=queued, completed=completed)
        )

    def show_toast(self, message: str) -> None:
        toast = Adw.Toast(title=message, timeout=3)
        self._toast_overlay.add_toast(toast)
