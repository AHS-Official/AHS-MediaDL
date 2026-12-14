"""DownloadsViewMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label, is_rtl

from gi.repository import Gtk, Adw, GLib, Gdk, GObject, GdkPixbuf
import threading
import time
import os
import urllib.request
from ..core.models import DownloadTask
from ..core.download_collections import legacy_unfinished_session_items
from ..storage.json_store import load_history, save_history, get_storage_load_errors
from ..storage.migrations import StorageSchemaError
from ..ui.queue_presentation import history_view_items, sort_items, title_matches_query
from ..utils import human_size, human_time_ago
import logging
LOGGER = logging.getLogger(__name__)


class DownloadsViewMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _switch_main_page(self, page: str) -> None:
        if page not in ("downloads", "history", "settings", "about") or page == self.current_page:
            return
        if page != "history":
            self.history_selection_mode = False
            self.selected_history_ids.clear()
        self.current_page = page
        self._update_main_page_title(page)
        self.main_page_stack.set_visible_child_name(page)
        self.sidebar.set_active_page(page)

        # Search is relevant only to the downloads collections. Keep its query
        # and visibility out of the settings/about pages.
        search_visible = page in ("downloads", "history")
        self.search_button.set_visible(search_visible)
        if not search_visible:
            self.search_revealer.set_reveal_child(False)
        elif self._search_active:
            self.search_revealer.set_reveal_child(True)

        if page == "history":
            self.search_entry.set_placeholder_text(_('ابحث في سجل التنزيلات...'))
            self._refresh_history_page()
        elif page == "downloads":
            self.search_entry.set_placeholder_text(_('ابحث في عناوين التنزيلات...'))
            self._refresh_filter()
        if hasattr(self, "_update_history_controls"):
            self._update_history_controls()

    def _refresh_current_page(self) -> None:
        if self.current_page == "history":
            self._refresh_history_page()
        elif self.current_page == "downloads":
            self._refresh_filter()

    @staticmethod
    def _make_labeled_button(icon_name, label):
        button = Gtk.Button()
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        content.append(Gtk.Image.new_from_icon_name(icon_name))
        text = Gtk.Label(label=label)
        align_label(text)
        content.append(text)
        button.set_child(content)
        return button

    def _on_filter_toggled(self, btn, key):
        if self._setting_filter:
            return
        if not btn.get_active():
            self._setting_filter = True
            btn.set_active(True)
            self._setting_filter = False
            return
        self.current_filter = key
        if key != "completed":
            self.history_selection_mode = False
            self.selected_history_ids.clear()
        self._setting_filter = True
        for k, b in self.filter_buttons.items():
            if k != key and b.get_active():
                b.set_active(False)
        self._setting_filter = False
        self._refresh_filter()

    def _matches_filter(self, item):
        s = item["status"]
        f = self.current_filter
        if f == "downloading" and s not in ("queued", "downloading", "processing", "paused"):
            return False
        if f == "completed" and s != "completed":
            return False
        if f == "failed" and s not in ("failed", "interrupted", "cancelled"):
            return False
        return title_matches_query(item, self.search_query)

    def _toggle_search(self, *_):
        self._search_active = not self._search_active
        self.search_revealer.set_reveal_child(self._search_active)
        if self._search_active:
            self.search_entry.grab_focus()
        else:
            self.search_entry.set_text("")
            self.search_query = ""
            self._refresh_current_page()

    def _close_search(self, *_):
        if self._search_active:
            self._search_active = False
            self.search_revealer.set_reveal_child(False)
            self.search_entry.set_text("")
            self.search_query = ""
            self._refresh_current_page()
        return False

    def _on_search_changed(self, entry):
        self.search_query = entry.get_text()
        if self.history_selection_mode:
            self.selected_history_ids = {
                item_id for item_id in self.selected_history_ids
                if (item := self.history.find(item_id)) is not None
                and title_matches_query(item, self.search_query)
            }
        self._refresh_current_page()

    def _update_history_controls(self):
        visible = self.current_page == "history" and bool(self.history.items)
        self.history_controls.set_visible(visible)
        self.history_manage_button.set_visible(not self.history_selection_mode)
        self.history_select_all_button.set_visible(self.history_selection_mode)
        self.history_delete_selected_button.set_visible(self.history_selection_mode)
        self.history_cancel_selection_button.set_visible(self.history_selection_mode)
        self.history_clear_all_button.set_visible(not self.history_selection_mode)
        self.history_delete_selected_button.set_sensitive(bool(self.selected_history_ids))

    def _load_history(self):
        try:
            stored_history = load_history()
        except StorageSchemaError:
            stored_history = []

        # The archive is now strictly for successful downloads. Older releases
        # stored every status in history.json; keep completed records in the
        # archive and surface legacy in-progress records as interrupted session
        # items so an upgrade does not silently lose visibility of them.
        self.history.replace(stored_history)
        legacy_session_items = legacy_unfinished_session_items(stored_history)
        legacy_recovery_ids = set()
        for interrupted in legacy_session_items:
            self.session.upsert(interrupted, prepend=False)
            legacy_recovery_ids.add(str(interrupted["id"]))

        if any(name == "history" for name, _error in get_storage_load_errors()):
            self._toast(
                _('تعذرت قراءة ملف السجل؛ سيُعرض سجل فارغ مؤقتًا مع الاحتفاظ بالملف الأصلي')
            )

        recovered_count = 0
        recovered = ()
        try:
            persisted = [DownloadTask.from_dict(item) for item in self.queue_store.load()]
            recovered = self.runtime.restore(persisted) if persisted else ()
            for task in recovered:
                # Queue snapshots supersede a legacy history snapshot with the
                # same ID, while remaining in the new session collection.
                self.session.upsert(task.to_dict(), prepend=False)
            recovered_count = len(recovered)
        except Exception as exc:
            # Do not overwrite an unreadable or newer queue snapshot. The
            # completed archive remains available and persistence is suspended.
            self.queue_persistence.suspend()
            self._queue_recovery_error = exc

        if recovered_count:
            try:
                # Store the normalized states immediately: formerly running
                # tasks are now queued, while explicitly paused tasks stay paused.
                self.queue_persistence.flush()
            except Exception as exc:
                self.queue_persistence.schedule_save()
                self._queue_save_error = exc

        self._refresh_filter()
        self._refresh_history_page()
        if recovered_count or legacy_recovery_ids:
            restored_ids = legacy_recovery_ids | {task.id for task in recovered}
            self._toast(f"{_('تمت استعادة ')}{len(restored_ids)}{_(' مهمة غير مكتملة من الجلسة السابقة')}")
        if getattr(self, "_queue_recovery_error", None) is not None:
            self._toast(_('تعذرت استعادة قائمة الانتظار؛ لم يتم تعديل ملفها للحفاظ على بياناتك'))
        if getattr(self, "_queue_save_error", None) is not None:
            self._toast(_('تمت استعادة المهام لكن تعذر حفظ حالة الاستعادة؛ ستتم إعادة المحاولة'))

    def _save_history(self):
        """Persist only completed downloads; current-session tasks are transient."""
        try:
            save_history(self.history.items)
        except Exception as exc:
            LOGGER.exception("Could not save download history")
            if not self._history_save_warning_shown:
                self._toast(
                    _('تعذر حفظ سجل التنزيلات؛ تحقق من صلاحيات مجلد الإعدادات ومساحة القرص')
                )
                self._history_save_warning_shown = True
            return False
        self._history_save_warning_shown = False
        return True

    def _on_close_request(self, *_args):
        if self._allow_close:
            return False

        if self.runtime.queue.active_count > 0:
            if not self._close_dialog_open:
                if self.queue_persistence.suspended:
                    body = (
                        _('تعذر قراءة ملف قائمة الانتظار السابق، لذلك لا يمكن ضمان حفظ التحميلات الحالية. يمكنك البقاء في التطبيق أو الخروج دون حفظ حالة القائمة.')
                    )
                    exit_label = _('الخروج دون حفظ القائمة')
                else:
                    body = (
                        _('الخروج سيوقف التطبيق. سيتم حفظ قائمة الانتظار والملفات الجزئية لمحاولة استكمال التحميلات عند فتح التطبيق مرة أخرى.')
                    )
                    exit_label = _('الخروج وحفظ القائمة')
                dialog = Adw.AlertDialog.new(
                    _('هناك تحميلات قيد التنفيذ'),
                    body,
                )
                dialog.add_response("stay", _('البقاء في التطبيق'))
                dialog.add_response("exit", exit_label)
                dialog.set_response_appearance("exit", Adw.ResponseAppearance.DESTRUCTIVE)
                dialog.set_default_response("stay")
                dialog.set_close_response("stay")
                dialog.connect("response", self._on_close_dialog_response)
                self._close_dialog_open = True
                dialog.present(self)
            return True

        try:
            self.queue_persistence.close()
        except Exception:
            self.queue_persistence.schedule_save()
            self._toast(_('تعذر حفظ قائمة الانتظار؛ اترك التطبيق مفتوحًا وحاول مرة أخرى'))
            return True
        return False

    def _on_close_dialog_response(self, _dialog, response):
        self._close_dialog_open = False
        if response != "exit":
            return
        try:
            self.queue_persistence.close()
        except Exception:
            self.queue_persistence.schedule_save()
            self._toast(_('تعذر حفظ قائمة الانتظار؛ اترك التطبيق مفتوحًا وحاول مرة أخرى'))
            return
        self._allow_close = True
        self.close()

    def _find_item(self, item_id):
        item = self.session.find(item_id)
        if item is not None:
            return item
        return self.history.find(item_id)

    def _find_history_item(self, item_id):
        return self.history.find(item_id)

    def _refresh_filter(self):
        while (row := self.list_box.get_row_at_index(0)) is not None:
            self.list_box.remove(row)
        self.row_widgets.clear()

        managed_order = [task.id for task in self.runtime.queue.all_tasks()]
        visible_items = [item for item in self.items if self._matches_filter(item)]
        ordered_items = sort_items(
            visible_items,
            managed_order,
            filter_key=self.current_filter,
        )

        for item in ordered_items:
            widgets = self._build_row(item)
            self.row_widgets[item["id"]] = widgets
            self._request_thumbnail(item)

        if ordered_items:
            self.stack.set_visible_child_name("list")
        else:
            if self.search_query and self.items:
                self.downloads_empty_page.set_icon_name("system-search-symbolic")
                self.downloads_empty_page.set_title(_('لا توجد نتائج'))
                self.downloads_empty_page.set_description(_('جرّب تغيير كلمات البحث'))
            elif self.items:
                self.downloads_empty_page.set_icon_name("view-filter-symbolic")
                self.downloads_empty_page.set_title(_('لا توجد عناصر في هذا الفلتر'))
                self.downloads_empty_page.set_description(_('اختر فلترًا آخر لعرض بقية التنزيلات'))
            else:
                self.downloads_empty_page.set_icon_name("folder-download-symbolic")
                self.downloads_empty_page.set_title(_('لا توجد تنزيلات في هذه الجلسة'))
                self.downloads_empty_page.set_description(_('اضغط على زر «إضافة تحميل» في القائمة الجانبية لإضافة تحميل جديد'))
            self.stack.set_visible_child_name("empty")
        self._update_filter_counts()
        self._update_bulk_controls()

    def _refresh_history_page(self):
        if not hasattr(self, "history_list_box"):
            return
        while (row := self.history_list_box.get_row_at_index(0)) is not None:
            self.history_list_box.remove(row)
        self.history_row_widgets.clear()

        ordered_items = history_view_items(self.history.items, self.search_query)
        for item in ordered_items:
            widgets = self._build_row(item, in_history=True)
            self.history_row_widgets[item["id"]] = widgets
            self._request_thumbnail(item)

        if ordered_items:
            self.history_stack.set_visible_child_name("list")
        else:
            if self.search_query and self.history.items:
                self.history_empty_page.set_icon_name("system-search-symbolic")
                self.history_empty_page.set_title(_('لا توجد نتائج'))
                self.history_empty_page.set_description(_('جرّب تغيير كلمات البحث'))
            else:
                self.history_empty_page.set_icon_name("document-open-recent-symbolic")
                self.history_empty_page.set_title(_('السجل فارغ'))
                self.history_empty_page.set_description(_('ستظهر هنا التنزيلات بعد اكتمالها بنجاح'))
            self.history_stack.set_visible_child_name("empty")
        self._update_history_controls()

    def _build_row(self, item, *, in_history=False):
        item_id = item["id"]
        direction = Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.set_direction(direction)
        card.set_margin_top(4)
        card.set_margin_bottom(4)
        card.set_margin_start(10)
        card.set_margin_end(10)
        card.add_css_class("card")
        card.add_css_class("ahs-download-row")

        summary = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        summary.set_direction(direction)
        card.append(summary)

        select_check = Gtk.CheckButton()
        select_check.set_valign(Gtk.Align.CENTER)
        select_check.connect("toggled", self._on_history_item_toggled, item_id)
        summary.append(select_check)

        header = Gtk.Button()
        header.set_direction(direction)
        header.add_css_class("flat")
        header.set_hexpand(True)
        header.set_halign(Gtk.Align.FILL)
        header.connect("clicked", lambda *_: self._toggle_expanded(item_id))
        summary.append(header)

        header_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header_content.set_direction(direction)
        header_content.set_hexpand(True)
        header.set_child(header_content)

        thumb_stack = Gtk.Stack()
        thumb_stack.set_size_request(112, 63)
        thumb_stack.set_hexpand(False)
        thumb_stack.set_vexpand(False)
        thumb_stack.set_valign(Gtk.Align.CENTER)
        thumb_stack.set_transition_type(Gtk.StackTransitionType.NONE)

        icon = Gtk.Image()
        icon.set_pixel_size(26)
        icon.set_valign(Gtk.Align.CENTER)
        thumb_stack.add_named(icon, "status")

        thumbnail = Gtk.Picture()
        thumbnail.set_size_request(112, 63)
        thumbnail.set_hexpand(False)
        thumbnail.set_vexpand(False)
        thumbnail.set_can_shrink(True)
        thumbnail.set_content_fit(Gtk.ContentFit.CONTAIN)
        thumb_stack.add_named(thumbnail, "thumbnail")
        thumb_stack.set_visible_child_name("status")
        header_content.append(thumb_stack)

        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        center.set_direction(direction)
        center.set_hexpand(True)
        center.set_valign(Gtk.Align.CENTER)
        header_content.append(center)

        title_lbl = Gtk.Label()
        align_label(title_lbl)
        title_lbl.set_ellipsize(3)
        title_lbl.set_max_width_chars(60)
        title_lbl.add_css_class("heading")
        center.append(title_lbl)

        progress = Gtk.ProgressBar()
        progress.set_visible(False)
        center.append(progress)

        subtitle = Gtk.Label()
        align_label(subtitle)
        subtitle.set_ellipsize(3)
        subtitle.add_css_class("dim-label")
        subtitle.add_css_class("caption")
        center.append(subtitle)

        expand_icon = Gtk.Image.new_from_icon_name("pan-down-symbolic")
        expand_icon.set_valign(Gtk.Align.CENTER)
        header_content.append(expand_icon)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        actions.set_valign(Gtk.Align.CENTER)
        summary.append(actions)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        details.set_direction(direction)
        details.set_margin_start(12)
        details.set_margin_end(12)
        details.set_margin_bottom(10)
        details.set_visible(False)
        card.append(details)

        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_selectable(False)
        row.set_child(card)
        if not in_history:
            row.set_tooltip_text(_('اسحب المهام المنتظرة لإعادة ترتيبها'))
        target_list = self.history_list_box if in_history else self.list_box
        target_list.append(row)

        widgets = {
            "row": row,
            "select": select_check,
            "icon": icon,
            "thumb_stack": thumb_stack,
            "thumbnail": thumbnail,
            "title": title_lbl,
            "progress": progress,
            "subtitle": subtitle,
            "actions": actions,
            "header": header,
            "expand_icon": expand_icon,
            "details": details,
            "in_history": in_history,
        }
        self._populate_row(item, widgets, in_history=in_history)

        if not in_history and item.get("status") == "queued":
            drag_source = Gtk.DragSource.new()
            drag_source.set_actions(Gdk.DragAction.MOVE)
            drag_source.connect("prepare", self._on_drag_prepare, item_id)
            row.add_controller(drag_source)

            drop_target = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
            drop_target.connect("drop", self._on_task_drop, item_id)
            row.add_controller(drop_target)

        return widgets

    def _populate_row(self, item, w, *, in_history=False):
        status = item["status"]
        item_id = item["id"]
        w["title"].set_text(item.get("title") or item.get("url", "")[:60])
        w["select"].set_visible(in_history and self.history_selection_mode and status == "completed")
        self._updating_history_selection = True
        w["select"].set_active(item_id in self.selected_history_ids)
        self._updating_history_selection = False

        if status == "queued":
            w["icon"].set_from_icon_name("content-loading-symbolic")
            w["progress"].set_visible(False)
            w["subtitle"].set_text(_('في قائمة الانتظار'))
        elif status == "downloading":
            w["icon"].set_from_icon_name("folder-download-symbolic")
            w["progress"].set_visible(True)
            w["progress"].set_fraction(item.get("progress", 0.0))
            parts = [f'{int(item.get("progress", 0.0) * 100)}%']
            if item.get("speed_text"):
                parts.append(item["speed_text"])
            downloaded = item.get("downloaded_bytes")
            total = item.get("total_bytes")
            if downloaded is not None and total:
                parts.append(f"{human_size(downloaded)} / {human_size(total)}")
            w["subtitle"].set_text("  •  ".join(parts))
        elif status == "paused":
            w["icon"].set_from_icon_name("media-playback-pause-symbolic")
            w["progress"].set_visible(True)
            w["progress"].set_fraction(item.get("progress", 0.0))
            w["subtitle"].set_text(_('متوقف مؤقتًا'))
        elif status == "processing":
            w["icon"].set_from_icon_name("emblem-synchronizing-symbolic")
            w["progress"].set_visible(False)
            w["subtitle"].set_text(_('جاري المعالجة (ميتاداتا / صوت)...'))
        elif status == "completed":
            w["icon"].set_from_icon_name("emblem-ok-symbolic")
            w["progress"].set_visible(False)
            parts = []
            filepath = item.get("filepath") or ""
            if filepath and os.path.exists(filepath):
                try:
                    parts.append(human_size(os.path.getsize(filepath)))
                except OSError:
                    pass
            parts.append(human_time_ago(item.get("finished_at") or item.get("created_at")))
            if item.get("subtitle_status"):
                parts.append(item["subtitle_status"])
            if filepath and not os.path.isfile(filepath):
                parts.insert(0, _('الملف غير موجود'))
            w["subtitle"].set_text("  •  ".join(parts))
        elif status == "failed":
            w["icon"].set_from_icon_name("dialog-error-symbolic")
            w["progress"].set_visible(False)
            w["subtitle"].set_text(item.get("error", _('فشل التحميل'))[:150])
        elif status == "cancelled":
            w["icon"].set_from_icon_name("process-stop-symbolic")
            w["progress"].set_visible(False)
            w["subtitle"].set_text(_('تم الإلغاء'))
        elif status == "interrupted":
            w["icon"].set_from_icon_name("dialog-warning-symbolic")
            w["progress"].set_visible(False)
            w["subtitle"].set_text(_('توقف — التطبيق كان مقفول أثناء التحميل'))

        cached_thumbnail = self.thumbnail_cache.get(item_id)
        if cached_thumbnail is not None:
            w["thumbnail"].set_paintable(cached_thumbnail)
            w["thumb_stack"].set_visible_child_name("thumbnail")
        else:
            w["thumb_stack"].set_visible_child_name("status")

        expanded = self.expanded_item_id == item_id
        w["details"].set_visible(expanded)
        w["expand_icon"].set_from_icon_name(
            "pan-up-symbolic" if expanded else "pan-down-symbolic"
        )
        if expanded:
            self._populate_task_details(item, w["details"])

        while (child := w["actions"].get_first_child()) is not None:
            w["actions"].remove(child)

        if status in ("downloading", "processing", "queued"):
            pause_btn = Gtk.Button()
            pause_btn.set_icon_name("media-playback-pause-symbolic")
            pause_btn.set_tooltip_text(_('إيقاف مؤقت'))
            pause_btn.connect("clicked", lambda *_: self._pause_item(item_id))
            w["actions"].append(pause_btn)

            cancel_btn = Gtk.Button(label=_('إلغاء'))
            cancel_btn.connect("clicked", lambda *_: self._cancel_item(item_id))
            w["actions"].append(cancel_btn)
        elif status == "paused":
            resume_btn = Gtk.Button()
            resume_btn.set_icon_name("media-playback-start-symbolic")
            resume_btn.set_tooltip_text(_('استئناف'))
            resume_btn.connect("clicked", lambda *_: self._resume_item(item_id))
            w["actions"].append(resume_btn)

            cancel_btn = Gtk.Button(label=_('إلغاء'))
            cancel_btn.connect("clicked", lambda *_: self._cancel_item(item_id))
            w["actions"].append(cancel_btn)
        elif status == "completed":
            completed_actions = [
                ("media-playback-start-symbolic", _('تشغيل'), lambda *_: self._play_item(item_id)),
                ("folder-open-symbolic", _('فتح المجلد'), lambda *_: self._open_item_folder(item_id)),
                ("view-refresh-symbolic", _('إعادة التنزيل'), lambda *_: self._redownload_item(item_id)),
            ]
            if in_history:
                completed_actions.append(
                    ("user-trash-symbolic", _('حذف من السجل أو حذف الملف'), lambda *_: self._confirm_delete_history([item_id]))
                )
            for icon_name, tip, callback in completed_actions:
                button = Gtk.Button()
                button.set_icon_name(icon_name)
                button.set_tooltip_text(tip)
                button.connect("clicked", callback)
                w["actions"].append(button)
        elif status in ("failed", "interrupted"):
            for icon_name, tip, cb in [
                ("view-refresh-symbolic", _('إعادة المحاولة'), lambda *_: self._retry_item(item_id)),
                ("user-trash-symbolic", _('حذف'), lambda *_: self._delete_item(item_id)),
            ]:
                button = Gtk.Button()
                button.set_icon_name(icon_name)
                button.set_tooltip_text(tip)
                button.connect("clicked", cb)
                w["actions"].append(button)
        elif status == "cancelled":
            button = Gtk.Button()
            button.set_icon_name("user-trash-symbolic")
            button.set_tooltip_text(_('حذف'))
            button.connect("clicked", lambda *_: self._delete_item(item_id))
            w["actions"].append(button)

    def _populate_task_details(self, item, container):
        while (child := container.get_first_child()) is not None:
            container.remove(child)

        status_labels = {
            "queued": _('في قائمة الانتظار'),
            "downloading": _('جاري التحميل'),
            "processing": _('جاري المعالجة'),
            "paused": _('متوقف مؤقتًا'),
            "completed": _('مكتمل'),
            "failed": _('فشل'),
            "cancelled": _('ملغي'),
            "interrupted": _('متوقف بسبب إغلاق التطبيق'),
        }
        details = [
            (_('الحالة'), status_labels.get(item.get("status"), item.get("status", "—"))),
            (_('الجودة'), item.get("format_label") or item.get("format_str") or "—"),
            (_('مجلد الحفظ'), item.get("download_dir") or self.download_dir or "—"),
            (_('المسار'), item.get("filepath") or "—"),
        ]

        downloaded = item.get("downloaded_bytes")
        total = item.get("total_bytes")
        if downloaded is not None or total is not None:
            details.append((_('الحجم المحمّل'), f"{human_size(downloaded or 0)} / {human_size(total or 0)}"))
        if item.get("speed_text"):
            details.append((_('السرعة'), item["speed_text"]))
        if item.get("eta_seconds") is not None:
            details.append((_('الوقت المتبقي'), self._format_eta(item["eta_seconds"])))
        if item.get("created_at"):
            details.append((_('تاريخ الإضافة'), time.strftime("%Y-%m-%d %H:%M", time.localtime(item["created_at"]))))
        if item.get("finished_at"):
            details.append((_('تاريخ الانتهاء'), time.strftime("%Y-%m-%d %H:%M", time.localtime(item["finished_at"]))))
        if item.get("status") == "completed" and item.get("filepath") and not os.path.isfile(item["filepath"]):
            details.append((_('الملف'), _('غير موجود على الجهاز؛ سجل التنزيل محفوظ')))
        if item.get("error"):
            details.append((_('الرسالة'), item["error"]))

        for key, value in details:
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            line.set_direction(direction)
            key_label = Gtk.Label(label=f"{key}:")
            align_label(key_label)
            key_label.set_valign(Gtk.Align.START)
            key_label.add_css_class("dim-label")
            key_label.set_size_request(105, -1)
            value_label = Gtk.Label(label=str(value))
            # Paths are Latin-oriented data even in the Arabic interface;
            # keep them readable from left to right while all descriptive
            # values follow the active UI language.
            if key in (_('مجلد الحفظ'), _('المسار')):
                value_label.set_direction(Gtk.TextDirection.LTR)
                value_label.set_xalign(0.0)
                value_label.set_justify(Gtk.Justification.LEFT)
            else:
                align_label(value_label)
            value_label.set_selectable(True)
            value_label.set_wrap(True)
            value_label.set_hexpand(True)
            line.append(key_label)
            line.append(value_label)
            container.append(line)

        url = item.get("url") or ""
        if url.startswith(("http://", "https://")):
            link = Gtk.LinkButton.new_with_label(url, _('فتح رابط المصدر'))
            link.set_halign(Gtk.Align.START)
            container.append(link)

        technical = item.get("technical_details") or item.get("error") or ""
        if technical:
            copy_button = Gtk.Button(label=_('نسخ التفاصيل التقنية'))
            copy_button.set_halign(Gtk.Align.START)
            copy_button.connect("clicked", self._copy_diagnostic_text, technical)
            container.append(copy_button)

    def _request_thumbnail(self, item):
        item_id = item.get("id")
        url = str(item.get("thumbnail_url") or "")
        if (
            not item_id
            or not url.startswith(("http://", "https://"))
            or item_id in self.thumbnail_cache
            or item_id in self.thumbnail_loading
            or item_id in self.thumbnail_failed
        ):
            return
        self.thumbnail_loading.add(item_id)
        threading.Thread(
            target=self._fetch_task_thumbnail,
            args=(item_id, url),
            name=f"ahs-thumbnail-{str(item_id)[:8]}",
            daemon=True,
        ).start()

    def _fetch_task_thumbnail(self, item_id, url):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=8) as response:
                image_bytes = response.read(2 * 1024 * 1024 + 1)
            if not image_bytes or len(image_bytes) > 2 * 1024 * 1024:
                raise ValueError("Thumbnail is empty or exceeds the size limit")
            GLib.idle_add(self._apply_task_thumbnail, item_id, image_bytes)
        except Exception:
            GLib.idle_add(self._mark_thumbnail_failed, item_id)

    def _apply_task_thumbnail(self, item_id, image_bytes):
        self.thumbnail_loading.discard(item_id)
        try:
            loader = GdkPixbuf.PixbufLoader.new()
            loader.write(image_bytes)
            loader.close()
            pixbuf = loader.get_pixbuf()
            if pixbuf is None:
                raise ValueError("Thumbnail image could not be decoded")
            width = pixbuf.get_width()
            height = pixbuf.get_height()
            scale = min(112 / max(1, width), 63 / max(1, height), 1.0)
            if scale < 1.0:
                pixbuf = pixbuf.scale_simple(
                    max(1, round(width * scale)),
                    max(1, round(height * scale)),
                    GdkPixbuf.InterpType.BILINEAR,
                )
            texture = Gdk.Texture.new_for_pixbuf(pixbuf)
        except Exception:
            self.thumbnail_failed.add(item_id)
            return False
        self.thumbnail_cache[item_id] = texture
        for widgets in (
            self.row_widgets.get(item_id),
            self.history_row_widgets.get(item_id),
        ):
            if widgets:
                widgets["thumbnail"].set_paintable(texture)
                widgets["thumb_stack"].set_visible_child_name("thumbnail")
        return False

    def _mark_thumbnail_failed(self, item_id):
        self.thumbnail_loading.discard(item_id)
        self.thumbnail_failed.add(item_id)
        return False

    @staticmethod
    def _format_eta(seconds):
        try:
            seconds = max(0, int(seconds))
        except (TypeError, ValueError):
            return "—"
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        return f"{minutes}:{seconds:02d}"
