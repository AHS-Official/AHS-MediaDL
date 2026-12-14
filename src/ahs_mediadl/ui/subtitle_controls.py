"""Reusable Libadwaita rows for primary/secondary subtitle languages and anti-ban rules."""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..config import AppSettings
from ..i18n import Translator
from ..subtitles import language_choices

SUBTITLE_FORMAT_OPTIONS: Tuple[str, ...] = ("", "srt", "vtt", "ass", "lrc")
VIDEO_CONTAINER_OPTIONS: Tuple[str, ...] = ("mp4", "mkv")
AUDIO_FORMAT_OPTIONS: Tuple[str, ...] = ("auto", "mp3", "m4a", "opus")


class OutputFormatControls:
    """Shared Video/Audio output format ComboRows with automatic audio/video locking."""

    def __init__(
        self,
        group: Adw.PreferencesGroup,
        translator: Translator,
        settings: AppSettings,
    ) -> None:
        self.video_row = Adw.ComboRow(title=translator("format_video_format"))
        self.video_row.set_model(Gtk.StringList.new(["MP4", "MKV"]))
        if settings.default_container in VIDEO_CONTAINER_OPTIONS:
            self.video_row.set_selected(VIDEO_CONTAINER_OPTIONS.index(settings.default_container))
        group.add(self.video_row)

        self.audio_row = Adw.ComboRow(title=translator("format_audio_format"))
        self.audio_row.set_model(
            Gtk.StringList.new([translator("format_audio_original"), "MP3", "M4A", "Opus"])
        )
        if settings.default_audio_format in AUDIO_FORMAT_OPTIONS:
            self.audio_row.set_selected(AUDIO_FORMAT_OPTIONS.index(settings.default_audio_format))
        group.add(self.audio_row)

    @property
    def video_format(self) -> str:
        return VIDEO_CONTAINER_OPTIONS[self.video_row.get_selected()]

    @property
    def audio_format(self) -> str:
        return AUDIO_FORMAT_OPTIONS[self.audio_row.get_selected()]

    def sync_mode(self, is_audio: bool) -> None:
        self.video_row.set_sensitive(not is_audio)
        self.audio_row.set_sensitive(is_audio)


