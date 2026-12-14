"""SettingsViewMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label, is_rtl

from gi.repository import Gtk, Adw, GLib, Gio
import os
from ..services.playlist_service import SMART_SUBTITLE_LANGUAGES
from ..storage.json_store import save_config
from ..ui.settings import AUDIO_FORMATS, QUICK_VIDEO_HEIGHTS, reset_known_settings
from ..ui.settings_presentation import SETTINGS_SECTIONS
from ..ui.download_options import SUBTITLE_FORMATS, VIDEO_CONTAINERS


class SettingsViewMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _save_setting(self, key, value):
        previous = self.config.get(key)
        self.config[key] = value
        try:
            save_config(self.config)
        except Exception as exc:
            if previous is None:
                self.config.pop(key, None)
            else:
                self.config[key] = previous
            application = self.get_application()
            if application is not None:
                application.config = self.config
            self._toast(f"{_('تعذر حفظ الإعداد: ')}{exc}")
            return False
        application = self.get_application()
        if application is not None:
            application.config = self.config
        if key == "download_dir":
            self.download_dir = value
        elif key == "max_concurrent_downloads":
            self.runtime.queue.set_max_concurrent(value)
        elif key in {"yt_dlp_preference", "ffmpeg_preference"}:
            if self.runtime.has_pending_tasks():
                if previous is None:
                    self.config.pop(key, None)
                else:
                    self.config[key] = previous
                try:
                    save_config(self.config)
                except Exception:
                    pass
                self._toast(_('لا يمكن تغيير مصدر الأدوات أثناء وجود تحميلات في قائمة الانتظار أو أثناء تشغيلها'))
                return False
            try:
                self.runtime.configure_tool_preferences(
                    yt_dlp=self.config.get("yt_dlp_preference", "auto"),
                    ffmpeg=self.config.get("ffmpeg_preference", "auto"),
                )
            except Exception as exc:
                if previous is None:
                    self.config.pop(key, None)
                else:
                    self.config[key] = previous
                try:
                    save_config(self.config)
                except Exception:
                    pass
                self._toast(f"{_('تعذر تغيير مصدر الأداة: ')}{exc}")
                return False
            self._refresh_tool_status()
        return True

    @staticmethod
    def _make_settings_card(icon_name, title, subtitle, callback):
        """Build a compact, RTL-friendly settings section card."""
        direction = Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        button = Gtk.Button()
        button.add_css_class("card")
        button.add_css_class("ahs-settings-card")
        button.set_hexpand(True)
        button.set_size_request(-1, 104)
        button.set_tooltip_text(f"{_('فتح قسم ')}{title}")

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        content.set_direction(direction)
        content.add_css_class("ahs-settings-card-content")

        # CenterBox gives the icon a real centered allocation inside the
        # square. A vertical Gtk.Box only stacks its child at the top; the
        # child's valign does not center it in the Box's unused height.
        icon_well = Gtk.CenterBox()
        icon_well.set_size_request(48, 48)
        icon_well.set_halign(Gtk.Align.CENTER)
        icon_well.set_valign(Gtk.Align.CENTER)
        icon_well.add_css_class("ahs-settings-icon-well")
        image = Gtk.Image.new_from_icon_name(icon_name)
        image.set_pixel_size(22)
        image.set_halign(Gtk.Align.CENTER)
        image.set_valign(Gtk.Align.CENTER)
        icon_well.set_center_widget(image)
        content.append(icon_well)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        text_box.set_direction(direction)
        text_box.set_hexpand(True)
        text_box.set_valign(Gtk.Align.CENTER)
        heading = Gtk.Label(label=title)
        heading.set_hexpand(True)
        heading.set_halign(Gtk.Align.FILL)
        align_label(heading)
        heading.add_css_class("title-4")
        heading.add_css_class("ahs-settings-card-title")
        text_box.append(heading)

        description = Gtk.Label(label=subtitle)
        description.set_hexpand(True)
        description.set_halign(Gtk.Align.FILL)
        align_label(description)
        description.set_wrap(True)
        description.set_max_width_chars(36)
        description.add_css_class("dim-label")
        description.add_css_class("ahs-settings-card-subtitle")
        text_box.append(description)
        content.append(text_box)

        arrow = Gtk.Image.new_from_icon_name(
            "go-next-symbolic" if is_rtl() else "go-previous-symbolic"
        )
        arrow.set_pixel_size(16)
        arrow.add_css_class("dim-label")
        arrow.set_valign(Gtk.Align.CENTER)
        content.append(arrow)

        button.set_child(content)
        button.connect("clicked", callback)
        return button

    def _on_settings(self, *_):
        """Open the embedded settings page, building it only on first use."""
        if getattr(self, "settings_page", None) is None:
            self._build_settings_page()
        self._switch_main_page("settings")

    def _build_settings_page(self):
        """Build the complete settings UI without opening a second window."""
        self._tool_status_generation = getattr(self, "_tool_status_generation", 0) + 1
        page_root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        direction = Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        page_root.set_direction(direction)
        page_root.add_css_class("ahs-settings-page")

        page_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        page_header.set_direction(direction)
        page_header.set_margin_top(16)
        page_header.set_margin_bottom(12)
        page_header.set_margin_start(20)
        page_header.set_margin_end(20)

        heading_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        heading_box.set_direction(direction)
        heading_box.set_hexpand(True)
        page_title_label = Gtk.Label(label=_('الإعدادات'))
        page_title_label.set_hexpand(True)
        page_title_label.set_halign(Gtk.Align.FILL)
        align_label(page_title_label)
        page_title_label.add_css_class("title-2")
        heading_box.append(page_title_label)

        back = Gtk.Button()
        back.set_icon_name(
            "go-next-symbolic" if is_rtl() else "go-previous-symbolic"
        )
        back.set_tooltip_text(_('رجوع'))
        back.set_visible(False)
        # The main content HeaderBar already displays "Settings" on the home
        # page. Keep this in-page header only for individual settings sections.
        page_header.set_visible(False)
        page_header.append(heading_box)
        page_header.append(back)
        page_root.append(page_header)

        stack = Gtk.Stack()
        stack.set_direction(direction)
        stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        stack.set_vexpand(True)
        page_root.append(stack)
        self.settings_page = page_root
        self.main_page_stack.add_named(page_root, "settings")

        home_scroll = Gtk.ScrolledWindow()
        home_scroll.set_direction(direction)
        home_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        home_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        home_box.add_css_class("ahs-settings-home")
        home_box.set_direction(direction)
        home_box.set_margin_top(24)
        home_box.set_margin_bottom(24)
        home_box.set_margin_start(24)
        home_box.set_margin_end(24)

        grid = Gtk.Grid()
        grid.set_direction(direction)
        grid.set_column_spacing(14)
        grid.set_row_spacing(14)
        grid.set_column_homogeneous(True)
        for index, (name, icon, label, subtitle) in enumerate(SETTINGS_SECTIONS):
            card = self._make_settings_card(
                icon, label, subtitle,
                lambda _button, page=name: show_page(page),
            )
            grid.attach(card, index % 2, index // 2, 1, 1)
        home_box.append(grid)

        reset_panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        reset_panel.set_direction(direction)
        reset_panel.add_css_class("ahs-settings-reset-card")
        reset_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        reset_text.set_direction(direction)
        reset_text.set_hexpand(True)
        reset_title = Gtk.Label(label=_('استعادة الإعدادات الافتراضية'))
        reset_title.set_hexpand(True)
        reset_title.set_halign(Gtk.Align.FILL)
        align_label(reset_title)
        reset_title.add_css_class("heading")
        reset_text.append(reset_title)
        reset_description = Gtk.Label(
            label=_('إرجاع خيارات التطبيق المعروفة إلى قيمها الافتراضية.')
        )
        reset_description.set_hexpand(True)
        reset_description.set_halign(Gtk.Align.FILL)
        align_label(reset_description)
        reset_description.set_wrap(True)
        reset_description.add_css_class("dim-label")
        reset_text.append(reset_description)
        reset_panel.append(reset_text)
        reset_button = Gtk.Button(label=_('استعادة'))
        reset_button.add_css_class("destructive-action")
        reset_button.set_valign(Gtk.Align.CENTER)

        def confirm_reset_settings(*_args):
            confirmation = Adw.AlertDialog.new(
                _('استعادة الإعدادات الافتراضية؟'),
                _('سيتم إرجاع إعدادات التطبيق المعروفة إلى قيمها الافتراضية. لن يتم حذف ملفات التنزيلات أو سجلها.'),
            )
            confirmation.add_response("cancel", _('إلغاء'))
            confirmation.add_response("reset", _('استعادة الإعدادات'))
            confirmation.set_default_response("cancel")
            confirmation.set_close_response("cancel")
            confirmation.connect(
                "response",
                lambda _dialog, response: self._reset_settings() if response == "reset" else None,
            )
            confirmation.present(self)

        reset_button.connect("clicked", confirm_reset_settings)
        reset_panel.append(reset_button)
        home_box.append(reset_panel)
        home_scroll.set_child(home_box)
        stack.add_named(home_scroll, "home")

        def add_page(name, page_title, groups):
            page = Adw.PreferencesPage()
            page.set_direction(direction)
            for group in groups:
                group.set_direction(direction)
                page.add(group)
            stack.add_named(page, name)
            return page

        def show_page(name):
            stack.set_visible_child_name(name)
            page_titles = {
                "home": _('الإعدادات'),
                "general": _('عام'),
                "downloads": _('التنزيلات'),
                "quick": _('التحميل السريع'),
                "playlist": _('قوائم التشغيل'),
                "tools": _('الأدوات'),
                "advanced": _('متقدم'),
            }
            page_title_label.set_text(page_titles.get(name, page_titles["home"]))
            page_header.set_visible(name != "home")
            back.set_visible(name != "home")

            if name == "tools":
                self._refresh_tool_status()

        back.connect("clicked", lambda *_: show_page("home"))

        # Application language is persisted immediately and applied on next launch.
        language_group = Adw.PreferencesGroup()
        language_group.set_title(_("اللغة"))
        language_group.set_description(
            _("يتطلب إعادة تشغيل التطبيق لتطبيق اللغة واتجاه الواجهة")
        )
        language_row = Adw.ComboRow()
        language_row.set_title(_("لغة التطبيق"))
        language_row.set_model(Gtk.StringList.new([_("العربية"), _("الإنجليزية")]))
        language_values = ("ar", "en")
        current_language = self.config.get("language", "ar")
        language_row.set_selected(language_values.index(current_language))

        def update_application_language(row, *_args):
            selected = row.get_selected()
            if selected >= len(language_values):
                return
            selected_language = language_values[selected]
            if selected_language == self.config.get("language", "ar"):
                return
            if self._save_setting("language", selected_language):
                self._toast(_("سيتم تطبيق اللغة الجديدة بعد إعادة تشغيل AHS MediaDL"))

        language_row.connect("notify::selected", update_application_language)
        language_group.add(language_row)

        # General preferences.
        general_group = Adw.PreferencesGroup()
        general_group.set_title(_('الإشعارات'))
        general_group.set_description(_('تحكم في رسائل الحالة داخل التطبيق وإشعارات سطح المكتب.'))
        in_app = Adw.SwitchRow()
        in_app.set_title(_('إشعارات داخل التطبيق'))
        in_app.set_subtitle(_('رسائل الحالة والتنبيهات داخل نافذة التطبيق'))
        in_app.set_active(self.config.get("in_app_notifications", True))
        in_app.connect("notify::active", lambda row, *_: self._save_setting("in_app_notifications", row.get_active()))
        general_group.add(in_app)
        system = Adw.SwitchRow()
        system.set_title(_('إشعارات النظام'))
        system.set_subtitle(_('إظهار إشعار سطح المكتب عند اكتمال التحميل أو فشله'))
        system.set_active(self.config.get("system_notifications", False))
        system.connect("notify::active", lambda row, *_: self._save_setting("system_notifications", row.get_active()))
        general_group.add(system)
        add_page("general", _('عام'), [language_group, general_group])

        # Downloads preferences.
        downloads_group = Adw.PreferencesGroup()
        downloads_group.set_title(_('الحفظ الافتراضي'))
        downloads_group.set_description(_('حدد المكان الذي تُحفظ فيه الملفات الجديدة.'))
        path_row = Adw.ActionRow()
        path_row.set_title(_('مجلد الحفظ الافتراضي'))
        path_row.set_subtitle(self.download_dir)
        choose_path = Gtk.Button(label=_('تغيير'))
        choose_path.set_valign(Gtk.Align.CENTER)
        path_row.add_suffix(choose_path)
        downloads_group.add(path_row)

        def choose_default_path(*_args):
            chooser = Gtk.FileDialog()
            chooser.set_title(_('اختر مجلد الحفظ الافتراضي'))
            try:
                chooser.set_initial_folder(Gio.File.new_for_path(self.download_dir))
            except Exception:
                pass

            def done(dialog, result):
                try:
                    folder = dialog.select_folder_finish(result)
                    if folder and folder.get_path():
                        path = os.path.abspath(os.path.expanduser(folder.get_path()))
                        if self._save_setting("download_dir", path):
                            path_row.set_subtitle(path)
                except GLib.Error:
                        return

            chooser.select_folder(self, None, done)

        choose_path.connect("clicked", choose_default_path)

        ask_path = Adw.SwitchRow()
        ask_path.set_title(_('السؤال عن مجلد الحفظ كل مرة'))
        ask_path.set_subtitle(_('يطبق على التنزيل العادي؛ التحميل السريع يستخدم المجلد الافتراضي'))
        ask_path.set_active(self.config.get("ask_download_dir", False))
        ask_path.connect("notify::active", lambda row, *_: self._save_setting("ask_download_dir", row.get_active()))
        downloads_group.add(ask_path)

        format_group = Adw.PreferencesGroup()
        format_group.set_title(_('خيارات التنزيل'))
        format_group.set_description(_('حدد صيغ الملفات والغلاف والبيانات الوصفية والترجمة.'))
        prefer_mp4 = Adw.SwitchRow()
        prefer_mp4.set_title(_('تفضيل MP4 عند توفره'))
        prefer_mp4.set_subtitle(_('يختار MP4 الأصلي عند تساوي الجودة دون إعادة ترميز الفيديو'))
        prefer_mp4.set_active(self.config.get("prefer_mp4", True))
        prefer_mp4.connect("notify::active", lambda row, *_: self._save_setting("prefer_mp4", row.get_active()))
        format_group.add(prefer_mp4)

        embed_thumb = Adw.SwitchRow()
        embed_thumb.set_title(_('تضمين الصورة المصغّرة'))
        embed_thumb.set_subtitle(_('إضافة صورة الغلاف إلى الملف النهائي عند دعم الصيغة'))
        embed_thumb.set_active(self.config.get("embed_thumbnail", True))
        embed_thumb.connect("notify::active", lambda row, *_: self._save_setting("embed_thumbnail", row.get_active()))
        format_group.add(embed_thumb)

        embed_meta = Adw.SwitchRow()
        embed_meta.set_title(_('تضمين البيانات الوصفية'))
        embed_meta.set_subtitle(_('إضافة العنوان والقناة والتاريخ إلى الملف النهائي'))
        embed_meta.set_active(self.config.get("embed_metadata", True))
        embed_meta.connect("notify::active", lambda row, *_: self._save_setting("embed_metadata", row.get_active()))
        format_group.add(embed_meta)

        normal_audio = Adw.ComboRow()
        normal_audio.set_title(_('صيغة تحويل الصوت'))
        normal_audio.set_subtitle(_('تطبق عند اختيار تحويل الصوت من نافذة الفحص'))
        audio_model = Gtk.StringList.new([value.upper() for value in AUDIO_FORMATS])
        normal_audio.set_model(audio_model)
        normal_audio.set_selected(AUDIO_FORMATS.index(self.config.get("audio_format", "mp3")))
        normal_audio.connect(
            "notify::selected",
            lambda row, *_: self._save_setting("audio_format", AUDIO_FORMATS[row.get_selected()])
            if row.get_selected() < len(AUDIO_FORMATS) else None,
        )
        format_group.add(normal_audio)

        video_container = Adw.ComboRow()
        video_container.set_title(_('صيغة الفيديو الافتراضية'))
        video_container.set_subtitle(_('إعادة تغليف MP4 أو MKV دون إعادة ترميز؛ تلقائي يستخدم اختيار الجودة المعتاد'))
        video_container_values = VIDEO_CONTAINERS
        video_container.set_model(Gtk.StringList.new([_('تلقائي'), "MP4", "MKV"]))
        current_container = self.config.get("video_container", "auto")
        video_container.set_selected(
            video_container_values.index(current_container)
            if current_container in video_container_values else 0
        )
        video_container.connect(
            "notify::selected",
            lambda row, *_: self._save_setting(
                "video_container", video_container_values[row.get_selected()]
            ) if row.get_selected() < len(video_container_values) else None,
        )
        format_group.add(video_container)

        default_subtitle_format = Adw.ComboRow()
        default_subtitle_format.set_title(_('صيغة الترجمة الافتراضية'))
        default_subtitle_format.set_model(
            Gtk.StringList.new([value.upper() for value in SUBTITLE_FORMATS])
        )
        current_subtitle_format = self.config.get("subtitle_format", "srt")
        default_subtitle_format.set_selected(
            SUBTITLE_FORMATS.index(current_subtitle_format)
            if current_subtitle_format in SUBTITLE_FORMATS else 0
        )
        default_subtitle_format.connect(
            "notify::selected",
            lambda row, *_: self._save_setting(
                "subtitle_format", SUBTITLE_FORMATS[row.get_selected()]
            ) if row.get_selected() < len(SUBTITLE_FORMATS) else None,
        )
        format_group.add(default_subtitle_format)

        embed_default_subtitles = Adw.SwitchRow()
        embed_default_subtitles.set_title(_('دمج الترجمة افتراضيًا داخل الفيديو'))
        embed_default_subtitles.set_subtitle(_('عند الإيقاف تُحفظ الترجمة المحددة كملف منفصل'))
        embed_default_subtitles.set_active(self.config.get("embed_subtitles", False))
        embed_default_subtitles.connect(
            "notify::active",
            lambda row, *_: self._save_setting("embed_subtitles", row.get_active()),
        )
        format_group.add(embed_default_subtitles)
        add_page("downloads", _('التنزيلات'), [downloads_group, format_group])

        # Quick Download preferences.
        quick_group = Adw.PreferencesGroup()
        quick_group.set_title(_('فيديو سريع'))
        quick_group.set_description(_('اختر الحد الأقصى لجودة الفيديو في التحميل السريع.'))
        max_height = Adw.ComboRow()
        max_height.set_title(_('أقصى جودة فيديو'))
        max_height.set_subtitle(_('أفضل جودة متاحة دون تجاوز الحد المحدد'))
        height_labels = [_('أفضل جودة متاحة')] + [f"{value}p" for value in QUICK_VIDEO_HEIGHTS]
        height_model = Gtk.StringList.new(height_labels)
        max_height.set_model(height_model)
        current_height = self.config.get("quick_video_max_height")
        height_index = 0 if current_height is None else QUICK_VIDEO_HEIGHTS.index(current_height) + 1
        max_height.set_selected(height_index)
        max_height.connect(
            "notify::selected",
            lambda row, *_: self._save_setting(
                "quick_video_max_height",
                None if row.get_selected() == 0 else QUICK_VIDEO_HEIGHTS[row.get_selected() - 1],
            ) if row.get_selected() <= len(QUICK_VIDEO_HEIGHTS) else None,
        )
        quick_group.add(max_height)

        quick_audio_group = Adw.PreferencesGroup()
        quick_audio_group.set_title(_('صوت سريع'))
        quick_audio_group.set_description(_('حدد الصيغة التي يستخدمها وضع تحميل الصوت السريع.'))
        quick_audio = Adw.ComboRow()
        quick_audio.set_title(_('صيغة الصوت'))
        quick_audio.set_subtitle(_('يتم الحصول على أفضل مصدر صوت أصلي ثم تحويله إلى الصيغة المحددة'))
        quick_audio_model = Gtk.StringList.new([value.upper() for value in AUDIO_FORMATS])
        quick_audio.set_model(quick_audio_model)
        quick_audio.set_selected(AUDIO_FORMATS.index(self.config.get("quick_audio_format", "mp3")))
        quick_audio.connect(
            "notify::selected",
            lambda row, *_: self._save_setting("quick_audio_format", AUDIO_FORMATS[row.get_selected()])
            if row.get_selected() < len(AUDIO_FORMATS) else None,
        )
        quick_audio_group.add(quick_audio)
        add_page("quick", _('التحميل السريع'), [quick_group, quick_audio_group])

        # Playlist and smart subtitle preferences.
        playlist_subtitles_group = Adw.PreferencesGroup()
        playlist_subtitles_group.set_title(_('الترجمة الذكية'))
        playlist_subtitles_group.set_description(_('حدد اللغات المفضلة وطريقة حفظ ترجمة عناصر القائمة.'))
        smart_switch = Adw.SwitchRow()
        smart_switch.set_title(_('تفعيل الترجمة الذكية لقوائم التشغيل'))
        smart_switch.set_subtitle(_('يفحص ترجمة كل فيديو عند بدء تحميله؛ لا يطبق على التحميل السريع'))
        smart_switch.set_active(self.config.get("playlist_smart_subtitles", False))
        smart_switch.connect(
            "notify::active",
            lambda row, *_: self._save_setting("playlist_smart_subtitles", row.get_active()),
        )
        playlist_subtitles_group.add(smart_switch)

        language_codes = [code for code, _label in SMART_SUBTITLE_LANGUAGES]
        language_labels = [label for _code, label in SMART_SUBTITLE_LANGUAGES]
        primary_language = Adw.ComboRow()
        primary_language.set_title(_('اللغة الأساسية'))
        primary_language.set_subtitle(_('اللغة التي لها الأولوية الأولى'))
        primary_language.set_model(Gtk.StringList.new(language_labels))
        primary_current = self.config.get("playlist_primary_language", "ar")
        primary_language.set_selected(language_codes.index(primary_current))
        secondary_language = Adw.ComboRow()
        secondary_language.set_title(_('اللغة الثانوية'))
        secondary_language.set_subtitle(_('لا يمكن اختيار نفس اللغة الأساسية'))
        secondary_language.set_model(Gtk.StringList.new(language_labels))
        secondary_current = self.config.get("playlist_secondary_language", "en")
        secondary_language.set_selected(language_codes.index(secondary_current))

        def update_primary(row, *_):
            index = row.get_selected()
            if index >= len(language_codes):
                return
            code = language_codes[index]
            self._save_setting("playlist_primary_language", code)
            if code == self.config.get("playlist_secondary_language"):
                replacement = next(value for value in language_codes if value != code)
                secondary_language.set_selected(language_codes.index(replacement))
                self._save_setting("playlist_secondary_language", replacement)

        def update_secondary(row, *_):
            index = row.get_selected()
            if index >= len(language_codes):
                return
            code = language_codes[index]
            if code == self.config.get("playlist_primary_language"):
                return
            self._save_setting("playlist_secondary_language", code)

        primary_language.connect("notify::selected", update_primary)
        secondary_language.connect("notify::selected", update_secondary)
        playlist_subtitles_group.add(primary_language)
        playlist_subtitles_group.add(secondary_language)

        any_language = Adw.SwitchRow()
        any_language.set_title(_('السماح بأي لغة عند عدم توفر اللغتين'))
        any_language.set_subtitle(_('يقبل الترجمة اليدوية بأي لغة، ثم الترجمة التلقائية الأصلية المتاحة؛ لا يقبل الترجمة المولّدة'))
        any_language.set_active(self.config.get("playlist_allow_any_language", False))
        any_language.connect(
            "notify::active",
            lambda row, *_: self._save_setting("playlist_allow_any_language", row.get_active()),
        )
        playlist_subtitles_group.add(any_language)

        embed_playlist_subtitles = Adw.SwitchRow()
        embed_playlist_subtitles.set_title(_('دمج الترجمة داخل الفيديو'))
        embed_playlist_subtitles.set_subtitle(_('عند الإيقاف تُحفظ ملفات الترجمة بجانب الفيديو'))
        embed_playlist_subtitles.set_active(self.config.get("playlist_subtitle_embed", False))
        embed_playlist_subtitles.connect(
            "notify::active",
            lambda row, *_: self._save_setting("playlist_subtitle_embed", row.get_active()),
        )
        playlist_subtitles_group.add(embed_playlist_subtitles)

        subtitle_format = Adw.ComboRow()
        subtitle_format.set_title(_('صيغة ملف الترجمة'))
        subtitle_formats = ("srt", "vtt", "ass", "lrc")
        subtitle_format.set_model(Gtk.StringList.new([value.upper() for value in subtitle_formats]))
        subtitle_format.set_selected(subtitle_formats.index(self.config.get("playlist_subtitle_format", "srt")))
        subtitle_format.connect(
            "notify::selected",
            lambda row, *_: self._save_setting("playlist_subtitle_format", subtitle_formats[row.get_selected()])
            if row.get_selected() < len(subtitle_formats) else None,
        )
        playlist_subtitles_group.add(subtitle_format)

        mix_group = Adw.PreferencesGroup()
        mix_group.set_title(_('قوائم YouTube Mix الديناميكية'))
        mix_group.set_description(_('تحكم في عدد العناصر التي يجلبها التطبيق من قوائم Mix فقط.'))
        mix_limit_row = Adw.ComboRow()
        mix_limit_row.set_title(_('الحد الأقصى لفيديوهات Mix'))
        mix_limit_row.set_subtitle(_('لا يطبق هذا الحد على قوائم التشغيل العادية'))
        mix_values = (25, 50, 100, 200, 400, "custom")
        mix_labels = ["25", "50", "100", "200", "400", _('مخصص')]
        mix_limit_row.set_model(Gtk.StringList.new(mix_labels))
        current_mix_limit = self.config.get("playlist_mix_limit", 25)
        mix_index = mix_values.index(current_mix_limit) if current_mix_limit in mix_values else 5
        mix_limit_row.set_selected(mix_index)
        mix_group.add(mix_limit_row)

        custom_limit_row = Adw.ActionRow()
        custom_limit_row.set_title(_('العدد المخصص (1–500)'))
        custom_limit_spin = Gtk.SpinButton.new_with_range(1, 500, 1)
        custom_limit_spin.set_value(self.config.get("playlist_mix_custom_limit", 25))
        custom_limit_spin.set_valign(Gtk.Align.CENTER)
        custom_limit_row.add_suffix(custom_limit_spin)
        custom_limit_row.set_activatable_widget(custom_limit_spin)
        custom_limit_row.set_visible(current_mix_limit == "custom")
        custom_limit_spin.connect(
            "value-changed",
            lambda spin: self._save_setting("playlist_mix_custom_limit", spin.get_value_as_int()),
        )
        mix_group.add(custom_limit_row)

        def update_mix_limit(row, *_):
            index = row.get_selected()
            if index >= len(mix_values):
                return
            value = mix_values[index]
            custom_limit_row.set_visible(value == "custom")
            self._save_setting("playlist_mix_limit", value)

        mix_limit_row.connect("notify::selected", update_mix_limit)
        add_page("playlist", _('قوائم التشغيل'), [playlist_subtitles_group, mix_group])

        # Tools Manager preferences.
        tools_page_group = Adw.PreferencesGroup()
        tools_page_group.set_title(_('إصدارات الأدوات'))
        tools_page_group.set_description(
            _('يستخدم التطبيق نسخة النظام تلقائيًا عند توفرها، ثم النسخة الداخلية. أي تنزيل أو تحديث لنسخة التطبيق يحتاج موافقتك.')
        )

        self._tool_status_labels = {}
        self._tool_progress_bars = {}
        self._tool_install_buttons = {}
        self._tool_preference_rows = {}
        self._js_runtime_status_row = None
        tool_titles = {"yt-dlp": "yt-dlp", "ffmpeg": _('FFmpeg وFFprobe')}
        for tool_name in ("yt-dlp", "ffmpeg"):
            tool_row = Adw.ActionRow()
            tool_row.set_title(tool_titles[tool_name])
            tool_row.set_subtitle(_('جارٍ فحص الأدوات المحلية...'))
            install_button = Gtk.Button(label=_('تثبيت / تحديث نسخة التطبيق'))
            install_button.set_valign(Gtk.Align.CENTER)
            install_button.connect("clicked", lambda _button, name=tool_name: self._start_managed_tool_install(name))
            tool_row.add_suffix(install_button)
            tools_page_group.add(tool_row)
            self._tool_status_labels[tool_name] = tool_row
            self._tool_install_buttons[tool_name] = install_button

            progress_row = Adw.ActionRow()
            progress_row.set_title(_('تقدم العملية'))
            progress = Gtk.ProgressBar()
            progress.set_show_text(True)
            progress.set_size_request(190, -1)
            progress.set_valign(Gtk.Align.CENTER)
            progress.set_visible(False)
            progress_row.add_suffix(progress)
            tools_page_group.add(progress_row)
            self._tool_progress_bars[tool_name] = progress

        js_runtime_row = Adw.ActionRow()
        js_runtime_row.set_title(_('دعم YouTube ومحركات JavaScript'))
        js_runtime_row.set_subtitle(_('جارٍ فحص Deno وNode.js وQuickJS وحزمة yt-dlp-ejs...'))
        tools_page_group.add(js_runtime_row)
        self._js_runtime_status_row = js_runtime_row

        source_group = Adw.PreferencesGroup()
        source_group.set_title(_('اختيار مصدر الأدوات'))
        source_values = ("auto", "system", "managed")
        source_labels = (_('تلقائي (النظام أولًا)'), _('نسخة النظام'), _('نسخة التطبيق'))
        for tool_name, config_key, title, subtitle in (
            ("yt-dlp", "yt_dlp_preference", _('مصدر yt-dlp'), _('نسخة yt-dlp التي يستخدمها محرك الفحص والتنزيل فعليًا')),
            ("ffmpeg", "ffmpeg_preference", _('مصدر FFmpeg'), _('يستخدم FFmpeg وFFprobe من المصدر نفسه')),
        ):
            source_row = Adw.ComboRow()
            source_row.set_title(title)
            source_row.set_subtitle(subtitle)
            source_row.set_model(Gtk.StringList.new(list(source_labels)))
            current_value = self.config.get(config_key, "auto")
            source_row.set_selected(source_values.index(current_value) if current_value in source_values else 0)
            source_row.connect(
                "notify::selected",
                lambda row, *_args, name=tool_name, key=config_key, choices=source_values:
                    self._on_tool_preference_selected(name, key, row, choices),
            )
            source_group.add(source_row)
            self._tool_preference_rows[tool_name] = source_row

        check_row = Adw.ActionRow()
        check_row.set_title(_('التحقق من التحديثات'))
        check_row.set_subtitle(_('يقارن النسخ المثبتة بأحدث الإصدارات المنشورة'))
        check_button = Gtk.Button(label=_('تحقق الآن'))
        check_button.set_valign(Gtk.Align.CENTER)
        check_button.connect("clicked", self._start_tool_update_check)
        check_row.add_suffix(check_button)
        source_group.add(check_row)
        self.tools_check_button = check_button

        notes_group = Adw.PreferencesGroup()
        notes_group.set_title(_('ملاحظات الأمان والتحديث'))
        notes = Gtk.Label(
            label=(
                _('• لا يتم تنزيل أي أداة دون موافقتك الصريحة.\n• النسخ الداخلية تُحفظ داخل مجلد بيانات AHS-MediaDL فقط.\n• التطبيق لا يحدّث حزم النظام ولا يستخدم sudo؛ تحديث نسخة النظام يتم من مدير حزم Fedora.\n• نسخة FFmpeg الداخلية تستخدم بناء LGPL ثابتًا، وتُفحص بصمة SHA-256 قبل التثبيت.')
            )
        )
        notes.set_wrap(True)
        align_label(notes)
        notes.add_css_class("dim-label")
        notes_group.add(notes)
        add_page("tools", _('الأدوات'), [tools_page_group, source_group, notes_group])
        # Advanced preferences.
        advanced_group = Adw.PreferencesGroup()
        advanced_group.set_title(_('إدارة الأداء'))
        advanced_group.set_description(_('وازن بين عدد التنزيلات المتزامنة وسلوك إعادة المحاولة.'))
        concurrency = Adw.ComboRow()
        concurrency.set_title(_('عدد التحميلات المتزامنة'))
        concurrency.set_subtitle(_('تغيير الحد لا يوقف التحميلات التي تعمل حاليًا'))
        concurrency_values = tuple(range(1, 11))
        concurrency.set_model(Gtk.StringList.new([str(value) for value in concurrency_values]))
        concurrency.set_selected(self.config.get("max_concurrent_downloads", 3) - 1)
        concurrency.connect(
            "notify::selected",
            lambda row, *_: self._save_setting("max_concurrent_downloads", concurrency_values[row.get_selected()])
            if row.get_selected() < len(concurrency_values) else None,
        )
        advanced_group.add(concurrency)

        retry = Adw.ComboRow()
        retry.set_title(_('عدد محاولات إعادة التنزيل'))
        retry.set_subtitle(_('لأخطاء الاتصال المؤقتة فقط؛ مع انتظار تصاعدي بين المحاولات'))
        retry.set_model(Gtk.StringList.new([str(value) for value in (1, 2, 3, 5, 10)]))
        retry_values = (1, 2, 3, 5, 10)
        retry.set_selected(retry_values.index(self.config.get("retry_attempts", 3)))
        retry.connect(
            "notify::selected",
            lambda row, *_: self._save_setting("retry_attempts", retry_values[row.get_selected()])
            if row.get_selected() < len(retry_values) else None,
        )
        advanced_group.add(retry)
        add_page("advanced", _('متقدم'), [advanced_group])
        stack.set_visible_child_name("home")

    def _reset_settings(self):
        if self.runtime.has_pending_tasks():
            self._toast(_('أنه أو أوقف التحميلات أولًا قبل استعادة الإعدادات الافتراضية'))
            return
        previous = self.config
        restored = reset_known_settings(previous)
        try:
            save_config(restored)
        except Exception as exc:
            self._toast(f"{_('تعذر استعادة الإعدادات الافتراضية: ')}{exc}")
            return
        self.config = restored
        application = self.get_application()
        if application is not None:
            application.config = self.config
        self.download_dir = self.config["download_dir"]
        self.runtime.queue.set_max_concurrent(self.config["max_concurrent_downloads"])
        self.runtime.configure_tool_preferences(
            yt_dlp=self.config.get("yt_dlp_preference", "auto"),
            ffmpeg=self.config.get("ffmpeg_preference", "auto"),
        )
        self._toast(_('تمت استعادة الإعدادات الافتراضية'))
        old_page = getattr(self, "settings_page", None)
        if old_page is not None:
            self.main_page_stack.remove(old_page)
        self.settings_page = None
        self._build_settings_page()
        self.main_page_stack.set_visible_child_name("settings")
        self.current_page = "settings"
        self.sidebar.set_active_page("settings")
