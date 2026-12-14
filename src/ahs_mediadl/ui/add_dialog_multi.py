"""AddDialogMultiMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label

from gi.repository import Gtk, Adw, GLib, Gio, Gdk
import threading
import uuid
import urllib.request
from ..services.multi_url_service import parse_multi_urls
from ..services.format_selector import build_video_selector, select_nearest_video_format
from .settings import QUICK_VIDEO_HEIGHTS
from ..ui.preferences import clear_tracked_rows
from ..ui.download_options import download_options_from_settings
from ..utils import format_views, build_format_list, lang_display_name


class AddDialogMultiMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _build_multi_results_page(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.set_margin_top(10)
        outer.set_margin_bottom(8)
        outer.set_margin_start(12)
        outer.set_margin_end(12)

        self.multi_status_label = Gtk.Label(label=_('جاري فحص الروابط...'))
        align_label(self.multi_status_label)
        self.multi_status_label.add_css_class("dim-label")
        outer.append(self.multi_status_label)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        controls.set_homogeneous(False)
        self.multi_select_all_button = Gtk.Button(label=_('تحديد الكل'))
        self.multi_select_all_button.connect("clicked", lambda *_: self._set_multi_selection(True))
        controls.append(self.multi_select_all_button)
        self.multi_clear_selection_button = Gtk.Button(label=_('إلغاء التحديد'))
        self.multi_clear_selection_button.connect("clicked", lambda *_: self._set_multi_selection(False))
        controls.append(self.multi_clear_selection_button)
        outer.append(controls)

        quality_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        quality_label = Gtk.Label(label=_('الجودة الموحدة'))
        align_label(quality_label)
        quality_row.append(quality_label)
        quality_labels = [_('أفضل جودة')] + [f"{height}p" for height in QUICK_VIDEO_HEIGHTS]
        self.multi_quality_dropdown = Gtk.DropDown.new_from_strings(quality_labels)
        self.multi_quality_dropdown.set_selected(0)
        self.multi_quality_dropdown.set_hexpand(True)
        self.multi_quality_dropdown.connect("notify::selected", self._on_multi_global_quality_changed)
        quality_row.append(self.multi_quality_dropdown)
        outer.append(quality_row)

        platform_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        platform_label = Gtk.Label(label=_('المنصة'))
        align_label(platform_label)
        platform_row.append(platform_label)
        self.multi_platform_dropdown = Gtk.DropDown.new_from_strings([_('كل المنصات')])
        self.multi_platform_dropdown.set_hexpand(True)
        self.multi_platform_dropdown.connect("notify::selected", self._on_multi_platform_filter_changed)
        platform_row.append(self.multi_platform_dropdown)
        outer.append(platform_row)

        self.multi_advanced_expander = Gtk.Expander(label=_('خيارات متقدمة مشتركة لكل الروابط'))
        advanced_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        multi_advanced_group, self.multi_advanced_controls = self._build_advanced_options_group(
            _('الإعدادات المشتركة')
        )
        advanced_panel.append(multi_advanced_group)
        self.multi_subtitle_group = Adw.PreferencesGroup()
        self.multi_subtitle_group.set_title(_('لغات الترجمة (اختياري)'))
        self.multi_subtitle_group.set_description(
            _('اترك اللغات دون تحديد لعدم تنزيل ترجمة. سيُستخدم الاختيار فقط مع الفيديوهات التي توفر اللغة.')
        )
        advanced_panel.append(self.multi_subtitle_group)
        self.multi_advanced_expander.set_child(advanced_panel)
        outer.append(self.multi_advanced_expander)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self.multi_list_box = Gtk.ListBox()
        self.multi_list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.multi_list_box.add_css_class("boxed-list")
        scroll.set_child(self.multi_list_box)
        outer.append(scroll)

        self.multi_download_selected_button = Gtk.Button(label=_('تحميل الكل'))
        self.multi_download_selected_button.add_css_class("suggested-action")
        self.multi_download_selected_button.add_css_class("pill")
        self.multi_download_selected_button.set_halign(Gtk.Align.CENTER)
        self.multi_download_selected_button.set_size_request(260, -1)
        self.multi_download_selected_button.connect("clicked", self._on_multi_bulk_download)
        outer.append(self.multi_download_selected_button)
        self.main_stack.add_named(outer, "multi_results")

    def _start_multi_fetch(self, urls):
        urls = list(parse_multi_urls(urls))
        if not urls:
            self._toast(_('لم يتم العثور على روابط جديدة'))
            return
        self._multi_cancel_event.set()
        self._multi_cancel_event = threading.Event()
        self._multi_generation += 1
        generation = self._multi_generation
        self.multi_results = []
        self.multi_rows.clear()
        self.multi_selected_ids.clear()
        self.multi_selected_subtitles.clear()
        clear_tracked_rows(self.multi_subtitle_group, self._multi_subtitle_rows)
        self._multi_subtitle_row_map.clear()
        self._set_advanced_options(
            self.multi_advanced_controls,
            download_options_from_settings(self.main_window.config),
        )
        self._multi_platform_filter = _('كل المنصات')
        while (row := self.multi_list_box.get_row_at_index(0)) is not None:
            self.multi_list_box.remove(row)
        self.multi_quality_dropdown.set_selected(0)
        self._set_multi_platform_model([_('كل المنصات')])
        self.multi_status_label.set_text(f"{_('جاري فحص ')}{len(urls)}{_(' رابطًا...')}")
        self.multi_download_selected_button.set_sensitive(False)
        self.loading_label.set_text(f"{_('جاري فحص ')}{len(urls)}{_(' رابطًا؛ الروابط من المنصة نفسها تُفحص بالتتابع')}")
        self.header.set_title_widget(Adw.WindowTitle(title=_('جاري فحص الروابط...'), subtitle=""))
        self.main_stack.set_visible_child_name("loading")
        self.loading_spinner.start()
        threading.Thread(
            target=self._multi_fetch_thread,
            args=(urls, generation, self._multi_cancel_event),
            name="ahs-multi-url-scan",
            daemon=True,
        ).start()

    def _multi_fetch_thread(self, urls, generation, cancel_event):
        try:
            results = self.multi_scan_service.scan_many(
                urls,
                on_result=lambda item: GLib.idle_add(self._append_multi_result, generation, item),
                cancel_event=cancel_event,
            )
            if not cancel_event.is_set():
                GLib.idle_add(self._on_multi_fetch_done, generation, len(urls), len(results))
        except Exception as exc:
            GLib.idle_add(self._on_multi_scan_fatal_error, generation, str(exc))

    def _on_multi_scan_fatal_error(self, generation, error):
        if self._closed or generation != self._multi_generation:
            return False
        self.loading_spinner.stop()
        self.main_stack.set_visible_child_name("input")
        self.header.set_title_widget(Adw.WindowTitle(title=_('تحميل جديد'), subtitle=""))
        self._toast(f"{_('تعذر بدء فحص الروابط: ')}{str(error)[:140]}")
        return False

    def _append_multi_result(self, generation, result):
        if self._closed or generation != self._multi_generation:
            return False
        item_id = str(uuid.uuid4())
        info = dict(result.info or {})
        formats = build_format_list(
            info, prefer_mp4=self.main_window.config.get("prefer_mp4", True)
        ) if result.success else []
        video_formats = [entry for entry in formats if entry.get("height")]
        audio_formats = [entry for entry in formats if entry.get("abr") is not None]
        item = {
            "id": item_id,
            "index": result.index,
            "url": result.url,
            "success": bool(result.success),
            "error": result.error,
            "info": info,
            "formats": formats,
            "video_formats": video_formats,
            "audio_formats": audio_formats,
            "title": str(info.get("title") or _('فيديو بدون عنوان')),
            "platform_key": result.platform_key,
            "platform_name": result.platform_name,
            "uploader": str(info.get("uploader") or info.get("channel") or ""),
            "username": str(info.get("uploader_id") or info.get("channel_id") or ""),
            "duration": info.get("duration") or 0,
            "upload_date": str(info.get("upload_date") or ""),
            "view_count": info.get("view_count") or 0,
            "description": str(info.get("description") or ""),
            "channel_url": str(info.get("channel_url") or info.get("uploader_url") or ""),
            "webpage_url": str(info.get("webpage_url") or result.url),
            "thumbnail_url": str(info.get("thumbnail") or ""),
            "selected": bool(result.success and (video_formats or audio_formats)),
            "quality_override": False,
            "quality_height": self._multi_quality_height(self.multi_quality_dropdown.get_selected()),
            "download_state": "",
        }
        if result.success and not (video_formats or audio_formats):
            item["success"] = False
            item["error"] = _('لم يتم العثور على صيغة فيديو أو صوت قابلة للتحميل')
        self.multi_results.append(item)
        if item["selected"]:
            self.multi_selected_ids.add(item_id)
        self._create_multi_result_row(item)
        self._update_multi_subtitle_languages(info)
        self._refresh_multi_platform_model()
        self._apply_multi_platform_filter()
        self._update_multi_selection_status()
        return False

    def _create_multi_result_row(self, item):
        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_selectable(False)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_margin_top(8)
        card.set_margin_bottom(8)
        card.set_margin_start(8)
        card.set_margin_end(8)

        headline = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        check = Gtk.CheckButton()
        check.set_valign(Gtk.Align.CENTER)
        check.set_active(bool(item["selected"]))
        check.set_sensitive(bool(item["success"]))
        check.connect("toggled", self._on_multi_item_toggled, item["id"])
        headline.append(check)

        picture = Gtk.Picture()
        picture.set_size_request(112, 68)
        picture.set_can_shrink(True)
        picture.set_content_fit(Gtk.ContentFit.COVER)
        picture.set_paintable(self._multi_default_paintable())
        headline.append(picture)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_box.set_hexpand(True)
        title = Gtk.Label(label=item["title"])
        align_label(title)
        title.set_wrap(True)
        title.set_ellipsize(3)
        title.set_max_width_chars(52)
        text_box.append(title)
        metadata = []
        if item["uploader"]:
            metadata.append(item["uploader"])
        metadata.append(item["platform_name"])
        date = item["upload_date"]
        if len(date) == 8 and date.isdigit():
            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        if date:
            metadata.append(date)
        if item["duration"]:
            metadata.append(self._format_multi_duration(item["duration"]))
        text_label = Gtk.Label(label=" • ".join(metadata))
        align_label(text_label)
        text_label.set_wrap(True)
        text_label.add_css_class("dim-label")
        text_label.add_css_class("caption")
        text_box.append(text_label)
        headline.append(text_box)
        card.append(headline)

        if item["success"]:
            action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            quality = Gtk.DropDown.new_from_strings(
                [_('أفضل جودة')] + [f"{height}p" for height in QUICK_VIDEO_HEIGHTS]
            )
            quality.set_hexpand(True)
            quality.set_selected(self._multi_quality_index(item.get("quality_height")))
            quality.connect("notify::selected", self._on_multi_item_quality_changed, item["id"])
            action_row.append(quality)
            download = Gtk.Button(label=_('تحميل'))
            download.connect("clicked", self._on_multi_item_download, item["id"])
            action_row.append(download)
            remove = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            remove.set_tooltip_text(_('إزالة الرابط من النتائج'))
            remove.connect("clicked", self._on_multi_item_remove, item["id"])
            action_row.append(remove)
            card.append(action_row)
        else:
            failure = Gtk.Label(label=f"{_('فشل الفحص: ')}{item['error'][:180]}")
            align_label(failure)
            failure.set_wrap(True)
            failure.add_css_class("error")
            card.append(failure)
            remove = Gtk.Button(label=_('إزالة'))
            remove.set_halign(Gtk.Align.END)
            remove.connect("clicked", self._on_multi_item_remove, item["id"])
            card.append(remove)
            quality = None
            download = None

        expander = Gtk.Expander(label=_('تفاصيل الفيديو'))
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        details.set_margin_start(8)
        details.set_margin_end(8)
        details_picture = Gtk.Picture()
        details_picture.set_size_request(260, 146)
        details_picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        details_picture.set_can_shrink(True)
        details_picture.set_paintable(self._multi_default_paintable())
        details.append(details_picture)
        detail_values = [
            (_('اسم المستخدم'), item["username"]),
            (_('المدة'), self._format_multi_duration(item["duration"]) if item["duration"] else ""),
            (_('تاريخ النشر'), date),
            (_('المشاهدات'), format_views(item["view_count"])),
            (_('الوصف'), item["description"]),
        ]
        for label_text, value in detail_values:
            if not value:
                continue
            label = Gtk.Label(label=f"{label_text}: {value}")
            align_label(label)
            label.set_wrap(True)
            label.set_selectable(True)
            details.append(label)
        if item["channel_url"].startswith(("http://", "https://")):
            details.append(Gtk.LinkButton.new_with_label(item["channel_url"], _('فتح القناة')))
        if item["webpage_url"].startswith(("http://", "https://")):
            details.append(Gtk.LinkButton.new_with_label(item["webpage_url"], _('فتح الفيديو')))
        expander.set_child(details)
        card.append(expander)
        row.set_child(card)
        self.multi_list_box.append(row)
        self.multi_rows[item["id"]] = {
            "item": item,
            "row": row,
            "check": check,
            "picture": picture,
            "details_picture": details_picture,
            "quality": quality,
            "download": download,
        }

        thumbnail_url = item["thumbnail_url"]
        if item["success"] and thumbnail_url.startswith(("http://", "https://")):
            threading.Thread(
                target=self._fetch_multi_thumbnail,
                args=(item["id"], thumbnail_url),
                name=f"ahs-multi-thumb-{item['id'][:8]}",
                daemon=True,
            ).start()

    def _update_multi_subtitle_languages(self, info):
        manual = info.get("subtitles") or {}
        automatic = info.get("automatic_captions") or {}
        candidates = [(str(code), False) for code in manual]
        candidates.extend((f"{code} (auto)", True) for code in automatic)
        for language_key, is_automatic in candidates:
            if language_key in self._multi_subtitle_row_map:
                continue
            row = Adw.SwitchRow()
            code = language_key.removesuffix(" (auto)")
            row.set_title(lang_display_name(code))
            row.set_subtitle(_('ترجمة تلقائية أصلية') if is_automatic else _('ترجمة يدوية'))
            row.connect("notify::active", self._on_multi_subtitle_toggled, language_key)
            self.multi_subtitle_group.add(row)
            self._multi_subtitle_rows.append(row)
            self._multi_subtitle_row_map[language_key] = row

    def _on_multi_subtitle_toggled(self, row, _pspec, language_key):
        if row.get_active():
            self.multi_selected_subtitles.add(language_key)
        else:
            self.multi_selected_subtitles.discard(language_key)

    @staticmethod
    def _format_multi_duration(value):
        try:
            seconds = max(0, int(value))
        except (TypeError, ValueError):
            return ""
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"

    def _multi_default_paintable(self):
        try:
            return Gtk.IconTheme.get_for_display(self.get_display()).lookup_icon(
                "video-x-generic-symbolic", None, 64, 1, Gtk.TextDirection.NONE, 0
            )
        except Exception:
            return None

    def _fetch_multi_thumbnail(self, item_id, url):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=6) as response:
                data = response.read(1024 * 1024 + 1)
            if data and len(data) <= 1024 * 1024:
                GLib.idle_add(self._apply_multi_thumbnail, item_id, data)
        except Exception:
            return

    def _apply_multi_thumbnail(self, item_id, data):
        widgets = self.multi_rows.get(item_id)
        if not widgets or self._closed:
            return False
        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            widgets["picture"].set_paintable(texture)
            widgets["details_picture"].set_paintable(texture)
        except Exception:
            pass
        return False

    def _on_multi_item_toggled(self, check, item_id):
        item = self._multi_find_item(item_id)
        if not item:
            return
        item["selected"] = check.get_active()
        if item["selected"]:
            self.multi_selected_ids.add(item_id)
        else:
            self.multi_selected_ids.discard(item_id)
        self._update_multi_selection_status()

    def _set_multi_selection(self, selected):
        for item in self.multi_results:
            if not item["success"] or item.get("download_state") == "queued":
                continue
            widgets = self.multi_rows.get(item["id"])
            if widgets:
                widgets["check"].set_active(bool(selected))
        self._update_multi_selection_status()

    def _multi_find_item(self, item_id):
        return next((item for item in self.multi_results if item["id"] == item_id), None)

    def _multi_quality_height(self, index):
        if index is None or index <= 0:
            return None
        offset = index - 1
        return QUICK_VIDEO_HEIGHTS[offset] if offset < len(QUICK_VIDEO_HEIGHTS) else None

    def _multi_quality_index(self, height):
        if height is None:
            return 0
        try:
            return QUICK_VIDEO_HEIGHTS.index(int(height)) + 1
        except (ValueError, TypeError):
            return 0

    def _on_multi_global_quality_changed(self, dropdown, _pspec):
        if self._multi_quality_sync:
            return
        height = self._multi_quality_height(dropdown.get_selected())
        self._multi_quality_sync = True
        try:
            for item in self.multi_results:
                if item.get("quality_override") or not item["success"]:
                    continue
                item["quality_height"] = height
                widgets = self.multi_rows.get(item["id"])
                if widgets and widgets["quality"]:
                    widgets["quality"].set_selected(self._multi_quality_index(height))
        finally:
            self._multi_quality_sync = False

    def _on_multi_item_quality_changed(self, dropdown, _pspec, item_id):
        if self._multi_quality_sync:
            return
        item = self._multi_find_item(item_id)
        if not item:
            return
        item["quality_override"] = True
        item["quality_height"] = self._multi_quality_height(dropdown.get_selected())

    def _set_multi_platform_model(self, labels):
        self.multi_platform_dropdown.set_model(Gtk.StringList.new(list(labels)))
        self.multi_platform_dropdown.set_selected(0)

    def _refresh_multi_platform_model(self):
        current = self._multi_platform_filter
        labels = [_('كل المنصات')] + sorted({
            item["platform_name"] for item in self.multi_results
        })
        self._set_multi_platform_model(labels)
        if current in labels:
            self.multi_platform_dropdown.set_selected(labels.index(current))
        else:
            self._multi_platform_filter = _('كل المنصات')

    def _on_multi_platform_filter_changed(self, dropdown, _pspec):
        selected = dropdown.get_selected_item()
        self._multi_platform_filter = selected.get_string() if selected else _('كل المنصات')
        self._apply_multi_platform_filter()

    def _apply_multi_platform_filter(self):
        selected = self._multi_platform_filter
        for item in self.multi_results:
            widgets = self.multi_rows.get(item["id"])
            if widgets:
                widgets["row"].set_visible(
                    selected == _('كل المنصات') or item["platform_name"] == selected
                )

    def _update_multi_selection_status(self):
        available = sum(1 for item in self.multi_results if item["success"])
        selected = sum(
            1 for item in self.multi_results
            if item["success"] and item["id"] in self.multi_selected_ids
            and item.get("download_state") != "queued"
        )
        self.multi_status_label.set_text(
            f"{_('تم فحص ')}{len(self.multi_results)}{_(' نتيجة — المحدد ')}{selected}{_(' من ')}{available}{_(' فيديو متاح')}"
        )
        if selected == available and available:
            self.multi_download_selected_button.set_label(_('تحميل الكل'))
        else:
            self.multi_download_selected_button.set_label(_('إضافة المحدد إلى قائمة الانتظار'))
        self.multi_download_selected_button.set_sensitive(selected > 0)

    def _on_multi_fetch_done(self, generation, total, result_count):
        if self._closed or generation != self._multi_generation:
            return False
        self.loading_spinner.stop()
        failed = sum(1 for item in self.multi_results if not item["success"])
        available = sum(1 for item in self.multi_results if item["success"])
        self.multi_status_label.set_text(
            f"{_('اكتمل فحص ')}{result_count}{_(' من ')}{total}{_(' رابطًا — ')}{available}{_(' متاح، ')}{failed}{_(' فشل')}"
        )
        self.header.remove(self.cancel_btn)
        if self.back_btn.get_parent() is None:
            self.header.pack_start(self.back_btn)
        self.header.set_title_widget(Adw.WindowTitle(title=_('نتائج الروابط المتعددة'), subtitle=""))
        self.main_stack.set_visible_child_name("multi_results")
        self._update_multi_selection_status()
        return False

    def _on_multi_item_remove(self, _button, item_id):
        item = self._multi_find_item(item_id)
        if not item:
            return
        dialog = Adw.AlertDialog.new(_('إزالة الرابط'), _('هل تريد إزالة هذا الرابط من قائمة النتائج؟'))
        dialog.add_response("cancel", _('إلغاء'))
        dialog.add_response("remove", _('إزالة'))
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def response(_dialog, choice):
            if choice == "remove":
                widgets = self.multi_rows.pop(item_id, None)
                if widgets:
                    self.multi_list_box.remove(widgets["row"])
                self.multi_results = [entry for entry in self.multi_results if entry["id"] != item_id]
                self.multi_selected_ids.discard(item_id)
                self._refresh_multi_platform_model()
                self._apply_multi_platform_filter()
                self._update_multi_selection_status()

        dialog.connect("response", response)
        dialog.present(self)

    def _choose_multi_download_dir(self, title, callback, on_cancel=None):
        base = self._get_download_dir()
        if not self.main_window.config.get("ask_download_dir", False):
            callback(base)
            return
        chooser = Gtk.FileDialog()
        chooser.set_title(title)
        try:
            chooser.set_initial_folder(Gio.File.new_for_path(base))
        except Exception:
            pass

        def folder_selected(dialog, result):
            try:
                folder = dialog.select_folder_finish(result)
                if folder is not None and folder.get_path():
                    callback(folder.get_path())
                elif on_cancel:
                    on_cancel()
            except GLib.Error:
                if on_cancel:
                    on_cancel()

        chooser.select_folder(self, None, folder_selected)

    def _on_multi_item_download(self, _button, item_id):
        item = self._multi_find_item(item_id)
        if not item or item.get("download_state") == "queued":
            return
        self._choose_multi_download_dir(
            _('اختر مجلد حفظ هذا الفيديو'),
            lambda folder: self._submit_multi_item(item_id, folder),
        )

    def _on_multi_bulk_download(self, *_args):
        selected = [
            item for item in self.multi_results
            if item["success"] and item["id"] in self.multi_selected_ids
            and item.get("download_state") != "queued"
        ]
        if not selected:
            self._toast(_('حدد فيديو واحدًا على الأقل'))
            return

        def submit_all(folder):
            for item in tuple(selected):
                self._submit_multi_item(item["id"], folder)
            self._update_multi_selection_status()

        self._choose_multi_download_dir(_('اختر مجلد حفظ الفيديوهات المحددة'), submit_all)

    def _submit_multi_item(self, item_id, download_dir):
        item = self._multi_find_item(item_id)
        if not item or not item["success"] or item.get("download_state") == "queued":
            return
        info = item["info"]
        requested_height = item.get("quality_height")
        convert_audio = False
        output_kind = "video"
        if item["video_formats"]:
            if requested_height is None:
                format_str = "bestvideo+bestaudio/best"
                format_label = _('أفضل جودة متاحة')
            else:
                choice = select_nearest_video_format(
                    info,
                    int(requested_height),
                    output_container="mp4" if self.main_window.config.get("prefer_mp4", True) else None,
                )
                format_str = build_video_selector(choice)
                format_label = f"{choice.height}p"
        elif item["audio_formats"]:
            format_str = "bestaudio/best"
            format_label = _('أفضل جودة صوت')
            convert_audio = True
            output_kind = "audio"
        else:
            self._toast(_('لا توجد صيغة قابلة للتحميل لهذا الرابط'))
            return

        task_options = self._read_advanced_options(self.multi_advanced_controls)
        available_subtitles = set((info.get("subtitles") or {}).keys())
        available_subtitles.update(
            f"{language} (auto)" for language in (info.get("automatic_captions") or {})
        )
        selected_subtitles = (
            [language for language in sorted(self.multi_selected_subtitles) if language in available_subtitles]
            if output_kind == "video" else []
        )
        task_options.update({
            "multi_url": True,
            "source_platform": item["platform_name"],
            "requested_multi_height": requested_height,
            "output_kind": output_kind,
        })
        widgets = self.multi_rows.get(item_id)
        if widgets and widgets["download"]:
            widgets["download"].set_sensitive(False)
            widgets["download"].set_label(_('جاري الإضافة...'))
        try:
            created = self.on_add(
                item["url"], format_str, format_label, item["title"],
                convert_audio, selected_subtitles, download_dir, item["thumbnail_url"], None,
                task_options,
            )
        except Exception as exc:
            created = None
            error_text = str(exc)
        else:
            error_text = _('تعذر إضافة التحميل إلى قائمة الانتظار')

        if not isinstance(created, dict) or created.get("status") == "failed":
            item["download_state"] = "failed"
            if widgets and widgets["download"]:
                widgets["download"].set_sensitive(True)
                widgets["download"].set_label(_('إعادة المحاولة'))
            message = created.get("error") if isinstance(created, dict) else error_text
            self._toast(message or _('تعذر إضافة التحميل'))
            return

        item["download_state"] = "queued"
        item["task_id"] = created.get("id")
        item["selected"] = False
        self.multi_selected_ids.discard(item_id)
        if widgets:
            widgets["check"].set_active(False)
            widgets["check"].set_sensitive(False)
            if widgets["download"]:
                widgets["download"].set_label(_('أضيف لقائمة الانتظار'))
                widgets["download"].set_sensitive(False)
        self._update_multi_selection_status()