def pick_output_folder(
    parent_widget: Gtk.Widget,
    current_path: str,
    on_picked: Callable[[str], None],
) -> None:
    """Open a native GTK folder chooser and invoke callback with selected path."""
    dialog = Gtk.FileDialog()
    if current_path:
        dialog.set_initial_folder(Gio.File.new_for_path(current_path))
    root = parent_widget.get_root()
    parent_win = root if isinstance(root, Gtk.Window) else None

    def on_done(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            folder = dlg.select_folder_finish(res)
        except GLib.Error:
            return
        if folder and folder.get_path():
            on_picked(folder.get_path())

    dialog.select_folder(parent_win, None, on_done)


class SubtitleLanguageControls:
    """Builds and synchronizes primary/secondary/both/allow-any subtitle rows."""

    def __init__(
        self,
        group: Adw.PreferencesGroup,
        translator: Translator,
        primary: str,
        secondary: str,
        download_both: bool,
        allow_any: bool,
        on_primary_changed: Optional[Callable[[str], None]] = None,
        on_secondary_changed: Optional[Callable[[str], None]] = None,
        on_both_changed: Optional[Callable[[bool], None]] = None,
        on_allow_any_changed: Optional[Callable[[bool], None]] = None,
    ) -> None:
        self._t = translator
        self._on_primary_changed = on_primary_changed
        self._on_secondary_changed = on_secondary_changed
        self._on_both_changed = on_both_changed
        self._on_allow_any_changed = on_allow_any_changed
        self._updating_secondary = False

        self._primary_choices: List[Tuple[str, str]] = language_choices(translator.language)
        self._primary_row = Adw.ComboRow(title=translator("prefs_primary_sub_lang"))
        self._primary_row.set_model(Gtk.StringList.new([lbl for _, lbl in self._primary_choices]))
        p_idx = next((i for i, (code, _) in enumerate(self._primary_choices) if code == primary), 0)
        self._primary_row.set_selected(p_idx)
        group.add(self._primary_row)

        self._secondary_choices: List[Tuple[str, str]] = []
        self._secondary_row = Adw.ComboRow(title=translator("prefs_secondary_sub_lang"))
        self._rebuild_secondary_model(
            exclude=self._primary_choices[p_idx][0],
            desired_secondary=secondary,
            emit=False,
        )
        group.add(self._secondary_row)

        self._both_row = Adw.SwitchRow(
            title=translator("prefs_sub_download_both"),
            subtitle=translator("prefs_sub_download_both_sub"),
        )
        self._both_row.set_active(download_both)
        group.add(self._both_row)

        self._allow_any_row = Adw.SwitchRow(
            title=translator("prefs_sub_allow_any"),
            subtitle=translator("prefs_sub_allow_any_sub"),
        )
        self._allow_any_row.set_active(allow_any)
        group.add(self._allow_any_row)

        self._primary_row.connect("notify::selected", self._handle_primary_selected)
        self._secondary_row.connect("notify::selected", self._handle_secondary_selected)
        self._both_row.connect(
            "notify::active",
            lambda r, _: self._on_both_changed(r.get_active()) if self._on_both_changed else None,
        )
        self._allow_any_row.connect(
            "notify::active",
            lambda r, _: self._on_allow_any_changed(r.get_active()) if self._on_allow_any_changed else None,
        )

    def _rebuild_secondary_model(self, exclude: str, desired_secondary: str, emit: bool) -> None:
        self._updating_secondary = True
        try:
            self._secondary_choices = language_choices(
                self._t.language,
                exclude_code=exclude,
                include_none=True,
                none_label=self._t("prefs_sub_none"),
            )
            self._secondary_row.set_model(
                Gtk.StringList.new([lbl for _, lbl in self._secondary_choices])
            )
            target = "none" if desired_secondary == exclude else (desired_secondary or "none")
            s_idx = next(
                (i for i, (code, _) in enumerate(self._secondary_choices) if code == target),
                0,
            )
            self._secondary_row.set_selected(s_idx)
            chosen_code = self._secondary_choices[s_idx][0]
            if emit and self._on_secondary_changed:
                self._on_secondary_changed(chosen_code)
        finally:
            self._updating_secondary = False

    def _handle_primary_selected(self, row: Adw.ComboRow, _param: object) -> None:
        idx = row.get_selected()
        if idx >= len(self._primary_choices):
            return
        new_primary = self._primary_choices[idx][0]
        cur_sec = self.secondary
        if self._on_primary_changed:
            self._on_primary_changed(new_primary)
        self._rebuild_secondary_model(
            exclude=new_primary,
            desired_secondary=cur_sec,
            emit=True,
        )

    def _handle_secondary_selected(self, row: Adw.ComboRow, _param: object) -> None:
        if self._updating_secondary:
            return
        idx = row.get_selected()
        if idx < len(self._secondary_choices) and self._on_secondary_changed:
            self._on_secondary_changed(self._secondary_choices[idx][0])

    @property
    def primary(self) -> str:
        idx = self._primary_row.get_selected()
        return self._primary_choices[idx][0] if idx < len(self._primary_choices) else "ar"

    @property
    def secondary(self) -> str:
        idx = self._secondary_row.get_selected()
        return self._secondary_choices[idx][0] if idx < len(self._secondary_choices) else "none"

    @property
    def download_both(self) -> bool:
        return self._both_row.get_active()

    @property
    def allow_any(self) -> bool:
        return self._allow_any_row.get_active()

    def set_sensitive(self, sensitive: bool) -> None:
        self._primary_row.set_sensitive(sensitive)
        self._secondary_row.set_sensitive(sensitive)
        self._both_row.set_sensitive(sensitive)
        self._allow_any_row.set_sensitive(sensitive)


class SubtitleEmbedControls:
    """Shared video subtitle / audio lyrics embedding and separate-format rows."""

    def __init__(
        self,
        group: Adw.PreferencesGroup,
        translator: Translator,
        settings: AppSettings,
    ) -> None:
        self._is_audio = False

        self.embed_subs_row = Adw.SwitchRow(title=translator("format_embed_subs"))
        self.embed_subs_row.set_active(settings.embed_subtitles)
        self.embed_subs_row.connect("notify::active", lambda *_: self._sync_format_sensitivity())
        group.add(self.embed_subs_row)

        self.embed_audio_lyrics_row = Adw.SwitchRow(title=translator("format_embed_audio_lyrics"))
        self.embed_audio_lyrics_row.set_active(settings.embed_audio_lyrics)
        self.embed_audio_lyrics_row.connect("notify::active", lambda *_: self._sync_format_sensitivity())
        group.add(self.embed_audio_lyrics_row)

        self.sub_fmt_row = Adw.ComboRow(title=translator("format_sub_format"))
        self.sub_fmt_row.set_model(
            Gtk.StringList.new([translator("format_sub_format_default"), "SRT", "VTT", "ASS", "LRC"])
        )
        self.sub_fmt_row.set_selected(0)
        group.add(self.sub_fmt_row)

    def _sync_format_sensitivity(self) -> None:
        if self._is_audio:
            self.sub_fmt_row.set_sensitive(not self.embed_audio_lyrics_row.get_active())
        else:
            self.sub_fmt_row.set_sensitive(not self.embed_subs_row.get_active())

    def sync_mode(self, is_audio: bool) -> None:
        self._is_audio = is_audio
        self.embed_subs_row.set_visible(not is_audio)
        self.embed_audio_lyrics_row.set_visible(is_audio)
        self._sync_format_sensitivity()

    @property
    def subtitle_format_override(self) -> Optional[str]:
        idx = self.sub_fmt_row.get_selected()
        if 0 < idx < len(SUBTITLE_FORMAT_OPTIONS):
            return SUBTITLE_FORMAT_OPTIONS[idx]
        return None

    @property
    def embed_subtitles(self) -> Optional[bool]:
        return None if self._is_audio else self.embed_subs_row.get_active()

    @property
    def embed_audio_lyrics(self) -> Optional[bool]:
        return self.embed_audio_lyrics_row.get_active() if self._is_audio else None
