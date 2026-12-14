"""AddDialogScanMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label

from gi.repository import Gtk, Adw, GLib, Gdk
import threading
import os
import urllib.request
from ..services.playlist_service import playlist_limit
from ..services.multi_url_service import parse_multi_urls
from ..services.file_service import FileService
from ..services.format_selector import (
    get_available_audio_formats,
    get_available_video_formats,
)
from ..ui.add_dialog_state import quick_quality_label
from ..ui.view_stack import set_stack_page_visible
from ..ui.download_options import download_options_from_settings
from ..utils import format_views


class AddDialogScanMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _ask_playlist_scope(self, url, *, quick=False):
        dialog = Adw.AlertDialog.new(
            _('الرابط يحتوي على فيديو من قائمة تشغيل'),
            _('هل تريد تنزيل هذا الفيديو فقط أم تنزيل قائمة التشغيل بالكامل؟'),
        )
        dialog.add_response("cancel", _('إلغاء'))
        dialog.add_response("video_only", _('هذا الفيديو فقط'))
        dialog.add_response("entire_playlist", _('القائمة بالكامل'))
        dialog.set_default_response("video_only")
        dialog.set_close_response("cancel")

        def response(_dialog, choice):
            if choice == "video_only":
                if quick:
                    self._do_quick_download([url])
                else:
                    self._start_fetch(url, allow_playlist=False)
            elif choice == "entire_playlist":
                self._start_playlist_fetch(url, quick_options=self._quick_options() if quick else None)

        dialog.connect("response", response)
        dialog.present(self)

    def _start_playlist_fetch(self, url, *, quick_options=None):
        self._playlist_quick_options = dict(quick_options) if quick_options else None
        self._reset_playlist_rows()
        self._start_fetch(url, allow_playlist=True, quick_options=quick_options)

    def _reset_playlist_rows(self):
        self.playlist_entries = []
        self.selected_playlist_ids.clear()
        self.playlist_rows.clear()
        while (row := self.playlist_list_box.get_row_at_index(0)) is not None:
            self.playlist_list_box.remove(row)
        self.playlist_count_label.set_text(_('جاري جلب عناصر القائمة...'))

    def _append_playlist_entry(self, entry):
        if self._closed or not isinstance(entry, dict):
            return False
        key = f"{entry.get('playlist_index', len(self.playlist_entries) + 1)}:{entry.get('id') or entry.get('url')}"
        if key in self.playlist_rows:
            return False
        item = dict(entry)
        item["selection_key"] = key
        self.playlist_entries.append(item)
        self.selected_playlist_ids.add(key)

        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_selectable(False)
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_box.set_margin_top(6)
        row_box.set_margin_bottom(6)
        row_box.set_margin_start(8)
        row_box.set_margin_end(8)

        check = Gtk.CheckButton()
        check.set_active(True)
        check.connect("toggled", self._on_playlist_entry_toggled, key)
        check.set_valign(Gtk.Align.CENTER)
        row_box.append(check)

        image = Gtk.Image.new_from_icon_name("video-x-generic-symbolic")
        image.set_pixel_size(42)
        image.set_size_request(72, 42)
        row_box.append(image)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        text_box.set_hexpand(True)
        title = Gtk.Label(label=item.get("title") or _('فيديو بدون عنوان'))
        align_label(title)
        title.set_wrap(True)
        title.set_ellipsize(3)
        title.set_max_width_chars(48)
        text_box.append(title)
        meta = []
        duration = int(item.get("duration") or 0)
        if duration:
            minutes, seconds = divmod(duration, 60)
            meta.append(f"{minutes}:{seconds:02d}")
        if item.get("uploader"):
            meta.append(str(item["uploader"]))
        if item.get("upload_date"):
            meta.append(str(item["upload_date"]))
        if item.get("view_count"):
            meta.append(format_views(item["view_count"]))
        meta_label = Gtk.Label(label="  •  ".join(meta) if meta else "")
        align_label(meta_label)
        meta_label.add_css_class("dim-label")
        meta_label.add_css_class("caption")
        text_box.append(meta_label)
        row_box.append(text_box)
        row.set_child(row_box)
        self.playlist_list_box.append(row)
        self.playlist_rows[key] = {"row": row, "check": check, "image": image}
        self.playlist_count_label.set_text(f"{len(self.playlist_entries)}{_(' فيديو متاح')}")

        thumbnail_url = item.get("thumbnail_url")
        if thumbnail_url.startswith(("http://", "https://")):
            threading.Thread(
                target=self._fetch_playlist_thumbnail,
                args=(key, thumbnail_url),
                name=f"ahs-playlist-thumb-{len(self.playlist_entries)}",
                daemon=True,
            ).start()
        return False

    def _on_playlist_entry_toggled(self, check, key):
        if check.get_active():
            self.selected_playlist_ids.add(key)
        else:
            self.selected_playlist_ids.discard(key)
        self._update_playlist_selection_count()

    def _set_playlist_selection(self, selected):
        for key, widgets in tuple(self.playlist_rows.items()):
            widgets["check"].set_active(bool(selected))
        self._update_playlist_selection_count()

    def _update_playlist_selection_count(self):
        selected = len(self.selected_playlist_ids)
        total = len(self.playlist_entries)
        self.playlist_count_label.set_text(f"{_('تم تحديد ')}{selected}{_(' من ')}{total}{_(' فيديو متاح')}")

    def _fetch_playlist_thumbnail(self, key, url):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=6) as response:
                image_bytes = response.read(512 * 1024 + 1)
            if not image_bytes or len(image_bytes) > 512 * 1024:
                return
            GLib.idle_add(self._apply_playlist_thumbnail, key, image_bytes)
        except Exception:
            return

    def _apply_playlist_thumbnail(self, key, image_bytes):
        widgets = self.playlist_rows.get(key)
        if not widgets:
            return False
        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(image_bytes))
            widgets["image"].set_from_paintable(texture)
        except Exception:
            pass
        return False

    def _fetch_playlist_header_thumbnail(self, url):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=6) as response:
                image_bytes = response.read(2 * 1024 * 1024 + 1)
            if image_bytes and len(image_bytes) <= 2 * 1024 * 1024:
                GLib.idle_add(self._apply_playlist_header_thumbnail, image_bytes)
        except Exception:
            return

    def _apply_playlist_header_thumbnail(self, image_bytes):
        if self._closed:
            return False
        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(image_bytes))
            self.result_thumb.set_paintable(texture)
        except Exception:
            pass
        return False

    def _submit_playlist_tasks(self, base_directory, *, quick_options=None):
        data = self.fetched_data or {}
        entries = [
            entry for entry in self.playlist_entries
            if entry.get("selection_key") in self.selected_playlist_ids
        ]
        if not entries:
            self._toast(_('حدد فيديو واحدًا على الأقل'))
            return

        folder_name = FileService.sanitize_stem(data.get("title") or "Playlist", fallback="Playlist")
        playlist_dir = os.path.join(base_directory, folder_name)
        playlist_settings = self.main_window.config
        smart_settings = {
            "enabled": bool(playlist_settings.get("playlist_smart_subtitles", False)),
            "primary_language": playlist_settings.get("playlist_primary_language", "ar"),
            "secondary_language": playlist_settings.get("playlist_secondary_language", "en"),
            "allow_any_language": bool(playlist_settings.get("playlist_allow_any_language", False)),
            "embed": bool(playlist_settings.get("playlist_subtitle_embed", False)),
            "format": playlist_settings.get("playlist_subtitle_format", "srt"),
        }
        requested_height = None
        format_str = "bestvideo+bestaudio/best"
        format_label = _('أفضل جودة متاحة')
        convert_audio = False
        task_options = {}
        if quick_options:
            format_str = quick_options["format_str"]
            format_label = quick_options["format_label"]
            convert_audio = bool(quick_options["convert_audio"])
            task_options.update({
                "quick_download": True,
                "max_video_height": quick_options.get("max_video_height"),
                "quick_video_quality": quick_options.get("quick_video_quality"),
                "quick_audio_quality": quick_options.get("quick_audio_quality"),
                "audio_format": quick_options.get("audio_format"),
            })
        else:
            video_index = self.playlist_video_quality_row.get_selected()
            audio_index = self.playlist_audio_quality_row.get_selected()
            video_quality = (
                self.playlist_video_quality_values[video_index]
                if video_index != Gtk.INVALID_LIST_POSITION
                and video_index < len(self.playlist_video_quality_values)
                else "best"
            )
            audio_quality = (
                self.playlist_audio_quality_values[audio_index]
                if audio_index != Gtk.INVALID_LIST_POSITION
                and audio_index < len(self.playlist_audio_quality_values)
                else "best"
            )
            task_options.update({
                "playlist_video_quality": video_quality,
                "playlist_audio_quality": audio_quality,
            })
            format_label = (
                f"{_('جودة الفيديو')}: {quick_quality_label(video_quality)} — "
                f"{_('جودة الصوت')}: {quick_quality_label(audio_quality)}"
            )

        if not quick_options:
            advanced_options = self._read_advanced_options(self.advanced_controls)
            task_options.update(advanced_options)
            task_options["prefer_mp4"] = bool(
                playlist_settings.get("prefer_mp4", True)
            )
            smart_settings["embed"] = advanced_options["embed_subtitles"]
            smart_settings["format"] = advanced_options["subtitle_format"]
        task_options.update({
            "playlist_item": True,
            "output_kind": quick_options.get("output_kind", "video") if quick_options else "video",
            "playlist_id": data.get("playlist_id") or "",
            "playlist_name": data.get("title") or "Playlist",
            "playlist_index": 0,
            "requested_playlist_height": requested_height,
            "smart_subtitles": smart_settings if not quick_options else {"enabled": False},
            "playlist_subtitle_embed": smart_settings["embed"],
            "playlist_subtitle_format": smart_settings["format"],
        })
        for entry in entries:
            item_options = dict(task_options)
            item_options["playlist_index"] = int(entry.get("playlist_index") or 0)
            self.on_add(
                entry["url"], format_str, format_label, entry.get("title", ""),
                convert_audio, [], playlist_dir, entry.get("thumbnail_url") or "", None,
                item_options,
            )
        if quick_options:
            self.close()
        else:
            self.close()

    def _do_quick_download(self, urls):
        urls = list(parse_multi_urls(urls))
        if not urls:
            self._toast(_('لا توجد روابط صالحة'))
            return

        quick_options = self._quick_options()
        format_str = quick_options["format_str"]
        format_label = quick_options["format_label"]
        convert_audio = bool(quick_options["convert_audio"])
        task_options = {
            "quick_download": True,
            "output_kind": quick_options.get("output_kind", "video"),
        }
        for key in (
            "audio_format", "quick_video_quality", "quick_audio_quality",
            "max_video_height",
        ):
            if key in quick_options:
                task_options[key] = quick_options[key]

        def submit_to_directory(dl_dir):
            for url in urls:
                self.on_add(
                    url, format_str, format_label, "",
                    convert_audio, [], dl_dir, "", None, task_options,
                )
            self.close()

        chooser_title = (
            _('اختر مجلد حفظ هذا التحميل')
            if len(urls) == 1 else _('اختر مجلد حفظ هذه التحميلات')
        )
        self._choose_multi_download_dir(chooser_title, submit_to_directory)

    def _start_fetch(self, url, *, allow_playlist=False, quick_options=None):
        # A stale playlist tab must not carry over to a new single-video scan.
        set_stack_page_visible(self.results_stack, self.playlist_page, False)
        self.loading_label.set_text(_('جاري فحص الرابط...'))
        self._active_fetch_url = str(url or "")
        self._playlist_quick_options = dict(quick_options) if quick_options else None
        self.header.set_title_widget(
            Adw.WindowTitle(title=_('جاري الفحص...'), subtitle="")
        )
        self.main_stack.set_visible_child_name("loading")
        self.loading_spinner.start()
        threading.Thread(
            target=self._fetch_thread,
            args=(url, allow_playlist, quick_options),
            daemon=True,
        ).start()

    def _fetch_thread(self, url, allow_playlist=False, quick_options=None):
        try:
            on_entry = None
            if allow_playlist:
                on_entry = lambda entry: GLib.idle_add(self._append_playlist_entry, entry)
            scan_result = self.scan_service.scan(
                url,
                allow_playlist=allow_playlist,
                mix_limit=playlist_limit(self.main_window.config),
                on_playlist_entry=on_entry,
            )
            if scan_result.is_playlist:
                info = scan_result.info
                playlist_thumbnail = str(info.get("thumbnail") or "")
                if not playlist_thumbnail:
                    playlist_thumbnails = [
                        item for item in (info.get("thumbnails") or [])
                        if isinstance(item, dict) and item.get("url")
                    ]
                    if playlist_thumbnails:
                        playlist_thumbnail = str(max(
                            playlist_thumbnails,
                            key=lambda item: int(item.get("width") or 0),
                        ).get("url") or "")
                data = {
                    "is_playlist": True,
                    "title": str(info.get("title") or "Playlist"),
                    "uploader": str(info.get("uploader") or info.get("channel") or info.get("playlist_uploader") or ""),
                    "thumbnail_url": playlist_thumbnail,
                    "playlist_id": str(info.get("id") or info.get("playlist_id") or ""),
                    "playlist_count": scan_result.playlist_count,
                    "available_count": scan_result.available_count,
                    "is_mix": scan_result.is_mix,
                    "url": url,
                }
                GLib.idle_add(self._on_playlist_fetch_done, data, quick_options)
                return

            info = scan_result.info
            subtitles = {}
            for track in scan_result.subtitle_tracks:
                key = track.language if track.kind == "manual" else f"{track.language} (auto)"
                subtitles.setdefault(key, []).append({"ext": track.extension, "url": track.url})

            video_formats = get_available_video_formats(info)
            audio_formats = get_available_audio_formats(info)
            thumb_bytes = None
            thumbs = info.get("thumbnails") or []
            if not thumbs and info.get("thumbnail"):
                thumbs = [{"url": info["thumbnail"]}]
            thumbs = sorted(
                [t for t in thumbs if t.get("url")],
                key=lambda t: (t.get("width") or 0),
                reverse=True,
            )
            thumbnail_url = ""
            for thumbnail in thumbs[:3]:
                try:
                    request = urllib.request.Request(
                        thumbnail["url"], headers={"User-Agent": "Mozilla/5.0"}
                    )
                    with urllib.request.urlopen(request, timeout=6) as response:
                        thumb_bytes = response.read(2 * 1024 * 1024 + 1)
                    if len(thumb_bytes) > 2 * 1024 * 1024:
                        thumb_bytes = None
                        continue
                    thumbnail_url = thumbnail["url"]
                    break
                except Exception:
                    continue

            data = {
                "title": info.get("title") or "",
                "duration": info.get("duration") or 0,
                "uploader": info.get("uploader") or info.get("channel") or "",
                "upload_date": info.get("upload_date") or "",
                "view_count": info.get("view_count") or 0,
                "video_formats": video_formats,
                "audio_formats": audio_formats,
                "subtitles": subtitles,
                "thumb_bytes": thumb_bytes,
                "thumbnail_url": thumbnail_url,
                "url": url,
            }
            GLib.idle_add(self._on_fetch_done, data)
        except Exception as e:
            GLib.idle_add(self._on_fetch_error, str(e))

    def _on_playlist_fetch_done(self, data, quick_options=None):
        if self._closed:
            return False
        self.loading_spinner.stop()
        self.fetched_data = data
        self.result_file_group.set_visible(False)
        self.result_media_format_group.set_visible(False)
        self.result_format_group.set_visible(True)
        if quick_options:
            if not self.playlist_entries:
                self.main_stack.set_visible_child_name("input")
                self.header.set_title_widget(
                    Adw.WindowTitle(title=_('تحميل جديد'), subtitle="")
                )
                self._playlist_quick_options = None
                self._toast(_('لم يتم العثور على فيديوهات متاحة في القائمة'))
                return False
            def return_to_input():
                self._playlist_quick_options = None
                self.header.set_title_widget(
                    Adw.WindowTitle(title=_('تحميل جديد'), subtitle="")
                )
                self.main_stack.set_visible_child_name("input")

            self._choose_multi_download_dir(
                _('اختر مجلد حفظ هذه التحميلات'),
                lambda folder: self._submit_playlist_tasks(folder, quick_options=quick_options),
                on_cancel=return_to_input,
            )
            return False

        set_stack_page_visible(self.results_stack, self.playlist_page, True)
        self.result_title.set_text(data.get("title") or _('قائمة تشغيل'))
        self.result_duration.set_text(_('قائمة تشغيل'))
        self._set_placeholder_thumb()
        if data.get("thumbnail_url"):
            threading.Thread(
                target=self._fetch_playlist_header_thumbnail,
                args=(data["thumbnail_url"],),
                name="ahs-playlist-header-thumb",
                daemon=True,
            ).start()
        self.channel_value.set_text(data.get("uploader") or "—")
        self.date_value.set_text(_('YouTube Mix ديناميكية') if data.get("is_mix") else _('قائمة تشغيل'))
        self.views_value.set_text(f"{data.get('available_count', 0)}{_(' فيديو متاح')}")
        self.formats = []
        self.result_mp3_check.set_visible(False)
        self.playlist_video_quality_row.set_selected(0)
        self.playlist_audio_quality_row.set_selected(0)
        self.result_mp3_check.set_visible(False)
        playlist_advanced_defaults = download_options_from_settings(self.main_window.config)
        playlist_advanced_defaults["embed_subtitles"] = bool(
            self.main_window.config.get("playlist_subtitle_embed", False)
        )
        playlist_advanced_defaults["subtitle_format"] = str(
            self.main_window.config.get("playlist_subtitle_format", "srt")
        )
        self._set_advanced_options(self.advanced_controls, playlist_advanced_defaults)
        self.subs_group.set_sensitive(True)
        self.advanced_controls["embed_subtitles"].set_sensitive(True)
        self._populate_subtitles({})
        self.subs_status.set_text(
            _('سيتم فحص ترجمة كل فيديو عند بدء تنزيله وفق إعدادات الترجمة الذكية في قسم قوائم التشغيل')
        )
        self._navigate_to_results()
        self.results_stack.set_visible_child_name("playlist_contents")
        self._update_playlist_selection_count()
        return False

    def _on_fetch_error(self, error):
        if self._closed:
            return False
        if self.initial_url and not self._redownload_failure_recorded:
            self._redownload_failure_recorded = True
            failed_url = getattr(self, "_active_fetch_url", self.initial_url)
            self.main_window._record_redownload_failure(failed_url, error)
        self.loading_spinner.stop()
        self.main_stack.set_visible_child_name("input")
        self.header.set_title_widget(
            Adw.WindowTitle(title=_('تحميل جديد'), subtitle="")
        )
        self._toast(f"{error[:120]}")
        return False

    def _on_fetch_done(self, data):
        if self._closed:
            return False
        self.loading_spinner.stop()
        set_stack_page_visible(self.results_stack, self.playlist_page, False)
        self.fetched_data = data
        self.selected_subtitles = set()
        self.result_file_group.set_visible(True)
        self.result_media_format_group.set_visible(True)
        self.result_format_group.set_visible(False)
        self._set_advanced_options(
            self.advanced_controls,
            download_options_from_settings(self.main_window.config),
        )

        # الصورة
        if data.get("thumb_bytes"):
            try:
                tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data["thumb_bytes"]))
                self.result_thumb.set_paintable(tex)
            except Exception:
                self._set_placeholder_thumb()
        else:
            self._set_placeholder_thumb()

        # العنوان
        self.result_title.set_text(data.get("title") or "")

        # المدة
        dur = data.get("duration") or 0
        if dur:
            m, s = divmod(int(dur), 60)
            h, m = divmod(m, 60)
            if h:
                self.result_duration.set_text(f"{h}:{m:02d}:{s:02d}")
            else:
                self.result_duration.set_text(f"{m}:{s:02d}")
        else:
            self.result_duration.set_text("")

        # بيانات
        self.channel_value.set_text(data.get("uploader") or "—")

        date = data.get("upload_date") or ""
        if len(date) == 8:
            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        self.date_value.set_text(date or "—")

        self.views_value.set_text(format_views(data.get("view_count")))

        # Exact video/audio source formats.  Each format remains independent,
        # including multiple codecs or FPS variants at the same resolution.
        self._populate_media_format_choices(
            data.get("video_formats") or (),
            data.get("audio_formats") or (),
        )
        self.result_filename_row.set_text(data.get("title") or "")
        self.result_folder_entry.set_text(str(self._get_download_dir() or ""))
        self._result_directory_user_modified = False

        # الترجمة
        self._populate_subtitles(data.get("subtitles") or {})

        # عرض
        self._navigate_to_results()
        return False
