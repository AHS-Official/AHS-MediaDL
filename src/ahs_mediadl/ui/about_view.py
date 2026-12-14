"""AboutViewMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label, is_rtl

from gi.repository import Gtk, Adw, Gio, Gdk, GLib
import threading
import os
import uuid
from ..constants import APP_ID


class AboutViewMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _copy_diagnostic_text(self, _button, content):
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set_text(str(content))
            self._toast(_('تم نسخ التفاصيل التقنية'))

    def _notify_task_status(self, item):
        status = item.get("status")
        if status == "completed":
            title = _('اكتمل التنزيل')
            body = item.get("title") or _('اكتمل تنزيل الملف بنجاح')
        elif status == "failed":
            title = _('فشل التنزيل')
            body = item.get("error") or item.get("title") or _('تعذر تنزيل الملف')
        else:
            return

        if self.config.get("system_notifications", False):
            try:
                notification = Gio.Notification.new(title)
                notification.set_body(str(body)[:240])
                app = self.get_application()
                if app is not None:
                    app.send_notification(f"download-{item.get('id', uuid.uuid4())}", notification)
            except Exception:
                pass

        if self.config.get("in_app_notifications", True):
            self._toast(f"{title}: {body}")

    def _on_about(self, *_):
        """Open the embedded About page, constructing it only once."""
        if getattr(self, "about_page", None) is None:
            self._build_about_page()
        self._switch_main_page("about")

    def _build_about_page(self):
        """Build lightweight About content and inspect tool versions off-thread."""
        scroll = Gtk.ScrolledWindow()
        direction = Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        scroll.set_direction(direction)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        content.set_direction(direction)
        content.add_css_class("ahs-about-content")
        content.set_margin_top(24)
        content.set_margin_bottom(24)
        content.set_margin_start(24)
        content.set_margin_end(24)
        scroll.set_child(content)
        self.about_page = scroll
        self.main_page_stack.add_named(scroll, "about")

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hero.set_halign(Gtk.Align.CENTER)
        hero.add_css_class("ahs-about-hero")
        app_icon = Gtk.Image.new_from_icon_name(APP_ID)
        app_icon.set_pixel_size(72)
        app_icon.set_halign(Gtk.Align.CENTER)
        hero.append(app_icon)

        app_name = Gtk.Label(label="AHS MediaDL")
        app_name.add_css_class("title-1")
        hero.append(app_name)

        tagline = Gtk.Label(label=_('مدير تنزيلات الوسائط لسطح مكتب Linux'))
        tagline.add_css_class("dim-label")
        tagline.set_justify(Gtk.Justification.CENTER)
        hero.append(tagline)
        content.append(hero)

        try:
            from .. import __version__
        except Exception:
            __version__ = "unknown"

        gtk_version = f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}"
        try:
            adw_version = f"{Adw.get_major_version()}.{Adw.get_minor_version()}.{Adw.get_micro_version()}"
        except Exception:
            adw_version = _('غير معروف')
        python_version = os.sys.version.split()[0]

        app_group = Adw.PreferencesGroup()
        app_group.set_direction(direction)
        app_group.set_title(_('معلومات التطبيق'))
        version_row = Adw.ActionRow()
        version_row.set_direction(direction)
        version_row.set_title(_('الإصدار'))
        version_row.set_subtitle(str(__version__))
        app_group.add(version_row)
        description_row = Adw.ActionRow()
        description_row.set_direction(direction)
        description_row.set_title(_('التقنيات المستخدمة'))
        description_row.set_subtitle("GTK4 · libadwaita · yt-dlp · FFmpeg")
        app_group.add(description_row)
        content.append(app_group)

        system_group = Adw.PreferencesGroup()
        system_group.set_direction(direction)
        system_group.set_title(_('مكونات النظام'))
        component_rows = {}
        for label, value in (
            ("Python", python_version),
            ("GTK", gtk_version),
            ("libadwaita", adw_version),
            ("yt-dlp", _('جارٍ الفحص...')),
            ("FFmpeg", _('جارٍ الفحص...')),
        ):
            row = Adw.ActionRow()
            row.set_direction(direction)
            row.set_title(label)
            row.set_subtitle(value)
            system_group.add(row)
            component_rows[label] = row
        content.append(system_group)

        diagnostic_group = Adw.PreferencesGroup()
        diagnostic_group.set_direction(direction)
        diagnostic_group.set_title(_('معلومات التشخيص'))
        copy_row = Adw.ActionRow()
        copy_row.set_direction(direction)
        copy_row.set_title(_('نسخ معلومات التشخيص'))
        copy_row.set_subtitle(_('تتضمن إصدار التطبيق ومكونات التشغيل'))
        copy_button = Gtk.Button(label=_('نسخ'))
        copy_button.set_valign(Gtk.Align.CENTER)
        copy_button.connect(
            "clicked",
            lambda *_: self._copy_diagnostic_text(
                copy_button, getattr(self, "_about_diagnostic_text", "")
            ),
        )
        copy_row.add_suffix(copy_button)
        diagnostic_group.add(copy_row)
        content.append(diagnostic_group)

        self._about_diagnostic_text = (
            f"AHS MediaDL {__version__}\nPython {python_version}\n"
            f"GTK {gtk_version}\nlibadwaita {adw_version}{_('\nyt-dlp جارٍ الفحص...\n')}"
            f"{_('FFmpeg جارٍ الفحص...')}"
        )

        def inspect_tools():
            try:
                ytdlp_info = self.runtime.tools_manager.active_tool_info("yt-dlp")
                ytdlp_version = ytdlp_info.version or (
                    _('متاح') if ytdlp_info.available else _('غير متاح')
                )
            except Exception:
                ytdlp_version = _('غير معروف')
            try:
                ffmpeg = self.runtime.ffmpeg_service.detect()
                ffmpeg_version = ffmpeg.version or (
                    _('متاح') if ffmpeg.available else _('غير متاح')
                )
            except Exception:
                ffmpeg_version = _('غير معروف')
            GLib.idle_add(
                self._apply_about_tool_versions,
                ytdlp_version,
                ffmpeg_version,
                component_rows,
                __version__,
                python_version,
                gtk_version,
                adw_version,
            )

        threading.Thread(
            target=inspect_tools,
            daemon=True,
            name="ahs-about-tool-inspection",
        ).start()

    def _apply_about_tool_versions(
        self, ytdlp_version, ffmpeg_version, component_rows,
        app_version, python_version, gtk_version, adw_version,
    ):
        component_rows["yt-dlp"].set_subtitle(ytdlp_version)
        component_rows["FFmpeg"].set_subtitle(ffmpeg_version)
        self._about_diagnostic_text = (
            f"AHS MediaDL {app_version}\nPython {python_version}\n"
            f"GTK {gtk_version}\nlibadwaita {adw_version}\n"
            f"yt-dlp {ytdlp_version}\nFFmpeg {ffmpeg_version}"
        )
        return False

    def _on_exit_requested(self, *_):
        self.close()

    def _toast(self, msg):
        if not self.config.get("in_app_notifications", True):
            return
        self.toast_overlay.add_toast(Adw.Toast.new(msg))
