"""QueueActionsMixin methods extracted from the legacy UI module."""
from .i18n import _

from gi.repository import Gtk, Adw, GLib, Gio, Gdk
import time
import os
import uuid
from ..core.models import DownloadStatus, DownloadTask
from ..core.queue_manager import QueueEventType
from ..services.errors import classify_download_error
from ..ui.history_actions import completed_history_ids, selected_completed_records
from ..ui.queue_presentation import status_counts, title_matches_query
from .add_dialog import AddDialog


class QueueActionsMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _toggle_expanded(self, item_id):
        self.expanded_item_id = None if self.expanded_item_id == item_id else item_id
        self._refresh_current_page()

    def _on_drag_prepare(self, _source, _x, _y, item_id):
        if item_id not in self.runtime.queue.queue_ids:
            return None
        return Gdk.ContentProvider.new_for_value(item_id)

    def _on_task_drop(self, _target, source_id, _x, y, target_id):
        if not isinstance(source_id, str):
            return False
        queue_ids = list(self.runtime.queue.queue_ids)
        if source_id not in queue_ids or target_id not in queue_ids:
            return False

        old_index = queue_ids.index(source_id)
        target_index = queue_ids.index(target_id)
        target_widgets = self.row_widgets.get(target_id)
        target_row = target_widgets.get("row") if target_widgets else None
        height = target_row.get_height() if target_row is not None else 0
        drop_after = bool(height and y > height / 2)
        new_index = target_index + (1 if drop_after else 0)
        if old_index < new_index:
            new_index -= 1
        new_index = max(0, min(new_index, len(queue_ids) - 1))
        if old_index == new_index:
            return False

        try:
            changed = self.runtime.queue.reorder_queued(source_id, new_index)
        except (IndexError, TypeError):
            return False
        if changed:
            self._refresh_filter()
        return changed

    def _update_filter_counts(self):
        counts = status_counts(self.items)
        for key, button in self.filter_buttons.items():
            button.set_label(f"{self.filter_base_labels[key]} ({counts[key]})")

    def _update_bulk_controls(self):
        statuses = {item.get("status") for item in self.items}
        can_pause = bool(statuses.intersection({"queued", "downloading", "processing"}))
        can_resume = "paused" in statuses
        can_cancel = bool(statuses.intersection({"queued", "downloading", "processing", "paused"}))
        can_clear = bool(self.runtime.queue.queue_ids)
        if getattr(self, "_pause_all_pending", False) and not can_pause:
            self._pause_all_pending = False

        # While a running worker is still acknowledging its pause request,
        # keep the Pause action visible. Once every task is paused the same
        # button naturally changes to Resume.
        show_resume = not can_pause and can_resume
        self.pause_resume_all_button.set_visible(can_pause or can_resume)
        self.cancel_all_button.set_visible(can_cancel)
        self.clear_queue_button.set_visible(can_clear)
        self.queue_controls.set_visible(can_pause or can_resume or can_cancel or can_clear)

        content = self.pause_resume_all_button.get_child()
        icon = content.get_first_child() if content is not None else None
        label = icon.get_next_sibling() if icon is not None else None
        if icon is not None:
            icon.set_from_icon_name(
                "media-playback-start-symbolic" if show_resume
                else "media-playback-pause-symbolic"
            )
        if label is not None:
            label.set_text(_('استئناف الكل') if show_resume else _('إيقاف الكل'))
        self.pause_resume_all_button.set_tooltip_text(
            _('استئناف التحميلات المتوقفة') if show_resume
            else _('إيقاف كل التحميلات مؤقتًا')
        )

    def _confirm_destructive_action(self, heading, body, callback):
        dialog = Adw.AlertDialog.new(heading, body)
        dialog.add_response("cancel", _('رجوع'))
        dialog.add_response("confirm", _('تأكيد'))
        dialog.set_response_appearance("confirm", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda dlg, response: callback() if response == "confirm" else None,
        )
        dialog.present(self)

    def _on_pause_all(self, *_args):
        self._pause_all_pending = True
        count = self.runtime.queue.pause_all()
        if count:
            self._toast(f"{_('تم طلب إيقاف ')}{count}{_(' مهمة مؤقتًا')}")
        else:
            self._pause_all_pending = False
        self._update_bulk_controls()

    def _on_resume_all(self, *_args):
        self._pause_all_pending = False
        count = self.runtime.queue.resume_all()
        if count:
            self._toast(f"{_('تم استئناف ')}{count}{_(' مهمة')}")
        self._update_bulk_controls()

    def _on_toggle_pause_resume_all(self, *_):
        statuses = {item.get("status") for item in self.items}
        if statuses.intersection({"queued", "downloading", "processing"}):
            self._on_pause_all()
        else:
            self._on_resume_all()

    def _on_cancel_all(self, *_args):
        self._confirm_destructive_action(
            _('إلغاء كل التحميلات؟'),
            _('سيتم إلغاء التحميلات الجارية والمهام المنتظرة، وحذف الملفات الجزئية التابعة لها.'),
            self._perform_cancel_all,
        )

    def _perform_cancel_all(self):
        count = self.runtime.queue.cancel_all()
        if count:
            self._toast(f"{_('تم طلب إلغاء ')}{count}{_(' مهمة')}")

    def _on_clear_queue(self, *_args):
        self._confirm_destructive_action(
            _('مسح المهام المنتظرة؟'),
            _('سيتم إزالة المهام التي لم تبدأ فقط. التحميلات الجارية والمتوقفة مؤقتًا لن تتأثر.'),
            self._perform_clear_queue,
        )

    def _perform_clear_queue(self):
        removed = self.runtime.queue.clear_queue()
        if removed:
            self._toast(f"{_('تمت إزالة ')}{len(removed)}{_(' مهمة منتظرة')}")

    def _update_item_row(self, item_id):
        item = self._find_item(item_id)
        download_widgets = self.row_widgets.get(item_id)
        history_item = self._find_history_item(item_id)
        history_widgets = self.history_row_widgets.get(item_id)
        if item and download_widgets:
            self._populate_row(item, download_widgets, in_history=False)
        if history_item and history_widgets:
            self._populate_row(history_item, history_widgets, in_history=True)

    def _on_add_clicked(self, *_):
        AddDialog(self, self._add_item, self.runtime.ytdlp_service).present()

    def _redownload_item(self, item_id):
        item = self._find_item(item_id)
        if not item or not item.get("url"):
            return
        AddDialog(
            self, self._add_item, self.runtime.ytdlp_service,
            initial_url=item.get("url", ""),
        ).present()

    def _submit_task(self, task):
        submitted = self.runtime.submit(task)
        item = self._find_item(submitted.id)
        if item is not None:
            item.update(submitted.to_dict())
        try:
            # Make a newly admitted item durable before returning to the UI.
            self.queue_persistence.flush()
        except Exception:
            self.queue_persistence.schedule_save()
            self._toast(_('تعذر حفظ قائمة الانتظار؛ ستتم إعادة المحاولة تلقائيًا'))
        return submitted

    def _apply_queue_event(self, event):
        """Apply queue snapshots on the GTK main thread."""
        status_changed = False
        if event.task is not None:
            current = self._find_item(event.task.id)
            status_changed = (
                current is None
                or current.get("status") != event.task.status.value
            )
            self._apply_task_snapshot(event.task)

        if event.type is QueueEventType.TASK_REMOVED and event.task_id:
            self.runtime.file_service.forget_task(event.task_id)
            self.session.remove({event.task_id})

        if event.type is QueueEventType.QUEUE_CHANGED:
            self._refresh_filter()

        if (
            status_changed
            or event.type in (
                QueueEventType.TASK_ADDED,
                QueueEventType.TASK_REMOVED,
                QueueEventType.QUEUE_CHANGED,
            )
        ):
            try:
                # Structural changes and status transitions are committed
                # immediately; high-frequency progress updates are debounced.
                self.queue_persistence.flush()
            except Exception:
                self.queue_persistence.schedule_save()
                self._toast(_('تعذر حفظ قائمة الانتظار؛ ستتم إعادة المحاولة تلقائيًا'))
        else:
            self.queue_persistence.schedule_save()

        if event.type in (QueueEventType.CONTROL_ERROR, QueueEventType.CLEANUP_ERROR):
            self._toast(event.message or "A download operation could not be completed.")
        return False

    def _apply_task_snapshot(self, task):
        payload = task.to_dict()
        item = self.session.find(task.id)
        previous_status = item.get("status") if item else None
        self.session.upsert(payload)

        # Successful tasks remain visible in the current session and are also
        # copied into the permanent archive. Repeated completion events upsert
        # by task ID, so they never create duplicate history entries.
        if payload["status"] == "completed" and task.id not in self._history_excluded_ids:
            self.history.record_completed(payload)
            # Retry the archive write on repeated terminal snapshots too, so a
            # transient disk error does not leave a completed item memory-only.
            self._save_history()
            if self.current_page == "history":
                self._refresh_history_page()

        if previous_status != payload["status"]:
            self._refresh_filter()
            if payload["status"] in ("completed", "failed"):
                self._notify_task_status(payload)
        else:
            self._update_item_row(task.id)

    def _add_item(self, url, format_str, format_label, title, convert_mp3,
                  subtitles=None, download_dir=None, thumbnail_url=None,
                  thumbnail_bytes=None, task_options=None):
        if self._tool_operation_busy:
            self._toast(_('انتظر حتى تنتهي عملية تثبيت أو تحديث الأدوات قبل إضافة تحميل جديد'))
            return
        if subtitles is None:
            subtitles = []
        task_metadata = {
            "embed_thumbnail": self.config.get("embed_thumbnail", True),
            "embed_metadata": self.config.get("embed_metadata", True),
            "audio_format": self.config.get("audio_format", "mp3"),
            "video_container": self.config.get("video_container", "auto"),
            "subtitle_format": self.config.get("subtitle_format", "srt"),
            "embed_subtitles": self.config.get("embed_subtitles", False),
            "retry_attempts": self.config.get("retry_attempts", 3),
            "prefer_mp4": self.config.get("prefer_mp4", True),
        }
        if isinstance(task_options, dict):
            task_metadata.update(task_options)
        item = {
            "id": str(uuid.uuid4()),
            "url": url,
            "title": title,
            "format_label": format_label,
            "format_str": format_str,
            "convert_mp3": convert_mp3,
            "subtitles": subtitles,
            "download_dir": download_dir or self.download_dir,
            "thumbnail_url": thumbnail_url or "",
            "status": "queued",
            "progress": 0.0,
            "speed_text": "",
            "error": "",
            "filepath": "",
            "created_at": time.time(),
            "finished_at": 0,
            "cancel_requested": False,
            **task_metadata,
        }
        self.session.upsert(item)
        if thumbnail_bytes:
            try:
                self.thumbnail_cache[item["id"]] = Gdk.Texture.new_from_bytes(
                    GLib.Bytes.new(thumbnail_bytes)
                )
            except Exception:
                pass

        if self.current_filter not in ("all", "downloading"):
            self._setting_filter = True
            self.filter_buttons["all"].set_active(True)
            for key, button in self.filter_buttons.items():
                if key != "all" and button.get_active():
                    button.set_active(False)
            self.current_filter = "all"
            self._setting_filter = False

        self._refresh_filter()
        try:
            self._submit_task(DownloadTask.from_dict(item))
        except Exception as exc:
            details = classify_download_error(exc)
            item["status"] = "failed"
            item["error"] = details.user_message
            item["technical_details"] = details.technical_message
            item["finished_at"] = time.time()
            self._refresh_filter()
            self._toast(details.user_message)
            return item
        return item

    def _pause_item(self, item_id):
        if not self.runtime.queue.pause(item_id):
            self._toast(_('تعذر إيقاف التحميل مؤقتًا'))

    def _resume_item(self, item_id):
        if not self.runtime.queue.resume(item_id):
            self._toast(_('تعذر استئناف التحميل'))

    def _cancel_item(self, item_id):
        if not self.runtime.queue.cancel(item_id):
            self._toast(_('تعذر إلغاء التحميل'))

    def _retry_item(self, item_id):
        if self._tool_operation_busy:
            self._toast(_('انتظر حتى تنتهي عملية تثبيت أو تحديث الأدوات قبل إعادة المحاولة'))
            return
        item = self._find_item(item_id)
        if not item:
            return

        task = self.runtime.queue.get_task(item_id)
        try:
            if task is not None:
                if not self.runtime.queue.retry(item_id):
                    self._toast(_('تعذر إعادة المحاولة في الحالة الحالية'))
            else:
                restored = DownloadTask.from_dict(item)
                restored.status = DownloadStatus.QUEUED
                restored.progress = 0.0
                restored.speed_text = ""
                restored.error = ""
                restored.finished_at = 0.0
                restored.cancel_requested = False
                self._submit_task(restored)
        except Exception as exc:
            details = classify_download_error(exc)
            item["status"] = "failed"
            item["error"] = details.user_message
            item["technical_details"] = details.technical_message
            item["finished_at"] = time.time()
            self._refresh_filter()
            self._toast(details.user_message)

    def _record_redownload_failure(self, url, error):
        details = classify_download_error(error)
        item = {
            "id": str(uuid.uuid4()),
            "url": url,
            "title": url,
            "format_label": _('إعادة تنزيل'),
            "format_str": "bestvideo+bestaudio/best",
            "convert_mp3": False,
            "subtitles": [],
            "download_dir": self.download_dir,
            "thumbnail_url": "",
            "status": "failed",
            "progress": 0.0,
            "speed_text": "",
            "error": details.user_message,
            "technical_details": str(error),
            "filepath": "",
            "created_at": time.time(),
            "finished_at": time.time(),
            "cancel_requested": False,
            "embed_thumbnail": self.config.get("embed_thumbnail", True),
            "embed_metadata": self.config.get("embed_metadata", True),
            "audio_format": self.config.get("audio_format", "mp3"),
            "retry_attempts": self.config.get("retry_attempts", 3),
        }
        self.session.upsert(item)
        self._refresh_filter()
        self._notify_task_status(item)

    def _delete_item(self, item_id):
        item = self._find_item(item_id)
        if not item:
            return
        if item.get("status") == "completed":
            self._confirm_delete_history([item_id])
            return
        self.session.remove({item_id})
        self._refresh_filter()

    def _on_history_item_toggled(self, checkbox, item_id):
        if self._updating_history_selection:
            return
        item = self.history.find(item_id)
        if not item or item.get("status") != "completed":
            return
        if checkbox.get_active():
            self.selected_history_ids.add(item_id)
        else:
            self.selected_history_ids.discard(item_id)
        self._update_history_controls()

    def _toggle_history_selection_mode(self, *_):
        self.history_selection_mode = True
        self.selected_history_ids.clear()
        self._refresh_history_page()

    def _cancel_history_selection(self, *_):
        self.history_selection_mode = False
        self.selected_history_ids.clear()
        self._refresh_history_page()

    def _select_all_history(self, *_):
        self.selected_history_ids = {
            str(item.get("id")) for item in self.history.items
            if item.get("status") == "completed"
            and item.get("id")
            and title_matches_query(item, self.search_query)
        }
        self._refresh_history_page()

    def _delete_selected_history(self, *_):
        records = selected_completed_records(self.history.items, self.selected_history_ids)
        if records:
            self._confirm_delete_history([str(item["id"]) for item in records])

    def _confirm_delete_history(self, item_ids):
        records = selected_completed_records(self.history.items, item_ids)
        if not records:
            return
        count = len(records)
        heading = _('حذف سجل التنزيل؟') if count == 1 else f"{_('حذف ')}{count}{_(' تنزيلات من السجل؟')}"
        body = (
            _('يمكنك إزالة السجل فقط مع الاحتفاظ بالملف، أو حذف الملف من القرص وإزالة سجله.')
            if count == 1 else
            _('يمكنك إزالة السجلات فقط مع الاحتفاظ بالملفات، أو حذف الملفات المحددة من القرص وإزالة سجلاتها.')
        )
        dialog = Adw.AlertDialog.new(heading, body)
        dialog.add_response("cancel", _('إلغاء'))
        dialog.add_response("history_only", _('إزالة من السجل فقط'))
        dialog.add_response("delete_files", _('حذف الملفات والسجل'))
        dialog.set_response_appearance("delete_files", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        stable_ids = tuple(str(value) for value in item_ids)
        dialog.connect(
            "response",
            lambda _dlg, response: self._remove_completed_history(stable_ids, response == "delete_files")
            if response in ("history_only", "delete_files") else None,
        )
        dialog.present(self)

    def _remove_completed_history(self, item_ids, delete_files):
        # History is an independent archive: deleting an archive entry must not
        # erase the same completed item from the current-session Downloads page.
        eligible = selected_completed_records(self.history.items, item_ids)
        removed_ids = []
        failed_files = 0
        for item in eligible:
            path = str(item.get("filepath") or "")
            if delete_files and path and os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:
                    failed_files += 1
                    continue
            removed_ids.append(str(item["id"]))

        removed = self.history.remove(removed_ids)
        self._history_excluded_ids.update(removed_ids)
        self.selected_history_ids.difference_update(removed_ids)
        self.history_selection_mode = False
        self.selected_history_ids.clear()
        self._save_history()
        self._refresh_history_page()
        if failed_files:
            self._toast(f"{_('تعذر حذف ')}{failed_files}{_(' ملف؛ تم الاحتفاظ بسجلاتها')}")
        elif removed:
            self._toast(f"{_('تم حذف ')}{len(removed)}{_(' سجل من السجل مع الاحتفاظ بقائمة الجلسة الحالية')}")

    def _clear_all_history(self, *_args):
        ids = completed_history_ids(self.history.items)
        if not ids:
            self._toast(_('السجل فارغ بالفعل'))
            return
        dialog = Adw.AlertDialog.new(
            _('مسح سجل التنزيلات بالكامل؟'),
            _('سيتم حذف سجلات الأرشيف فقط مع الاحتفاظ بالملفات والتنزيلات المكتملة الظاهرة في الجلسة الحالية.'),
        )
        dialog.add_response("cancel", _('إلغاء'))
        dialog.add_response("confirm", _('مسح السجل'))
        dialog.set_response_appearance("confirm", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _dlg, response: self._perform_clear_all_history(ids) if response == "confirm" else None,
        )
        dialog.present(self)

    def _perform_clear_all_history(self, ids):
        removed_archive = self.history.remove(ids)
        self._history_excluded_ids.update(
            str(item.get("id")) for item in removed_archive if item.get("id")
        )
        removed_count = len(removed_archive)
        self.history_selection_mode = False
        self.selected_history_ids.clear()
        self._save_history()
        self._refresh_history_page()
        self._toast(f"{_('تم مسح ')}{removed_count}{_(' سجل مع الاحتفاظ بالملفات وقائمة الجلسة الحالية')}")

    def _play_item(self, item_id):
        item = self._find_item(item_id)
        if not item or not item.get("filepath"):
            return
        if not os.path.exists(item["filepath"]):
            self._toast(_('الملف غير موجود'))
            return
        uri = GLib.filename_to_uri(item["filepath"], None)
        Gtk.UriLauncher.new(uri).launch(self, None, None, None)

    def _open_item_folder(self, item_id):
        item = self._find_item(item_id)
        if not item or not item.get("filepath"):
            return
        folder = os.path.dirname(item["filepath"])
        if not os.path.exists(folder):
            return
        uri = GLib.filename_to_uri(folder, None)
        Gtk.UriLauncher.new(uri).launch(self, None, None, None)

    def _open_download_folder(self):
        try:
            os.makedirs(self.download_dir, exist_ok=True)
            uri = GLib.filename_to_uri(self.download_dir, None)
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except (GLib.Error, OSError) as exc:
            detail = getattr(exc, "message", str(exc))
            self._toast(f"{_('تعذر فتح مجلد التنزيلات: ')}{detail}")

    def _on_clear_failed(self, *_args):
        removable_statuses = {"failed", "interrupted", "cancelled"}
        failed_items = [
            item for item in self.items
            if item.get("status") in removable_statuses
        ]
        for item in failed_items:
            item_id = item.get("id")
            if item_id:
                # Remove terminal task snapshots from the queue manager too; its
                # cleanup callback only deletes files tracked as task-owned.
                self.runtime.queue.remove_terminal(item_id)

        remaining = [
            item for item in self.items
            if item.get("status") not in removable_statuses
        ]
        self.session.replace(remaining)
        self._refresh_filter()
        self._toast(_('تم مسح التحميلات غير الناجحة والملفات المؤقتة الخاصة بها'))
