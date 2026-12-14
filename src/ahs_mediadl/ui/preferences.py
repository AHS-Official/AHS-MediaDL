"""Adw.PreferencesDialog for AHS-MediaDL settings."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..config import ConfigManager
from ..i18n import Translator
from .playlist_dialog import PRESET_CHOICES, preset_labels
from .subtitle_controls import SubtitleLanguageControls

BROWSER_OPTIONS = [
    ("none", "prefs_browser_none"),
    ("firefox", None),
    ("chrome", None),
    ("chromium", None),
    ("brave", None),
    ("edge", None),
    ("opera", None),
    ("vivaldi", None),
]


class PreferencesDialog(Adw.PreferencesDialog):
    """Multi-page Libadwaita preferences dialog."""

    def __init__(
        self,
        config: ConfigManager,
        translator: Translator,
        parent_window: Gtk.Window,
        on_settings_changed: Callable[[], None],
        on_language_changed: Callable[[str], None],
        on_theme_changed: Callable[[str], None],
    ) -> None:
        super().__init__(title=translator("prefs_title"))
        self._config = config
        self._settings = config.settings
        self._t = translator
        self._parent_window = parent_window
        self._on_settings_changed = on_settings_changed
        self._on_language_changed = on_language_changed
        self._on_theme_changed = on_theme_changed
        self._initializing = True

        self._build_general_page()
        self._build_downloads_page()
        self._build_network_page()
        self._initializing = False

    def _save(self) -> None:
        if self._initializing:
            return
        self._config.save(self._settings)
        self._on_settings_changed()

    def _build_general_page(self) -> None:
        page = Adw.PreferencesPage(
            title=self._t("prefs_general_page"),
            icon_name="preferences-system-symbolic",
        )
        self.add(page)

        appearance = Adw.PreferencesGroup(title=self._t("prefs_appearance_group"))
        page.add(appearance)

        lang_row = Adw.ComboRow(title=self._t("prefs_language"))
        lang_row.set_model(Gtk.StringList.new([self._t("prefs_lang_ar"), self._t("prefs_lang_en")]))
        lang_row.set_selected(0 if self._settings.language == "ar" else 1)
        lang_row.connect("notify::selected", self._on_lang_selected)
        appearance.add(lang_row)

        themes = ["system", "light", "dark"]
        theme_row = Adw.ComboRow(title=self._t("prefs_theme"))
        theme_row.set_model(
            Gtk.StringList.new(
                [
                    self._t("prefs_theme_system"),
                    self._t("prefs_theme_light"),
                    self._t("prefs_theme_dark"),
                ]
            )
        )
        theme_row.set_selected(themes.index(self._settings.theme))
        theme_row.connect("notify::selected", lambda r, _: self._on_theme_selected(themes[r.get_selected()]))
        appearance.add(theme_row)

        behavior = Adw.PreferencesGroup(title=self._t("prefs_behavior_group"))
        page.add(behavior)

        clip_row = Adw.SwitchRow(
            title=self._t("prefs_clipboard_watch"),
            subtitle=self._t("prefs_clipboard_watch_sub"),
        )
        clip_row.set_active(self._settings.clipboard_monitoring)
        clip_row.connect("notify::active", self._bind_bool("clipboard_monitoring"))
        behavior.add(clip_row)

        notif_row = Adw.SwitchRow(
            title=self._t("prefs_notifications"),
            subtitle=self._t("prefs_notifications_sub"),
        )
        notif_row.set_active(self._settings.desktop_notifications)
        notif_row.connect("notify::active", self._bind_bool("desktop_notifications"))
        behavior.add(notif_row)

    def _build_downloads_page(self) -> None:
        page = Adw.PreferencesPage(
            title=self._t("prefs_downloads_page"),
            icon_name="folder-download-symbolic",
        )
        self.add(page)

        folders = Adw.PreferencesGroup(title=self._t("prefs_folders_group"))
        page.add(folders)

        self._dl_dir_row = Adw.ActionRow(
            title=self._t("prefs_download_dir"),
            subtitle=self._settings.download_dir,
        )
        dl_btn = Gtk.Button(label=self._t("prefs_choose_folder"))
        dl_btn.set_valign(Gtk.Align.CENTER)
        dl_btn.connect("clicked", lambda *_: self._pick_folder("download_dir", self._dl_dir_row))
        self._dl_dir_row.add_suffix(dl_btn)
        folders.add(self._dl_dir_row)

        sep_audio_row = Adw.SwitchRow(
            title=self._t("prefs_separate_audio"),
            subtitle=self._t("prefs_separate_audio_sub"),
        )
        sep_audio_row.set_active(self._settings.separate_audio_dir)
        sep_audio_row.connect("notify::active", self._bind_bool("separate_audio_dir"))
        folders.add(sep_audio_row)

        self._audio_dir_row = Adw.ActionRow(
            title=self._t("prefs_audio_dir"),
            subtitle=self._settings.audio_dir,
        )
        audio_btn = Gtk.Button(label=self._t("prefs_choose_folder"))
        audio_btn.set_valign(Gtk.Align.CENTER)
        audio_btn.connect("clicked", lambda *_: self._pick_folder("audio_dir", self._audio_dir_row))
        self._audio_dir_row.add_suffix(audio_btn)
        folders.add(self._audio_dir_row)

        tpl_row = Adw.EntryRow(title=self._t("prefs_filename_template"))
        tpl_row.set_text(self._settings.filename_template)
        tpl_row.connect("changed", self._bind_str("filename_template", fallback="%(title)s.%(ext)s"))
        folders.add(tpl_row)

        playlist_folder_row = Adw.SwitchRow(
            title=self._t("prefs_playlist_folder"),
            subtitle=self._t("prefs_playlist_folder_sub"),
        )
        playlist_folder_row.set_active(self._settings.create_playlist_folder)
        playlist_folder_row.connect("notify::active", self._bind_bool("create_playlist_folder"))
        folders.add(playlist_folder_row)

        playlist_num_row = Adw.SwitchRow(
            title=self._t("prefs_playlist_numbering"),
            subtitle=self._t("prefs_playlist_numbering_sub"),
        )
        playlist_num_row.set_active(self._settings.number_playlist_items)
        playlist_num_row.connect("notify::active", self._bind_bool("number_playlist_items"))
        folders.add(playlist_num_row)

        quality = Adw.PreferencesGroup(title=self._t("prefs_quality_group"))
        page.add(quality)

        preset_row = Adw.ComboRow(title=self._t("prefs_default_preset"))
        preset_row.set_model(Gtk.StringList.new(preset_labels(self._t, self._settings)))
        p_idx = next(
            (i for i, (p, _) in enumerate(PRESET_CHOICES) if p.value == self._settings.default_preset),
            0,
        )
        preset_row.set_selected(p_idx)
        preset_row.connect(
            "notify::selected",
            lambda r, _: self._set_attr("default_preset", PRESET_CHOICES[r.get_selected()][0].value),
        )
        quality.add(preset_row)

        containers = ["mp4", "mkv"]
        cont_row = Adw.ComboRow(title=self._t("prefs_default_container"))
        cont_row.set_model(Gtk.StringList.new(["MP4", "MKV"]))
        if self._settings.default_container in containers:
            cont_row.set_selected(containers.index(self._settings.default_container))
        cont_row.connect(
            "notify::selected",
            lambda r, _: self._set_attr("default_container", containers[r.get_selected()]),
        )
        quality.add(cont_row)

        audio_formats = ["mp3", "m4a", "opus"]
        audio_fmt_row = Adw.ComboRow(
            title=self._t("prefs_default_audio_format"),
            subtitle=self._t("prefs_default_audio_format_sub"),
        )
        audio_fmt_row.set_model(Gtk.StringList.new(["MP3", "M4A", "Opus"]))
        if self._settings.default_audio_format in audio_formats:
            audio_fmt_row.set_selected(audio_formats.index(self._settings.default_audio_format))

        def on_audio_fmt_changed(row: Adw.ComboRow, _param: object) -> None:
            self._set_attr("default_audio_format", audio_formats[row.get_selected()])
            sel = preset_row.get_selected()
            preset_row.set_model(Gtk.StringList.new(preset_labels(self._t, self._settings)))
            preset_row.set_selected(sel)

        audio_fmt_row.connect("notify::selected", on_audio_fmt_changed)
        quality.add(audio_fmt_row)

        thumb_row = Adw.SwitchRow(title=self._t("prefs_embed_thumb"))
        thumb_row.set_active(self._settings.embed_thumbnail)
        thumb_row.connect("notify::active", self._bind_bool("embed_thumbnail"))
        quality.add(thumb_row)

        meta_row = Adw.SwitchRow(title=self._t("prefs_embed_meta"))
        meta_row.set_active(self._settings.embed_metadata)
        meta_row.connect("notify::active", self._bind_bool("embed_metadata"))
        quality.add(meta_row)

        subs_row = Adw.SwitchRow(title=self._t("prefs_subtitles"))
        subs_row.set_active(self._settings.default_subtitles)
        subs_row.connect("notify::active", self._bind_bool("default_subtitles"))
        quality.add(subs_row)

        SubtitleLanguageControls(
            group=quality,
            translator=self._t,
            primary=self._settings.primary_subtitle_lang,
            secondary=self._settings.secondary_subtitle_lang,
            download_both=self._settings.subtitle_download_both,
            allow_any=self._settings.subtitle_allow_any,
            on_primary_changed=lambda val: self._set_attr("primary_subtitle_lang", val),
            on_secondary_changed=lambda val: self._set_attr("secondary_subtitle_lang", val),
            on_both_changed=lambda val: self._set_attr("subtitle_download_both", val),
            on_allow_any_changed=lambda val: self._set_attr("subtitle_allow_any", val),
        )

        embed_subs_row = Adw.SwitchRow(
            title=self._t("prefs_embed_subs"),
            subtitle=self._t("prefs_embed_subs_sub"),
        )
        embed_subs_row.set_active(self._settings.embed_subtitles)
        quality.add(embed_subs_row)

        video_sub_formats = ["srt", "vtt", "ass", "lrc"]
        video_sub_fmt_row = Adw.ComboRow(title=self._t("prefs_video_sub_format"))
        video_sub_fmt_row.set_model(Gtk.StringList.new(["SRT", "VTT", "ASS", "LRC"]))
        if self._settings.video_subtitle_format in video_sub_formats:
            video_sub_fmt_row.set_selected(
                video_sub_formats.index(self._settings.video_subtitle_format)
            )
        video_sub_fmt_row.set_sensitive(not self._settings.embed_subtitles)
        video_sub_fmt_row.connect(
            "notify::selected",
            lambda r, _: self._set_attr(
                "video_subtitle_format", video_sub_formats[r.get_selected()]
            ),
        )
        quality.add(video_sub_fmt_row)

        def on_embed_subs_toggled(row: Adw.SwitchRow, _param: object) -> None:
            active = row.get_active()
            self._set_attr("embed_subtitles", active)
            video_sub_fmt_row.set_sensitive(not active)

        embed_subs_row.connect("notify::active", on_embed_subs_toggled)

        embed_audio_lyrics_row = Adw.SwitchRow(
            title=self._t("prefs_embed_audio_lyrics"),
            subtitle=self._t("prefs_embed_audio_lyrics_sub"),
        )
        embed_audio_lyrics_row.set_active(self._settings.embed_audio_lyrics)
        quality.add(embed_audio_lyrics_row)

        audio_sub_formats = ["lrc", "srt", "vtt", "ass"]
        audio_sub_fmt_row = Adw.ComboRow(
            title=self._t("prefs_audio_sub_format"),
            subtitle=self._t("prefs_audio_sub_format_sub"),
        )
        audio_sub_fmt_row.set_model(Gtk.StringList.new(["LRC", "SRT", "VTT", "ASS"]))
        if self._settings.audio_subtitle_format in audio_sub_formats:
            audio_sub_fmt_row.set_selected(
                audio_sub_formats.index(self._settings.audio_subtitle_format)
            )
        audio_sub_fmt_row.set_sensitive(not self._settings.embed_audio_lyrics)
        audio_sub_fmt_row.connect(
            "notify::selected",
            lambda r, _: self._set_attr(
                "audio_subtitle_format", audio_sub_formats[r.get_selected()]
            ),
        )
        quality.add(audio_sub_fmt_row)

        def on_embed_audio_lyrics_toggled(row: Adw.SwitchRow, _param: object) -> None:
            active = row.get_active()
            self._set_attr("embed_audio_lyrics", active)
            audio_sub_fmt_row.set_sensitive(not active)

        embed_audio_lyrics_row.connect("notify::active", on_embed_audio_lyrics_toggled)

        perf = Adw.PreferencesGroup(title=self._t("prefs_queue_group"))
        page.add(perf)

        conc_row = Adw.SpinRow.new_with_range(1, 6, 1)
        conc_row.set_title(self._t("prefs_max_concurrent"))
        conc_row.set_subtitle(self._t("prefs_max_concurrent_sub"))
        conc_row.set_value(self._settings.max_concurrent_downloads)
        conc_row.connect("notify::value", lambda r, _: self._set_attr("max_concurrent_downloads", int(r.get_value())))
        perf.add(conc_row)

        frag_row = Adw.SpinRow.new_with_range(1, 16, 1)
        frag_row.set_title(self._t("prefs_concurrent_fragments"))
        frag_row.set_subtitle(self._t("prefs_concurrent_fragments_sub"))
        frag_row.set_value(self._settings.concurrent_fragments)
        frag_row.connect("notify::value", lambda r, _: self._set_attr("concurrent_fragments", int(r.get_value())))
        perf.add(frag_row)

        mix_presets = ["25", "50", "100", "200", "400", "custom"]
        mix_row = Adw.ComboRow(
            title=self._t("prefs_mix_limit"),
            subtitle=self._t("prefs_mix_limit_sub"),
        )
        mix_row.set_model(
            Gtk.StringList.new(["25", "50", "100", "200", "400", self._t("prefs_mix_custom")])
        )
        if self._settings.mix_limit_preset in mix_presets:
            mix_row.set_selected(mix_presets.index(self._settings.mix_limit_preset))
        perf.add(mix_row)

        mix_custom_row = Adw.SpinRow.new_with_range(1, 500, 1)
        mix_custom_row.set_title(self._t("prefs_mix_custom_value"))
        mix_custom_row.set_subtitle(self._t("prefs_mix_custom_value_sub"))
        mix_custom_row.set_value(self._settings.mix_playlist_limit)
        mix_custom_row.set_visible(self._settings.mix_limit_preset == "custom")
        mix_custom_row.connect(
            "notify::value",
            lambda r, _: self._set_attr("mix_playlist_limit", int(r.get_value())),
        )
        perf.add(mix_custom_row)

        def on_mix_preset_changed(row: Adw.ComboRow, _param: object) -> None:
            chosen = mix_presets[row.get_selected()]
            self._set_attr("mix_limit_preset", chosen)
            mix_custom_row.set_visible(chosen == "custom")

        mix_row.connect("notify::selected", on_mix_preset_changed)

    def _build_network_page(self) -> None:
        page = Adw.PreferencesPage(
            title=self._t("prefs_network_page"),
            icon_name="network-workgroup-symbolic",
        )
        self.add(page)

        auth = Adw.PreferencesGroup(title=self._t("prefs_auth_group"))
        page.add(auth)

        labels = [
            self._t(tkey) if tkey else bname.capitalize()
            for bname, tkey in BROWSER_OPTIONS
        ]
        browser_row = Adw.ComboRow(
            title=self._t("prefs_cookies_browser"),
            subtitle=self._t("prefs_cookies_browser_sub"),
        )
        browser_row.set_model(Gtk.StringList.new(labels))
        b_idx = next(
            (i for i, (bname, _) in enumerate(BROWSER_OPTIONS) if bname == self._settings.cookies_browser),
            0,
        )
        browser_row.set_selected(b_idx)
        browser_row.connect(
            "notify::selected",
            lambda r, _: self._set_attr("cookies_browser", BROWSER_OPTIONS[r.get_selected()][0]),
        )
        auth.add(browser_row)

        net = Adw.PreferencesGroup(title=self._t("prefs_network_group"))
        page.add(net)

        speed_row = Adw.EntryRow(title=self._t("prefs_speed_limit"))
        speed_row.set_text(self._settings.speed_limit)
        speed_row.connect("changed", self._bind_str("speed_limit"))
        net.add(speed_row)

        proxy_row = Adw.EntryRow(title=self._t("prefs_proxy"))
        proxy_row.set_text(self._settings.proxy)
        proxy_row.connect("changed", self._bind_str("proxy"))
        net.add(proxy_row)

        adv = Adw.PreferencesGroup(title=self._t("prefs_advanced_group"))
        page.add(adv)

        flags_row = Adw.EntryRow(title=self._t("prefs_custom_args"))
        flags_row.set_text(self._settings.custom_ytdlp_args)
        flags_row.connect("changed", self._bind_str("custom_ytdlp_args"))
        adv.add(flags_row)

    def _bind_bool(self, attr: str):
        def handler(row: Adw.SwitchRow, _pspec: object) -> None:
            setattr(self._settings, attr, bool(row.get_active()))
            self._save()

        return handler

    def _bind_str(self, attr: str, fallback: str = ""):
        def handler(row: Adw.EntryRow) -> None:
            val = row.get_text().strip()
            setattr(self._settings, attr, val if val else fallback)
            self._save()

        return handler

    def _set_attr(self, attr: str, value: object) -> None:
        setattr(self._settings, attr, value)
        self._save()

    def _on_lang_selected(self, row: Adw.ComboRow, _pspec: object) -> None:
        if self._initializing:
            return
        lang = "ar" if row.get_selected() == 0 else "en"
        if lang != self._settings.language:
            self._settings.language = lang
            self._save()
            self.close()
            self._on_language_changed(lang)

    def _on_theme_selected(self, theme: str) -> None:
        if self._initializing:
            return
        self._settings.theme = theme
        self._save()
        self._on_theme_changed(theme)

    def _pick_folder(self, attr: str, row: Adw.ActionRow) -> None:
        dialog = Gtk.FileDialog()
        current = getattr(self._settings, attr)
        if current:
            dialog.set_initial_folder(Gio.File.new_for_path(current))

        def on_done(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                folder = dlg.select_folder_finish(res)
            except GLib.Error:
                return
            if folder and folder.get_path():
                path = folder.get_path()
                setattr(self._settings, attr, path)
                row.set_subtitle(path)
                self._save()

        dialog.select_folder(self._parent_window, None, on_done)
