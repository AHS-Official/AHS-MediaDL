"""Three-tab advanced format, subtitle, and post-processing dialog for single media."""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from ..config import AppSettings
from ..i18n import Translator
from ..models import (
    DownloadOptions,
    FormatOption,
    MediaInfo,
    PresetType,
    SubtitleOption,
    format_duration,
)
from ..subtitles import resolve_subtitles, sort_subtitle_options
from .subtitle_controls import OutputFormatControls, SubtitleEmbedControls, pick_output_folder
from .thumb_widget import ThumbnailView


def _create_full_width_dropdown(items: List[str]) -> Gtk.DropDown:
    """Create a Gtk.DropDown whose popup list never truncates long format rows."""
    model = Gtk.StringList.new(items)
    dropdown = Gtk.DropDown(model=model)
    dropdown.set_hexpand(True)
    dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
    dropdown.set_enable_search(True)

    button_factory = Gtk.SignalListItemFactory()

    def on_btn_setup(_f: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
        lbl = Gtk.Label(xalign=0)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_hexpand(True)
        list_item.set_child(lbl)

    def on_btn_bind(_f: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
        lbl = list_item.get_child()
        item = list_item.get_item()
        if isinstance(lbl, Gtk.Label) and item is not None:
            lbl.set_text(item.get_string())

    button_factory.connect("setup", on_btn_setup)
    button_factory.connect("bind", on_btn_bind)
    dropdown.set_factory(button_factory)

    list_factory = Gtk.SignalListItemFactory()

    def on_list_setup(_f: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
        lbl = Gtk.Label(xalign=0)
        lbl.set_ellipsize(Pango.EllipsizeMode.NONE)
        lbl.set_margin_top(4)
        lbl.set_margin_bottom(4)
        lbl.set_margin_start(6)
        lbl.set_margin_end(12)
        list_item.set_child(lbl)

    def on_list_bind(_f: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
        lbl = list_item.get_child()
        item = list_item.get_item()
        if isinstance(lbl, Gtk.Label) and item is not None:
            lbl.set_text(item.get_string())

    list_factory.connect("setup", on_list_setup)
    list_factory.connect("bind", on_list_bind)
    dropdown.set_list_factory(list_factory)

    return dropdown


class FormatDialog(Adw.Dialog):
    """3-tab modal dialog: (1) Info & Quality, (2) Subtitles, (3) Advanced."""

    def __init__(
        self,
        media_info: MediaInfo,
        settings: AppSettings,
        translator: Translator,
        on_start: Callable[[MediaInfo, DownloadOptions], None],
    ) -> None:
        super().__init__(
            title=translator("format_title"),
            content_width=760,
            content_height=640,
        )
        self._info = media_info
        self._settings = settings
        self._t = translator
        self._on_start = on_start
        self._custom_output_dir = ""
        self._sub_checks: List[Tuple[SubtitleOption, Gtk.CheckButton]] = []
        self._sub_rows: List[Adw.ActionRow] = []

        self._video_formats: List[Optional[FormatOption]] = [None]
        self._video_formats.append(FormatOption(format_id="__NONE__", ext="none"))
        for fmt in media_info.formats:
            if fmt.has_video:
                self._video_formats.append(fmt)

        self._audio_formats: List[Optional[FormatOption]] = [None]
        self._audio_formats.append(FormatOption(format_id="__NONE__", ext="none"))
        for fmt in media_info.formats:
            if fmt.is_audio_only or fmt.has_audio:
                self._audio_formats.append(fmt)

        toolbar = Adw.ToolbarView()
        self.set_child(toolbar)

        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)
        toolbar.add_top_bar(header)

        cancel_btn = Gtk.Button(label=self._t("confirm_cancel"))
        cancel_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel_btn)

        start_btn = Gtk.Button(label=self._t("format_start_download"))
        start_btn.add_css_class("suggested-action")
        start_btn.connect("clicked", self._handle_start)
        header.pack_end(start_btn)

        self._view_stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(
            stack=self._view_stack,
            policy=Adw.ViewSwitcherPolicy.WIDE,
        )
        switcher_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        switcher_bar.set_halign(Gtk.Align.CENTER)
        switcher_bar.set_margin_top(4)
        switcher_bar.set_margin_bottom(6)
        switcher_bar.append(switcher)
        toolbar.add_top_bar(switcher_bar)
        toolbar.set_content(self._view_stack)

        # Tab 1: Info, Streams, Container, Download Path
        page1 = self._view_stack.add_titled_with_icon(
            self._build_general_page(),
            "general",
            self._t("format_tab_general"),
            "video-x-generic-symbolic",
        )
        page1.set_use_underline(False)

        # Tab 2: Subtitles (empty if none available)
        page2 = self._view_stack.add_titled_with_icon(
            self._build_subtitles_page(),
            "subtitles",
            self._t("format_tab_subtitles"),
            "media-view-subtitles-symbolic",
        )
        page2.set_use_underline(False)

        # Tab 3: Advanced
        page3 = self._view_stack.add_titled_with_icon(
            self._build_advanced_page(),
            "advanced",
            self._t("format_tab_advanced"),
            "emblem-system-symbolic",
        )
        page3.set_use_underline(False)

        self._video_dd.connect("notify::selected", lambda *_: self._sync_audio_dependent_ui())
        self._audio_dd.connect("notify::selected", lambda *_: self._sync_audio_dependent_ui())
        self._sync_audio_dependent_ui()

    def _wrap_tab_page(self, content: Gtk.Widget) -> Gtk.ScrolledWindow:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        clamp = Adw.Clamp(maximum_size=690)
        clamp.set_margin_top(14)
        clamp.set_margin_bottom(18)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)
        clamp.set_child(content)
        scrolled.set_child(clamp)
        return scrolled

    def _build_general_page(self) -> Gtk.ScrolledWindow:
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # Media info group with parallel async thumbnail
        info_group = Adw.PreferencesGroup(title=self._t("format_media_info"))
        content.append(info_group)

        title_row = Adw.ActionRow(title=self._info.title)
        meta_parts = []
        if self._info.uploader:
            meta_parts.append(self._info.uploader)
        dur = format_duration(self._info.duration)
        if dur:
            meta_parts.append(dur)
        if meta_parts:
            title_row.set_subtitle(" · ".join(meta_parts))

        preview_thumb = ThumbnailView(
            width=112,
            height=63,
            icon_name="video-x-generic-symbolic",
            icon_size=26,
        )
        title_row.add_prefix(preview_thumb)
        preview_thumb.load_url_async(self._info.thumbnail, proxy=self._settings.proxy)
        info_group.add(title_row)

        # Streams group
        streams_group = Adw.PreferencesGroup(title=self._t("format_video_section"))
        content.append(streams_group)

        video_labels = [self._t("format_auto_best"), self._t("format_none")] + [
            f.display_label() for f in self._video_formats[2:] if f is not None
        ]
        self._video_dd = _create_full_width_dropdown(video_labels)
        streams_group.add(self._build_dropdown_row(self._t("format_video_section"), self._video_dd))

        audio_labels = [self._t("format_auto_best"), self._t("format_none")] + [
            f.display_label() for f in self._audio_formats[2:] if f is not None
        ]
        self._audio_dd = _create_full_width_dropdown(audio_labels)
        streams_group.add(self._build_dropdown_row(self._t("format_audio_section"), self._audio_dd))

        # Download folder
        output_group = Adw.PreferencesGroup()
        content.append(output_group)

        self._output_dir_row = Adw.ActionRow(
            title=self._t("format_output_dir"),
            subtitle=str(self._settings.effective_output_dir(is_audio=False)),
        )
        folder_btn = Gtk.Button(label=self._t("prefs_choose_folder"))
        folder_btn.set_valign(Gtk.Align.CENTER)
        folder_btn.connect("clicked", self._on_choose_output_dir)
        self._output_dir_row.add_suffix(folder_btn)
        output_group.add(self._output_dir_row)

        return self._wrap_tab_page(content)

    def _build_subtitles_page(self) -> Gtk.Widget:
        if not self._info.subtitles:
            self._subs_row = None
            return Adw.StatusPage(
                icon_name="media-view-subtitles-symbolic",
                title=self._t("format_subs_unavailable_title"),
                description=self._t("format_subs_unavailable_desc"),
            )

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        master_group = Adw.PreferencesGroup()
        content.append(master_group)

        self._subs_row = Adw.SwitchRow(title=self._t("format_subtitles"))
        self._subs_row.set_active(self._settings.default_subtitles)
        master_group.add(self._subs_row)

        sorted_subs = sort_subtitle_options(
            self._info.subtitles,
            primary=self._settings.primary_subtitle_lang,
            secondary=self._settings.secondary_subtitle_lang,
        )
        recommended = resolve_subtitles(
            sorted_subs,
            primary=self._settings.primary_subtitle_lang,
            secondary=self._settings.secondary_subtitle_lang,
            download_both=self._settings.subtitle_download_both,
            allow_any=self._settings.subtitle_allow_any,
        )
        self._recommended_codes = set(recommended.selected_codes)

        list_group = Adw.PreferencesGroup()
        header_suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rec_btn = Gtk.Button(label=self._t("format_subs_select_recommended"))
        rec_btn.add_css_class("flat")
        rec_btn.connect("clicked", lambda *_: self._apply_sub_selection(self._recommended_codes))
        header_suffix.append(rec_btn)

        clr_btn = Gtk.Button(label=self._t("format_subs_clear_selection"))
        clr_btn.add_css_class("flat")
        clr_btn.connect("clicked", lambda *_: self._apply_sub_selection(set()))
        header_suffix.append(clr_btn)
        list_group.set_header_suffix(header_suffix)
        content.append(list_group)

        for opt in sorted_subs:
            title = f"{opt.name} ({opt.lang_code})" if opt.name and opt.name != opt.lang_code else opt.lang_code
            badge = (
                self._t("format_sub_auto_orig_badge")
                if opt.is_auto
                else self._t("format_sub_manual_badge")
            )
            row = Adw.ActionRow(title=title, subtitle=badge, activatable=True)
            chk = Gtk.CheckButton(active=opt.lang_code in self._recommended_codes)
            chk.set_valign(Gtk.Align.CENTER)
            chk.connect("toggled", self._on_sub_check_toggled)
            row.add_suffix(chk)
            row.set_activatable_widget(chk)
            row.set_sensitive(self._subs_row.get_active())
            list_group.add(row)
            self._sub_checks.append((opt, chk))
            self._sub_rows.append(row)

        self._subs_row.connect("notify::active", self._on_subs_master_toggled)
        return self._wrap_tab_page(content)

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
        self._thumb_row.set_active(self._settings.embed_thumbnail)
        post_group.add(self._thumb_row)

        self._meta_row = Adw.SwitchRow(title=self._t("format_embed_meta"))
        self._meta_row.set_active(self._settings.embed_metadata)
        post_group.add(self._meta_row)

        return self._wrap_tab_page(content)

    def _on_subs_master_toggled(self, row: Adw.SwitchRow, _param: object) -> None:
        active = row.get_active()
        for sub_row in self._sub_rows:
            sub_row.set_sensitive(active)

    def _on_sub_check_toggled(self, chk: Gtk.CheckButton) -> None:
        if self._subs_row is not None and chk.get_active() and not self._subs_row.get_active():
            self._subs_row.set_active(True)

    def _apply_sub_selection(self, codes: set[str]) -> None:
        for opt, chk in self._sub_checks:
            chk.set_active(opt.lang_code in codes)
        if self._subs_row is not None and codes and not self._subs_row.get_active():
            self._subs_row.set_active(True)

    def _on_choose_output_dir(self, *_: object) -> None:
        current = self._custom_output_dir or str(
            self._settings.effective_output_dir(is_audio=self._is_audio_only_selection())
        )

        def on_picked(path: str) -> None:
            self._custom_output_dir = path
            self._output_dir_row.set_subtitle(path)

        pick_output_folder(self, current, on_picked)

    def _build_dropdown_row(self, title: str, dropdown: Gtk.DropDown) -> Adw.PreferencesRow:
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(12)
        box.set_margin_end(12)

        lbl = Gtk.Label(label=title, xalign=0)
        lbl.add_css_class("heading")
        box.append(lbl)
        box.append(dropdown)

        row.set_child(box)
        return row

    def _is_audio_only_selection(self) -> bool:
        v_idx = self._video_dd.get_selected()
        a_idx = self._audio_dd.get_selected()
        v_fmt = self._video_formats[v_idx] if v_idx < len(self._video_formats) else None
        a_fmt = self._audio_formats[a_idx] if a_idx < len(self._audio_formats) else None
        v_none = v_fmt is not None and v_fmt.format_id == "__NONE__"
        a_none = a_fmt is not None and a_fmt.format_id == "__NONE__"
        return v_none and not a_none

    def _sync_audio_dependent_ui(self) -> None:
        is_audio = self._is_audio_only_selection()
        self._output_format_controls.sync_mode(is_audio)
        self._sub_embed_controls.sync_mode(is_audio)
        if not self._custom_output_dir:
            self._output_dir_row.set_subtitle(
                str(self._settings.effective_output_dir(is_audio=is_audio))
            )

    def _handle_start(self, *_: object) -> None:
        v_idx = self._video_dd.get_selected()
        a_idx = self._audio_dd.get_selected()
        v_fmt = self._video_formats[v_idx]
        a_fmt = self._audio_formats[a_idx]

        v_none = v_fmt is not None and v_fmt.format_id == "__NONE__"
        a_none = a_fmt is not None and a_fmt.format_id == "__NONE__"

        if v_none and a_none:
            v_none = False
            a_none = False

        selected_video_container = self._output_format_controls.video_format
        selected_audio_container = self._output_format_controls.audio_format
        embed_thumb = self._thumb_row.get_active()

        if v_none:
            fmt_expr = a_fmt.format_id if (a_fmt and a_fmt.format_id != "__NONE__") else "ba/b"
            preset = PresetType.CUSTOM
            container = selected_audio_container
            if container == "auto" and (a_fmt is None or a_fmt.ext.lower() == "webm"):
                embed_thumb = False
        elif a_none:
            fmt_expr = v_fmt.format_id if (v_fmt and v_fmt.format_id != "__NONE__") else "bv/b"
            preset = PresetType.CUSTOM
            container = selected_video_container
        else:
            v_expr = v_fmt.format_id if v_fmt else "bv*"
            a_expr = a_fmt.format_id if a_fmt else "ba"
            if v_fmt and v_fmt.has_audio and a_fmt is None:
                fmt_expr = v_expr
            else:
                fmt_expr = f"{v_expr}+{a_expr}/b"
            preset = PresetType.CUSTOM
            container = selected_video_container

        is_audio_only = v_none
        selected_subs = [opt for opt, chk in self._sub_checks if chk.get_active()]
        subs_enabled = bool(
            self._subs_row is not None and self._subs_row.get_active() and selected_subs
        )
        opts = DownloadOptions(
            preset=preset,
            custom_format=fmt_expr,
            container=container,
            subtitles=subs_enabled,
            selected_subtitles=selected_subs if self._info.subtitles else None,
            subtitle_format=self._sub_embed_controls.subtitle_format_override,
            embed_subtitles=self._sub_embed_controls.embed_subtitles,
            embed_audio_lyrics=self._sub_embed_controls.embed_audio_lyrics,
            audio_only=is_audio_only,
            embed_thumbnail=embed_thumb,
            embed_metadata=self._meta_row.get_active(),
            output_dir=self._custom_output_dir,
        )
        self.close()
        self._on_start(self._info, opts)
