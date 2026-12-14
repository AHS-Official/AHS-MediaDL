"""Three-tab playlist selection dialog for choosing entries, subtitles, and options."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from ..config import AppSettings
from ..i18n import Translator
from ..models import (
    DownloadOptions,
    MediaInfo,
    PlaylistEntry,
    PresetType,
    format_duration,
    resolve_playlist_output_dir,
    sanitize_folder_name,
)
from .subtitle_controls import (
    OutputFormatControls,
    SubtitleEmbedControls,
    SubtitleLanguageControls,
    pick_output_folder,
)
from .thumb_widget import ThumbnailView

PRESET_CHOICES: List[tuple[PresetType, str]] = [
    (PresetType.BEST_VIDEO, "preset_best_video"),
    (PresetType.VIDEO_1080P, "preset_1080p"),
    (PresetType.VIDEO_720P, "preset_720p"),
    (PresetType.VIDEO_480P, "preset_480p"),
    (PresetType.VIDEO_360P, "preset_360p"),
    (PresetType.VIDEO_240P, "preset_240p"),
    (PresetType.VIDEO_144P, "preset_144p"),
    (PresetType.BEST_AUDIO, "preset_best_audio"),
]


def preset_labels(translator: Translator, settings: AppSettings) -> List[str]:
    """Return localized labels for PRESET_CHOICES, formatting the audio preset dynamically."""
    fmt = (settings.default_audio_format or "mp3").upper()
    return [
        translator(key, fmt=fmt) if preset == PresetType.BEST_AUDIO else translator(key)
        for preset, key in PRESET_CHOICES
    ]


class PlaylistDialog(Adw.Dialog):
    """3-tab modal dialog: (1) Items & Quality, (2) Subtitles, (3) Advanced."""

    def __init__(
        self,
        media_info: MediaInfo,
        settings: AppSettings,
        translator: Translator,
        on_confirm: Callable[[List[PlaylistEntry], DownloadOptions], None],
        initial_options: Optional[DownloadOptions] = None,
    ) -> None:
        super().__init__(
            title=translator("playlist_title"),
            content_width=680,
            content_height=600,
        )
        self._info = media_info
        self._settings = settings
        self._t = translator
        self._on_confirm = on_confirm
        self._initial_options = initial_options
        self._checks: List[tuple[PlaylistEntry, Gtk.CheckButton]] = []
        self._custom_output_dir = ""
        self._thumb_pool = ThreadPoolExecutor(max_workers=4)
        self.connect("destroy", lambda *_: self._thumb_pool.shutdown(wait=False, cancel_futures=True))

        toolbar = Adw.ToolbarView()
        self.set_child(toolbar)

        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)
        toolbar.add_top_bar(header)

        cancel_btn = Gtk.Button(label=self._t("playlist_cancel"))
        cancel_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel_btn)

        self._confirm_btn = Gtk.Button(label=self._t("playlist_add_selected"))
        self._confirm_btn.add_css_class("suggested-action")
        self._confirm_btn.connect("clicked", self._handle_confirm)
        header.pack_end(self._confirm_btn)

        view_stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(
            stack=view_stack,
            policy=Adw.ViewSwitcherPolicy.WIDE,
        )
        switcher_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        switcher_bar.set_halign(Gtk.Align.CENTER)
        switcher_bar.set_margin_top(4)
        switcher_bar.set_margin_bottom(6)
        switcher_bar.append(switcher)
        toolbar.add_top_bar(switcher_bar)
        toolbar.set_content(view_stack)

        # Tab 1: Playlist entries + quality preset
        page1 = view_stack.add_titled_with_icon(
            self._build_items_page(),
            "items",
            self._t("playlist_tab_items"),
            "view-list-symbolic",
        )
        page1.set_use_underline(False)

        # Tab 2: Subtitles (per-playlist override initialized from global settings)
        page2 = view_stack.add_titled_with_icon(
            self._build_subtitles_page(),
            "subtitles",
            self._t("playlist_tab_subtitles"),
            "media-view-subtitles-symbolic",
        )
        page2.set_use_underline(False)

        # Tab 3: Advanced options + output folder
        page3 = view_stack.add_titled_with_icon(
            self._build_advanced_page(),
            "advanced",
            self._t("playlist_tab_advanced"),
            "emblem-system-symbolic",
        )
        page3.set_use_underline(False)

        self._preset_dd.connect("notify::selected", lambda *_: self._sync_audio_dependent_ui())
        self._sync_audio_dependent_ui()
        self._update_count()

    def _wrap_prefs_page(self, content: Gtk.Widget) -> Gtk.ScrolledWindow:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        clamp = Adw.Clamp(maximum_size=640)
        clamp.set_margin_top(14)
        clamp.set_margin_bottom(18)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)
        clamp.set_child(content)
        scrolled.set_child(clamp)
        return scrolled

    def _build_items_page(self) -> Gtk.Box:
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_top(12)
        body.set_margin_bottom(12)
        body.set_margin_start(16)
        body.set_margin_end(16)

        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.append(header_box)

        cover_thumb = ThumbnailView(
            width=96,
            height=54,
            icon_name="folder-videos-symbolic",
            icon_size=24,
        )
        cover_thumb.load_url_async(
            self._info.thumbnail,
            proxy=self._settings.proxy,
            executor=self._thumb_pool,
        )
        header_box.append(cover_thumb)

        header_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        header_text.set_hexpand(True)
        header_text.set_valign(Gtk.Align.CENTER)
        header_box.append(header_text)

        title_lbl = Gtk.Label(label=self._info.playlist_title or self._info.title, xalign=0)
        title_lbl.add_css_class("title-3")
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        header_text.append(title_lbl)

        sub_parts = [self._t("playlist_subtitle", count=len(self._info.entries))]
        if self._info.uploader:
            sub_parts.insert(0, self._info.uploader)
        sub_lbl = Gtk.Label(label=" · ".join(sub_parts), xalign=0)
        sub_lbl.add_css_class("dim-label")
        sub_lbl.add_css_class("caption")
        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        header_text.append(sub_lbl)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        body.append(controls)

        sel_all_btn = Gtk.Button(label=self._t("playlist_select_all"))
        sel_all_btn.connect("clicked", lambda *_: self._set_all(True))
        controls.append(sel_all_btn)

        desel_all_btn = Gtk.Button(label=self._t("playlist_deselect_all"))
        desel_all_btn.connect("clicked", lambda *_: self._set_all(False))
        controls.append(desel_all_btn)

        self._count_lbl = Gtk.Label(xalign=1)
        self._count_lbl.set_hexpand(True)
        self._count_lbl.add_css_class("dim-label")
        controls.append(self._count_lbl)

        opts_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        opts_box.add_css_class("card-panel")
        body.append(opts_box)

        preset_lbl = Gtk.Label(label=self._t("preset_label"))
        preset_lbl.add_css_class("dim-label")
        opts_box.append(preset_lbl)

        preset_model = Gtk.StringList.new(preset_labels(self._t, self._settings))
        self._preset_dd = Gtk.DropDown(model=preset_model)
        self._preset_dd.set_hexpand(True)
        initial_preset = (
            self._initial_options.preset.value
            if self._initial_options is not None
            else self._settings.default_preset
        )
        default_idx = next(
            (i for i, (p, _) in enumerate(PRESET_CHOICES) if p.value == initial_preset),
            0,
        )
        self._preset_dd.set_selected(default_idx)
        opts_box.append(self._preset_dd)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        body.append(scrolled)

        listbox = Gtk.ListBox()
        listbox.add_css_class("boxed-list")
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.set_child(listbox)

        for entry in self._info.entries:
            row = Gtk.ListBoxRow(activatable=True)
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(8)
            hbox.set_margin_bottom(8)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)
            row.set_child(hbox)

            chk = Gtk.CheckButton(active=entry.selected)
            chk.connect("toggled", lambda *_: self._update_count())
            hbox.append(chk)

            idx_lbl = Gtk.Label(label=f"{entry.index}.")
            idx_lbl.add_css_class("dim-label")
            idx_lbl.add_css_class("monospace-meta")
            hbox.append(idx_lbl)

            entry_thumb = ThumbnailView(
                width=64,
                height=36,
                icon_name="video-x-generic-symbolic",
                icon_size=18,
            )
            entry_thumb.load_url_async(
                entry.thumbnail,
                proxy=self._settings.proxy,
                executor=self._thumb_pool,
            )
            hbox.append(entry_thumb)

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text_box.set_hexpand(True)
            hbox.append(text_box)

            t_lbl = Gtk.Label(label=entry.title, xalign=0)
            t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            text_box.append(t_lbl)

            meta_bits = []
            if entry.uploader:
                meta_bits.append(entry.uploader)
            dur = format_duration(entry.duration)
            if dur:
                meta_bits.append(dur)
            if meta_bits:
                m_lbl = Gtk.Label(label=" · ".join(meta_bits), xalign=0)
                m_lbl.add_css_class("caption")
                m_lbl.add_css_class("dim-label")
                text_box.append(m_lbl)

            self._checks.append((entry, chk))
            listbox.append(row)

        listbox.connect("row-activated", self._on_row_activated)
        return body

    def _build_subtitles_page(self) -> Gtk.ScrolledWindow:
        group = Adw.PreferencesGroup()

        self._subs_switch = Adw.SwitchRow(title=self._t("playlist_subs_enable"))
        self._subs_switch.set_active(
            self._initial_options.subtitles
            if self._initial_options is not None
            else self._settings.default_subtitles
        )
        group.add(self._subs_switch)

        self._sub_lang_controls = SubtitleLanguageControls(
            group=group,
            translator=self._t,
            primary=self._settings.primary_subtitle_lang,
            secondary=self._settings.secondary_subtitle_lang,
            download_both=self._settings.subtitle_download_both,
            allow_any=self._settings.subtitle_allow_any,
        )
        self._sub_lang_controls.set_sensitive(self._subs_switch.get_active())
        self._subs_switch.connect(
            "notify::active",
            lambda r, _: self._sub_lang_controls.set_sensitive(r.get_active()),
        )

        return self._wrap_prefs_page(group)

    def _build_advanced_page(self) -> Gtk.ScrolledWindow:
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        formats_group = Adw.PreferencesGroup()
        content.append(formats_group)

        self._output_format_controls = OutputFormatControls(
            group=formats_group,
            translator=self._t,
            settings=self._settings,
        )

        post_group = Adw.PreferencesGroup(title=self._t("format_post_section"))
        content.append(post_group)

        self._sub_embed_controls = SubtitleEmbedControls(
            group=post_group,
            translator=self._t,
            settings=self._settings,
        )

        self._thumb_row = Adw.SwitchRow(title=self._t("format_embed_thumb"))
        self._thumb_row.set_active(
            self._initial_options.embed_thumbnail
            if self._initial_options is not None
            else self._settings.embed_thumbnail
        )
        post_group.add(self._thumb_row)

        self._meta_row = Adw.SwitchRow(title=self._t("format_embed_meta"))
        self._meta_row.set_active(
            self._initial_options.embed_metadata
            if self._initial_options is not None
            else self._settings.embed_metadata
        )
        post_group.add(self._meta_row)

        folder_group = Adw.PreferencesGroup()
        content.append(folder_group)

        self._playlist_folder_switch = Adw.SwitchRow(title=self._t("playlist_create_folder"))
        self._playlist_folder_switch.set_active(self._settings.create_playlist_folder)
        self._playlist_folder_switch.connect("notify::active", lambda *_: self._refresh_output_dir_preview())
        folder_group.add(self._playlist_folder_switch)

        self._folder_name_row = Adw.EntryRow(title=self._t("playlist_folder_name"))
        self._folder_name_row.set_text(
            sanitize_folder_name(self._info.playlist_title or self._info.title)
        )
        self._folder_name_row.connect("changed", lambda *_: self._refresh_output_dir_preview())
        folder_group.add(self._folder_name_row)

        self._number_items_switch = Adw.SwitchRow(title=self._t("playlist_number_items"))
        self._number_items_switch.set_active(self._settings.number_playlist_items)
        folder_group.add(self._number_items_switch)

        self._output_dir_row = Adw.ActionRow(
            title=self._t("playlist_output_dir"),
            subtitle=str(self._settings.effective_output_dir(is_audio=False)),
        )
        folder_btn = Gtk.Button(label=self._t("prefs_choose_folder"))
        folder_btn.set_valign(Gtk.Align.CENTER)
        folder_btn.connect("clicked", self._on_choose_output_dir)
        self._output_dir_row.add_suffix(folder_btn)
        folder_group.add(self._output_dir_row)

        return self._wrap_prefs_page(content)

    def _selected_preset(self) -> PresetType:
        return PRESET_CHOICES[self._preset_dd.get_selected()][0]

    def _base_output_dir(self) -> str:
        if self._custom_output_dir:
            return self._custom_output_dir
        return str(self._settings.effective_output_dir(is_audio=self._selected_preset().is_audio))

    def _resolved_output_dir(self) -> str:
        if not self._playlist_folder_switch.get_active():
            return self._custom_output_dir
        return resolve_playlist_output_dir(
            self._base_output_dir(),
            self._folder_name_row.get_text(),
            create_subfolder=True,
        )

    def _refresh_output_dir_preview(self) -> None:
        create_folder = self._playlist_folder_switch.get_active()
        self._folder_name_row.set_sensitive(create_folder)
        preview = resolve_playlist_output_dir(
            self._base_output_dir(),
            self._folder_name_row.get_text(),
            create_subfolder=create_folder,
        )
        self._output_dir_row.set_subtitle(preview)

    def _sync_audio_dependent_ui(self) -> None:
        is_audio = self._selected_preset().is_audio
        self._output_format_controls.sync_mode(is_audio)
        self._sub_embed_controls.sync_mode(is_audio)
        self._refresh_output_dir_preview()

    def _on_choose_output_dir(self, *_: object) -> None:
        current = self._base_output_dir()

        def on_picked(path: str) -> None:
            self._custom_output_dir = path
            self._refresh_output_dir_preview()

        pick_output_folder(self, current, on_picked)

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        idx = row.get_index()
        if 0 <= idx < len(self._checks):
            _, chk = self._checks[idx]
            chk.set_active(not chk.get_active())

    def _set_all(self, value: bool) -> None:
        for _, chk in self._checks:
            chk.set_active(value)
        self._update_count()

    def _update_count(self) -> None:
        selected = sum(1 for _, chk in self._checks if chk.get_active())
        total = len(self._checks)
        self._count_lbl.set_text(self._t("playlist_selected_count", selected=selected, total=total))
        self._confirm_btn.set_sensitive(selected > 0)

    def _handle_confirm(self, *_: object) -> None:
        selected_entries = [entry for entry, chk in self._checks if chk.get_active()]
        if not selected_entries:
            return
        preset = self._selected_preset()
        container = (
            self._output_format_controls.audio_format
            if preset.is_audio
            else self._output_format_controls.video_format
        )
        opts = DownloadOptions(
            preset=preset,
            container=container,
            subtitles=self._subs_switch.get_active(),
            primary_subtitle_lang=self._sub_lang_controls.primary,
            secondary_subtitle_lang=self._sub_lang_controls.secondary,
            subtitle_download_both=self._sub_lang_controls.download_both,
            subtitle_allow_any=self._sub_lang_controls.allow_any,
            subtitle_format=self._sub_embed_controls.subtitle_format_override,
            embed_subtitles=self._sub_embed_controls.embed_subtitles,
            embed_audio_lyrics=self._sub_embed_controls.embed_audio_lyrics,
            embed_thumbnail=self._thumb_row.get_active(),
            embed_metadata=self._meta_row.get_active(),
            output_dir=self._resolved_output_dir(),
            number_playlist_items=self._number_items_switch.get_active(),
        )
        self.close()
        self._on_confirm(selected_entries, opts)
