"""Searchable persistent download history view."""

from __future__ import annotations

import os
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from ..history import HistoryStore
from ..i18n import Translator
from ..models import HistoryEntry, format_bytes
from .thumb_widget import ThumbnailView


class HistoryView(Gtk.Box):
    """History tab with search, status filtering, re-download, and open actions."""

    def __init__(
        self,
        history: HistoryStore,
        translator: Translator,
        on_redownload: Callable[[str], None],
        on_open_file: Callable[[str], None],
        on_open_folder: Callable[[str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._history = history
        self._t = translator
        self._on_redownload = on_redownload
        self._on_open_file = on_open_file
        self._on_open_folder = on_open_folder
        self._status_filter = "all"

        self.set_margin_top(14)
        self.set_margin_bottom(14)
        self.set_margin_start(16)
        self.set_margin_end(16)

        # Toolbar: search + filter + clear
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.append(controls)

        self._search_entry = Gtk.SearchEntry(placeholder_text=self._t("history_search_placeholder"))
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", lambda *_: self.refresh())
        controls.append(self._search_entry)

        filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        filter_box.add_css_class("linked")
        controls.append(filter_box)

        self._btn_all = Gtk.ToggleButton(label=self._t("history_filter_all"), active=True)
        self._btn_done = Gtk.ToggleButton(label=self._t("history_filter_completed"), group=self._btn_all)
        self._btn_fail = Gtk.ToggleButton(label=self._t("history_filter_failed"), group=self._btn_all)

        self._btn_all.connect("toggled", lambda b: self._set_filter("all", b))
        self._btn_done.connect("toggled", lambda b: self._set_filter("completed", b))
        self._btn_fail.connect("toggled", lambda b: self._set_filter("failed", b))

        filter_box.append(self._btn_all)
        filter_box.append(self._btn_done)
        filter_box.append(self._btn_fail)

        clear_btn = Gtk.Button(label=self._t("history_clear"))
        clear_btn.add_css_class("destructive-action")
        clear_btn.connect("clicked", self._confirm_clear)
        controls.append(clear_btn)

        # Stack: empty vs list
        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        self.append(self._stack)

        empty_page = Adw.StatusPage(
            icon_name="document-open-recent-symbolic",
            title=self._t("history_empty_title"),
            description=self._t("history_empty_desc"),
        )
        self._stack.add_named(empty_page, "empty")

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)
        self._stack.add_named(scrolled, "list")

        self._listbox = Gtk.ListBox()
        self._listbox.add_css_class("boxed-list")
        self._listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.set_child(self._listbox)

        self.refresh()

    def _set_filter(self, value: str, btn: Gtk.ToggleButton) -> None:
        if btn.get_active():
            self._status_filter = value
            self.refresh()

    def refresh(self) -> None:
        while True:
            row = self._listbox.get_row_at_index(0)
            if row is None:
                break
            self._listbox.remove(row)

        entries = self._history.list_entries(
            search=self._search_entry.get_text(),
            status_filter=self._status_filter,
        )

        if not entries:
            self._stack.set_visible_child_name("empty")
            return

        self._stack.set_visible_child_name("list")
        for entry in entries:
            self._listbox.append(self._build_row(entry))

    def _build_row(self, entry: HistoryEntry) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(12)
        box.set_margin_end(12)
        row.set_child(box)

        is_audio = entry.preset in ("best_audio", "mp3", "m4a", "opus")
        thumb = ThumbnailView(
            width=72,
            height=40,
            icon_name="audio-x-generic-symbolic" if is_audio else "video-x-generic-symbolic",
            icon_size=20,
        )
        thumb.set_thumbnail_file(entry.thumbnail_path)
        box.append(thumb)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        text_box.set_hexpand(True)
        box.append(text_box)

        title_lbl = Gtk.Label(label=entry.title or entry.url, xalign=0)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.add_css_class("heading")
        title_lbl.set_tooltip_text(entry.url)
        text_box.append(title_lbl)

        meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        text_box.append(meta_box)

        pill = Gtk.Label(label=self._t(f"status_{entry.status}"))
        pill.add_css_class("status-pill")
        if entry.status == "completed":
            pill.add_css_class("status-completed")
        elif entry.status == "failed":
            pill.add_css_class("status-failed")
        else:
            pill.add_css_class("status-cancelled")
        meta_box.append(pill)

        preset_lbl = Gtk.Label(label=entry.preset.upper())
        preset_lbl.add_css_class("preset-badge")
        meta_box.append(preset_lbl)

        info_bits = []
        if entry.filesize > 0:
            info_bits.append(format_bytes(entry.filesize))
        if entry.completed_at:
            info_bits.append(entry.completed_at.replace("T", " ").replace("+00:00", ""))
        if entry.error_message and entry.status == "failed":
            info_bits.append(entry.error_message)
        if info_bits:
            meta_lbl = Gtk.Label(label=" · ".join(info_bits), xalign=0)
            meta_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            meta_lbl.add_css_class("caption")
            meta_lbl.add_css_class("dim-label")
            meta_box.append(meta_lbl)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        actions.set_valign(Gtk.Align.CENTER)
        box.append(actions)

        file_exists = bool(entry.output_path and os.path.exists(entry.output_path))
        if entry.status == "completed" and file_exists:
            open_btn = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
            open_btn.set_tooltip_text(self._t("action_open_file"))
            open_btn.add_css_class("flat")
            open_btn.connect("clicked", lambda *_, p=entry.output_path: self._on_open_file(p))
            actions.append(open_btn)

            folder_btn = Gtk.Button.new_from_icon_name("folder-open-symbolic")
            folder_btn.set_tooltip_text(self._t("action_open_folder"))
            folder_btn.add_css_class("flat")
            folder_btn.connect("clicked", lambda *_, p=entry.output_path: self._on_open_folder(p))
            actions.append(folder_btn)

        redl_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        redl_btn.set_tooltip_text(self._t("history_redownload"))
        redl_btn.add_css_class("flat")
        redl_btn.connect("clicked", lambda *_, u=entry.url: self._on_redownload(u))
        actions.append(redl_btn)

        del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        del_btn.set_tooltip_text(self._t("history_delete_entry"))
        del_btn.add_css_class("flat")
        del_btn.connect("clicked", lambda *_, eid=entry.id: self._delete_entry(eid))
        actions.append(del_btn)

        return row

    def _delete_entry(self, entry_id: str) -> None:
        self._history.delete_entry(entry_id)
        self.refresh()

    def _confirm_clear(self, *_: object) -> None:
        alert = Adw.AlertDialog(
            heading=self._t("history_clear_confirm_title"),
            body=self._t("history_clear_confirm_body"),
        )
        alert.add_response("cancel", self._t("confirm_cancel"))
        alert.add_response("clear", self._t("confirm_yes"))
        alert.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")

        def on_resp(_dlg: Adw.AlertDialog, response: str) -> None:
            if response == "clear":
                self._history.clear_all()
                self.refresh()

        alert.connect("response", on_resp)
        root = self.get_root()
        if isinstance(root, Gtk.Window):
            alert.present(root)
