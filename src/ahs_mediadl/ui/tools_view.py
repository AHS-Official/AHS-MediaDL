"""ToolsViewMixin methods extracted from the legacy UI module."""
from .i18n import _

from gi.repository import Adw, GLib, Gio
import threading
import time
import re
from ..storage.json_store import save_config


class ToolsViewMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    @staticmethod
    def _version_key(value):
        text = str(value or "")
        if "ffmpeg" in text.lower():
            match = re.search(r"version\s+n?(\d+(?:\.\d+)+)(?:-(\d+))?", text, re.IGNORECASE)
            if match:
                numbers = [int(part) for part in match.group(1).split(".")]
                if match.group(2):
                    numbers.append(int(match.group(2)))
                return tuple(numbers)
        match = re.match(r"\s*n?(\d+(?:\.\d+)+)(?:-(\d+))?", text)
        if not match:
            return ()
        numbers = [int(part) for part in match.group(1).split(".")]
        if match.group(2):
            numbers.append(int(match.group(2)))
        return tuple(numbers)

    @staticmethod
    def _tool_source_label(source):
        return {"system": _('نسخة النظام'), "managed": _('نسخة التطبيق'), "custom": _('مسار مخصص'), "missing": _('غير مثبت')}.get(source, source)

    def _refresh_tool_status(self):
        """Inspect tools off the GTK thread, then update status rows on GTK."""
        if not self._tool_status_labels:
            return

        generation = getattr(self, "_tool_status_generation", 0) + 1
        self._tool_status_generation = generation
        manager = self.runtime.tools_manager

        def inspect_tools():
            snapshot = {"tools": {}, "javascript": None}
            for name in ("yt-dlp", "ffmpeg"):
                try:
                    info = manager.active_tool_info(name)
                    system_info = manager.find_tool(name, preference="system")
                    managed_info = manager.find_tool(name, preference="managed")
                    subtitle = _('غير مثبت. يمكنك تنزيل نسخة داخل التطبيق بعد الموافقة.')
                    if info.available:
                        subtitle = (
                            f"{self._tool_source_label(info.source)} — "
                            f"{info.version or _('الإصدار غير معروف')}\n{info.path}"
                        )
                        if name == "ffmpeg" and not info.companion_path:
                            subtitle += _('\nFFprobe غير موجود أو لا يطابق نسخة FFmpeg.')
                    subtitle += (
                        f"{_('\nالنظام: ')}{system_info.version or _('غير مثبت')}"
                        f"{_(' | التطبيق: ')}{managed_info.version or _('غير مثبت')}"
                    )
                    snapshot["tools"][name] = subtitle
                except Exception as exc:
                    snapshot["tools"][name] = f"{_('تعذر فحص الأداة: ')}{exc}"

            try:
                runtimes = manager.find_js_runtimes()
                if runtimes:
                    runtime_text = _('، ').join(
                        f"{item['name']} {item['version']}" for item in runtimes
                    )
                    runtime_subtitle = f"{_('محركات JavaScript المدعومة: ')}{runtime_text}"
                else:
                    runtime_subtitle = (
                        _('لم يتم العثور على محرك مناسب. دعم YouTube الكامل يحتاج Deno 2.3+ أو Node.js 22+ أو QuickJS حديث. ثبّت أحدها من Fedora؛ التطبيق لا ينزّل محركات JavaScript تلقائيًا.')
                    )
                ejs_version, required_ejs, ejs_compatible = manager.ytdlp_ejs_status()
                if ejs_version and ejs_compatible:
                    runtime_subtitle += f"\nyt-dlp-ejs: {ejs_version}"
                elif ejs_version:
                    runtime_subtitle += (
                        f"\nyt-dlp-ejs {ejs_version}{_(' غير مطابق للإصدار المطلوب ')}"
                        f"({required_ejs}{_('); حدّث حزمة yt-dlp المتوافقة.')}"
                    )
                else:
                    runtime_subtitle += (
                        _('\nyt-dlp-ejs غير متاح في بيئة yt-dlp المختارة؛ قد يتأثر دعم YouTube.')
                    )
                snapshot["javascript"] = runtime_subtitle
            except Exception as exc:
                snapshot["javascript"] = f"{_('تعذر فحص مكونات JavaScript: ')}{exc}"

            GLib.idle_add(self._apply_tool_status_snapshot, generation, snapshot)

        threading.Thread(
            target=inspect_tools,
            daemon=True,
            name="ahs-tool-status-inspection",
        ).start()

    def _apply_tool_status_snapshot(self, generation, snapshot):
        if generation != getattr(self, "_tool_status_generation", 0):
            return False
        for name, subtitle in snapshot.get("tools", {}).items():
            row = self._tool_status_labels.get(name)
            if row is not None:
                row.set_subtitle(subtitle)
        js_row = getattr(self, "_js_runtime_status_row", None)
        if js_row is not None and snapshot.get("javascript") is not None:
            js_row.set_subtitle(snapshot["javascript"])
        return False

    def _on_tool_preference_selected(self, name, config_key, row, choices):
        index = row.get_selected()
        if index >= len(choices):
            return
        value = choices[index]
        if self.runtime.has_pending_tasks():
            current = self.config.get(config_key, "auto")
            row.set_selected(choices.index(current))
            self._toast(_('أنه أو أوقف التحميلات أولًا قبل تغيير مصدر الأداة'))
            return
        if value != "auto":
            try:
                self.runtime.tools_manager.validate_tool_selection(name, value)
            except Exception as exc:
                current = self.config.get(config_key, "auto")
                row.set_selected(choices.index(current))
                self._toast(f"{_('لا يمكن اختيار هذه النسخة: ')}{exc}")
                return
        if not self._save_setting(config_key, value):
            current = self.config.get(config_key, "auto")
            row.set_selected(choices.index(current))
        else:
            self._toast(f"{_('تم تغيير مصدر ')}{name}")

    def _set_tool_operation_busy(self, busy):
        self._tool_operation_busy = bool(busy)
        for button in self._tool_install_buttons.values():
            button.set_sensitive(not busy)
        if hasattr(self, "tools_check_button"):
            self.tools_check_button.set_sensitive(not busy)
        for row in self._tool_preference_rows.values():
            row.set_sensitive(not busy)

    def _start_startup_tool_update_check(self):
        last_check = self.config.get("last_tool_update_check_at", 0)
        try:
            last_check = float(last_check)
        except (TypeError, ValueError):
            last_check = 0.0
        if time.time() - last_check < 24 * 60 * 60:
            return False
        self._start_tool_update_check(startup=True)
        return False

    def _start_tool_update_check(self, *_args, startup=False):
        if self._tool_operation_busy:
            return False
        check_button = getattr(self, "tools_check_button", None)
        if check_button is not None:
            check_button.set_sensitive(False)

        def worker():
            results = {}
            for name in ("yt-dlp", "ffmpeg"):
                try:
                    latest = self.tool_installer.check_latest(name)
                    selected = self.runtime.tools_manager.active_tool_info(name)
                    managed = self.runtime.tools_manager.find_tool(name, preference="managed")
                    system = self.runtime.tools_manager.find_tool(name, preference="system")
                    results[name] = (latest, selected, managed, system, None)
                except Exception as exc:
                    results[name] = (None, None, None, None, str(exc))
            try:
                ejs_status = self.runtime.tools_manager.ytdlp_ejs_status()
                js_runtimes = self.runtime.tools_manager.find_js_runtimes()
                results["__youtube_runtime__"] = (ejs_status, js_runtimes, None)
            except Exception as exc:
                results["__youtube_runtime__"] = (None, (), str(exc))
            GLib.idle_add(self._on_tool_update_results, results, startup)

        threading.Thread(target=worker, daemon=True, name="ahs-tool-update-check").start()
        return False

    def _on_tool_update_results(self, results, startup=False):
        check_button = getattr(self, "tools_check_button", None)
        if check_button is not None:
            check_button.set_sensitive(not self._tool_operation_busy)
        messages = []
        update_found = False
        self._tool_update_results = results
        for name, result in results.items():
            if name == "__youtube_runtime__":
                ejs_status, js_runtimes, runtime_error = result
                ejs_version, required_ejs, ejs_compatible = ejs_status or (None, None, False)
                runtime_names = {item.get("name") for item in (js_runtimes or ())}
                if runtime_error or not ejs_version or not ejs_compatible or not runtime_names:
                    parts = []
                    if runtime_error:
                        parts.append(_('تعذر فحص دعم JavaScript'))
                    if not ejs_version:
                        parts.append(_('حزمة yt-dlp-ejs غير مثبتة'))
                    elif not ejs_compatible:
                        parts.append(f"{_('حزمة yt-dlp-ejs غير مطابقة للإصدار ')}{required_ejs}")
                    if not runtime_names:
                        parts.append(_('لا يوجد Deno 2.3+ أو Node.js 22+ أو QuickJS حديث'))
                    messages.append("YouTube: " + _('؛ ').join(parts))
                continue
            latest, selected, managed, system, error = result
            row = self._tool_status_labels.get(name)
            if error:
                if row is not None:
                    row.set_subtitle(f"{_('تعذر التحقق من التحديثات: ')}{error}")
                if not startup:
                    messages.append(f"{name}{_(': تعذر التحقق')}")
                continue
            current_version = selected.version if selected and selected.available else None
            available_update = bool(
                latest and current_version and self._version_key(latest.version) > self._version_key(current_version)
            )
            if not selected or not selected.available:
                message = f"{_('غير مثبت. أحدث إصدار متاح: ')}{latest.version}{_('. يمكن تثبيت نسخة التطبيق بعد الموافقة.')}"
                messages.append(f"{name}{_(': غير مثبت؛ افتح الإعدادات ثم الأدوات لتثبيت نسخة التطبيق بعد الموافقة')}")
            elif available_update and selected.source == "system":
                message = (
                    f"{_('توجد نسخة أحدث (')}{latest.version}{_(') من نسخة النظام (')}{current_version}). "
                    f"{_('حدّث نسخة النظام من مدير حزم Fedora؛ التطبيق لن يغيّر ملفات النظام.')}"
                )
                messages.append(f"{name}{_(': تحديث النظام إلى ')}{latest.version}{_(' متاح؛ حدّثه من Fedora/DNF')}")
                update_found = True
            elif available_update:
                message = f"{_('تحديث نسخة التطبيق متاح: ')}{latest.version}{_(' (المثبت: ')}{current_version})."
                messages.append(f"{name}{_(': تحديث نسخة التطبيق إلى ')}{latest.version}{_(' متاح من الإعدادات > الأدوات')}")
                update_found = True
            else:
                message = f"{_('لا يوجد تحديث أحدث من النسخة المحددة (')}{current_version or _('غير معروفة')})."
            message += (
                f"{_('\nالنظام: ')}{system.version or _('غير مثبت')}"
                f"{_(' | التطبيق: ')}{managed.version or _('غير مثبت')}"
            )
            if row is not None:
                row.set_subtitle(message)

        if startup:
            checks_completed = all(
                results.get(name, (None, None, None, None, "missing"))[4] is None
                for name in ("yt-dlp", "ffmpeg")
            )
            if checks_completed:
                self.config["last_tool_update_check_at"] = int(time.time())
                try:
                    save_config(self.config)
                    application = self.get_application()
                    if application is not None:
                        application.config = self.config
                except Exception:
                    pass

        if startup:
            if messages and (
                update_found
                or any(_('غير مثبت') in item for item in messages)
                or any(item.startswith("YouTube:") for item in messages)
            ):
                notification_body = "\n".join(messages)[:240]
                if self.config.get("system_notifications", False):
                    try:
                        notification = Gio.Notification.new(_('تحديثات أو أدوات متاحة لـ AHS-MediaDL'))
                        notification.set_body(notification_body)
                        application = self.get_application()
                        if application is not None:
                            application.send_notification("ahs-tools-update", notification)
                    except Exception:
                        pass
                if self.config.get("in_app_notifications", True):
                    self._toast(_('فحص الأدوات: ') + _('؛ ').join(messages))
        else:
            self._toast(_('اكتمل التحقق من التحديثات') + (" — " + _('؛ ').join(messages) if messages else ""))
        return False

    def _start_managed_tool_install(self, name):
        if self._tool_operation_busy:
            return
        if self.runtime.has_pending_tasks():
            self._toast(_('لا يمكن تثبيت أو تحديث الأدوات أثناء وجود تحميلات في قائمة الانتظار أو أثناء تشغيلها'))
            return
        self._set_tool_operation_busy(True)
        row = self._tool_status_labels.get(name)
        if row is not None:
            row.set_subtitle(_('جارٍ التحقق من معلومات الإصدار ومصدر التنزيل...'))

        def worker():
            try:
                artifact = self.tool_installer.check_latest(name)
                GLib.idle_add(self._show_tool_install_consent, name, artifact)
            except Exception as exc:
                GLib.idle_add(self._on_tool_install_failed, name, str(exc))

        threading.Thread(target=worker, daemon=True, name=f"ahs-{name}-metadata").start()

    def _show_tool_install_consent(self, name, artifact):
        self._tool_pending_artifacts[name] = artifact
        size_mb = artifact.size / (1024 * 1024)
        if name == "ffmpeg":
            body = (
                f"{_('سيتم تنزيل FFmpeg ')}{artifact.version}{_(' بحجم يقارب ')}{size_mb:.0f}{_(' MB من بناء LGPL ثابت.\n\n')}"
                f"{_('المصدر: ')}{artifact.source_url}\n"
                f"{_('\nسيتم تثبيت ffmpeg وffprobe داخل مجلد بيانات AHS-MediaDL فقط. لن يتم تعديل ملفات النظام أو استخدام sudo. ')}"
                f"{_('سيتم التحقق من SHA-256 قبل التثبيت.')}"
            )
        else:
            dependency_lines = ""
            if artifact.python_dependencies:
                dependency_lines = "\n" + "\n".join(
                    f"{_('الحزمة المساعدة: ')}{item.tool} {item.version} ({item.size / (1024 * 1024):.1f} MB)"
                    for item in artifact.python_dependencies
                )
            total_size_mb = (artifact.size + sum(item.size for item in artifact.python_dependencies)) / (1024 * 1024)
            body = (
                f"{_('سيتم تنزيل yt-dlp ')}{artifact.version}{_(' والحزم المساعدة المتوافقة بحجم إجمالي يقارب ')}{total_size_mb:.1f}{_(' MB من PyPI.\n')}"
                f"{dependency_lines}\n\n"
                f"{_('المصدر: ')}{artifact.source_url}\n"
                f"{_('\nسيتم تثبيت مكتبات Python ومشغلها داخل مجلد بيانات AHS-MediaDL فقط. لن يتم تعديل ملفات النظام. ')}"
                f"{_('سيتم التحقق من SHA-256 لكل ملف قبل التثبيت.')}"
            )
        dialog = Adw.AlertDialog.new(f"{_('تأكيد تنزيل ')}{name}", body)
        dialog.add_response("cancel", _('إلغاء'))
        dialog.add_response("install", _('أوافق على التنزيل والتثبيت'))
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def response(_dialog, choice):
            if choice == "install":
                self._start_managed_tool_download(name, artifact)
            else:
                self._set_tool_operation_busy(False)
                self._toast(_('تم إلغاء تنزيل الأداة؛ لم يتم تنزيل أي ملف'))

        dialog.connect("response", response)
        dialog.present(self)
        return False

    def _start_managed_tool_download(self, name, artifact):
        if self.runtime.has_pending_tasks():
            self._set_tool_operation_busy(False)
            self._toast(_('تم إيقاف تثبيت الأداة لأن هناك تحميلات في قائمة الانتظار أو قيد التنفيذ'))
            return
        progress_bar = self._tool_progress_bars.get(name)
        if progress_bar is not None:
            progress_bar.set_fraction(0.0)
            progress_bar.set_text("0%")
            progress_bar.set_visible(True)
        row = self._tool_status_labels.get(name)
        if row is not None:
            row.set_subtitle(f"{_('جارٍ تنزيل ')}{artifact.version}{_(' والتحقق من سلامته...')}")

        def on_progress(downloaded, total):
            GLib.idle_add(self._update_tool_download_progress, name, downloaded, total)

        def worker():
            try:
                installed_path = self.tool_installer.install_managed(
                    artifact, approved=True, progress=on_progress
                )
                GLib.idle_add(self._on_tool_install_succeeded, name, artifact, installed_path)
            except Exception as exc:
                GLib.idle_add(self._on_tool_install_failed, name, str(exc))

        threading.Thread(target=worker, daemon=True, name=f"ahs-{name}-installer").start()

    def _update_tool_download_progress(self, name, downloaded, total):
        progress = self._tool_progress_bars.get(name)
        if progress is not None:
            fraction = min(1.0, downloaded / total) if total else 0.0
            progress.set_fraction(fraction)
            progress.set_text(f"{fraction * 100:.0f}%")
        return False

    def _on_tool_install_succeeded(self, name, artifact, installed_path):
        preference_key = "yt_dlp_preference" if name == "yt-dlp" else "ffmpeg_preference"
        saved = self._save_setting(preference_key, "managed")
        self._set_tool_operation_busy(False)
        progress = self._tool_progress_bars.get(name)
        if progress is not None:
            progress.set_fraction(1.0)
            progress.set_text(_('اكتمل التثبيت'))
            progress.set_visible(False)
        self._refresh_tool_status()
        message = f"{_('تم تثبيت ')}{name} {artifact.version}{_(' داخل مجلد التطبيق')}"
        if not saved:
            message += _('، لكن تعذر حفظ اختيار النسخة الداخلية')
        self._toast(message)
        return False

    def _on_tool_install_failed(self, name, error):
        self._set_tool_operation_busy(False)
        progress = self._tool_progress_bars.get(name)
        if progress is not None:
            progress.set_visible(False)
        row = self._tool_status_labels.get(name)
        if row is not None:
            row.set_subtitle(f"{_('فشل تثبيت الأداة: ')}{error}")
        self._toast(f"{_('تعذر تثبيت ')}{name}: {error}")
        return False
