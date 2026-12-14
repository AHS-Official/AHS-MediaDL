"""AddDialogResultsMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label, is_rtl

from gi.repository import Gtk, Adw, GLib, Gio, Pango
from ..ui.preferences import clear_tracked_rows
from ..ui.view_stack import set_stack_page_visible
from ..ui.settings import AUDIO_FORMATS
from ..ui.download_options import SUBTITLE_FORMATS, VIDEO_CONTAINERS, download_options_from_settings, normalize_download_options
from ..utils import lang_display_name
from ..services.errors import FormatSelectionError, OutputDirectoryError
from ..services.file_service import FileService
from ..services.format_selector import (
    MediaFormat,
    build_format_selector,
    format_option_label,
)
from ..ui.add_dialog_state import (
    QUICK_AUDIO_QUALITY_VALUES,
    QUICK_VIDEO_QUALITY_VALUES,
    quick_quality_label,
)
import os


class AddDialogResultsMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _build_loading_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)

        self.loading_spinner = Gtk.Spinner()
        self.loading_spinner.set_size_request(64, 64)
        box.append(self.loading_spinner)

        self.loading_label = Gtk.Label(label=_('جاري فحص الرابط...'))
        self.loading_label.add_css_class("title-3")
        box.append(self.loading_label)

        sub = Gtk.Label(label=_('قد يستغرق بضع ثوانٍ'))
        sub.add_css_class("dim-label")
        box.append(sub)

        self.main_stack.add_named(box, "loading")

    def _build_results_page(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # ViewSwitcher
        switcher_box = Gtk.Box()
        switcher_box.set_halign(Gtk.Align.CENTER)
        switcher_box.set_margin_top(10)
        switcher_box.set_margin_bottom(10)

        self.results_switcher = Adw.ViewSwitcher()
        self.results_switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        self.results_stack = Adw.ViewStack()
        self.results_switcher.set_stack(self.results_stack)
        switcher_box.append(self.results_switcher)
        outer.append(switcher_box)

        # محتوى الصفحات
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        outer.append(scroll)

        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        scroll.set_child(content_box)

        # التوب الأول: النتيجة
        result_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for side in ("top", "bottom", "start", "end"):
            getattr(result_box, f"set_margin_{side}")(16)
        result_box.set_valign(Gtk.Align.START)

        # Compact horizontal preview: thumbnail on the RTL-leading side,
        # with the video title and metadata beside it.
        result_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        result_header.set_direction((Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR))
        result_header.add_css_class("card")
        result_header.add_css_class("ahs-result-card")

        thumb_overlay = Gtk.Overlay()
        thumb_overlay.set_size_request(136, 88)
        thumb_overlay.set_halign(Gtk.Align.START)
        thumb_overlay.set_valign(Gtk.Align.START)
        thumb_overlay.add_css_class("ahs-result-thumbnail")

        self.result_thumb = Gtk.Picture()
        self.result_thumb.set_can_shrink(True)
        self.result_thumb.set_size_request(136, 88)
        self.result_thumb.set_content_fit(Gtk.ContentFit.COVER)
        thumb_overlay.set_child(self.result_thumb)

        duration_box = Gtk.Box()
        duration_box.set_halign(Gtk.Align.END)
        duration_box.set_valign(Gtk.Align.END)
        duration_box.set_margin_end(5)
        duration_box.set_margin_bottom(5)
        duration_box.add_css_class("osd")
        duration_box.add_css_class("caption")
        self.result_duration = Gtk.Label()
        self.result_duration.add_css_class("caption")
        duration_box.append(self.result_duration)
        thumb_overlay.add_overlay(duration_box)
        result_header.append(thumb_overlay)

        details_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        details_box.set_direction((Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR))
        details_box.set_hexpand(True)
        details_box.set_valign(Gtk.Align.CENTER)

        self.result_title = Gtk.Label()
        self.result_title.set_wrap(True)
        self.result_title.set_lines(2)
        self.result_title.set_ellipsize(Pango.EllipsizeMode.END)
        align_label(self.result_title)
        self.result_title.add_css_class("title-4")
        details_box.append(self.result_title)

        self.channel_value = self._append_result_metadata(
            details_box, "avatar-default-symbolic", _('القناة')
        )
        self.date_value = self._append_result_metadata(
            details_box, "x-office-calendar-symbolic", _('تاريخ النشر')
        )
        self.views_value = self._append_result_metadata(
            details_box, "view-reveal-symbolic", _('المشاهدات')
        )
        result_header.append(details_box)
        result_box.append(result_header)

        # Per-file output details.  These values are task-local and never
        # update the application's saved download directory.
        self.result_file_group = Adw.PreferencesGroup()
        self.result_file_group.set_title(_('تفاصيل الملف'))

        self.result_filename_row = Adw.EntryRow()
        self.result_filename_row.set_title(_('اسم الملف (بدون الامتداد)'))
        self.result_filename_row.set_text('')
        self.result_file_group.add(self.result_filename_row)

        folder_row = Adw.ActionRow()
        folder_row.set_title(_('مجلد الحفظ'))
        folder_row.set_subtitle(_('يمكنك كتابة المسار أو اختيار مجلد آخر'))
        self.result_folder_entry = Gtk.Entry()
        self.result_folder_entry.set_hexpand(True)
        self.result_folder_entry.set_width_chars(24)
        self.result_folder_entry.set_direction(Gtk.TextDirection.LTR)
        self.result_folder_entry.set_alignment(0.0)
        self.result_folder_entry.set_placeholder_text(_('مسار مجلد الحفظ'))
        self.result_folder_entry.set_tooltip_text(_('مسار مجلد الحفظ'))
        self.result_folder_entry.connect('changed', self._on_result_directory_edited)
        folder_row.add_suffix(self.result_folder_entry)
        self.result_folder_browse_button = Gtk.Button.new_from_icon_name(
            'folder-open-symbolic'
        )
        self.result_folder_browse_button.set_valign(Gtk.Align.CENTER)
        self.result_folder_browse_button.set_tooltip_text(_('اختيار مجلد الحفظ'))
        self.result_folder_browse_button.connect(
            'clicked', self._on_browse_result_directory
        )
        folder_row.add_suffix(self.result_folder_browse_button)
        self.result_file_group.add(folder_row)
        result_box.append(self.result_file_group)

        # Detailed source format selectors for a single scanned video.
        self.result_media_format_group = Adw.PreferencesGroup()
        self.result_media_format_group.set_title(_('جودة وصيغ المصدر'))

        self.result_video_format_row = Adw.ComboRow()
        self.result_video_format_row.set_title(_('صيغة الفيديو'))
        self.result_video_format_row.set_subtitle(
            _('اختر None لتحميل الصوت فقط أو صيغة فيديو متاحة من المصدر')
        )
        self.result_video_formats_store = Gtk.StringList.new([])
        self.result_video_format_row.set_model(self.result_video_formats_store)
        self.result_video_format_row.connect(
            'notify::selected', self._on_media_format_selection_changed
        )
        self.result_media_format_group.add(self.result_video_format_row)

        self.result_audio_format_row = Adw.ComboRow()
        self.result_audio_format_row.set_title(_('صيغة الصوت'))
        self.result_audio_format_row.set_subtitle(
            _('اختر None لتحميل الفيديو فقط أو صيغة صوت متاحة من المصدر')
        )
        self.result_audio_formats_store = Gtk.StringList.new([])
        self.result_audio_format_row.set_model(self.result_audio_formats_store)
        self.result_audio_format_row.connect(
            'notify::selected', self._on_media_format_selection_changed
        )
        self.result_media_format_group.add(self.result_audio_format_row)
        result_box.append(self.result_media_format_group)

        # Playlist quality controls intentionally stay lightweight. Unlike a
        # single-video scan, playlists do not enumerate source formats first.
        format_group = Adw.PreferencesGroup()
        format_group.set_title(_('جودة التنزيل'))

        self.playlist_video_quality_values = QUICK_VIDEO_QUALITY_VALUES
        self.playlist_audio_quality_values = QUICK_AUDIO_QUALITY_VALUES

        self.playlist_video_quality_row = Adw.ComboRow()
        self.playlist_video_quality_row.set_title(_('جودة الفيديو'))
        self.playlist_video_quality_row.set_model(Gtk.StringList.new([
            quick_quality_label(value) for value in self.playlist_video_quality_values
        ]))
        self.playlist_video_quality_row.set_selected(0)
        format_group.add(self.playlist_video_quality_row)

        self.playlist_audio_quality_row = Adw.ComboRow()
        self.playlist_audio_quality_row.set_title(_('جودة الصوت'))
        self.playlist_audio_quality_row.set_model(Gtk.StringList.new([
            quick_quality_label(value) for value in self.playlist_audio_quality_values
        ]))
        self.playlist_audio_quality_row.set_selected(0)
        format_group.add(self.playlist_audio_quality_row)

        result_box.append(format_group)
        format_group.set_visible(False)
        self.result_format_group = format_group

        # Checkbox تحويل MP3 (يظهر لو اخترت صيغة صوت)
        self.result_mp3_check = Gtk.CheckButton(label=_('تحويل إلى MP3 (192kbps)'))
        self.result_mp3_check.set_visible(False)
        self.result_mp3_check.set_halign(Gtk.Align.START)
        self.result_mp3_check.set_margin_start(16)
        result_box.append(self.result_mp3_check)

        self._media_format_controls_sync = False
        self._remembered_audio_format_index = 1
        self._audio_conversion_initialized = False
        self.results_stack.add_titled(result_box, "result", _('النتيجة'))

        # Playlist contents are populated progressively while yt-dlp enumerates entries.
        playlist_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        playlist_page.set_margin_top(10)
        playlist_page.set_margin_bottom(10)
        playlist_page.set_margin_start(12)
        playlist_page.set_margin_end(12)
        selection_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.playlist_count_label = Gtk.Label(label=_('جاري جلب عناصر القائمة...'))
        self.playlist_count_label.set_hexpand(True)
        align_label(self.playlist_count_label)
        self.playlist_count_label.add_css_class("dim-label")
        selection_bar.append(self.playlist_count_label)
        self.playlist_select_all_button = Gtk.Button(label=_('تحديد الكل'))
        self.playlist_select_all_button.connect("clicked", lambda *_: self._set_playlist_selection(True))
        selection_bar.append(self.playlist_select_all_button)
        self.playlist_clear_selection_button = Gtk.Button(label=_('إلغاء التحديد'))
        self.playlist_clear_selection_button.connect("clicked", lambda *_: self._set_playlist_selection(False))
        selection_bar.append(self.playlist_clear_selection_button)
        playlist_page.append(selection_bar)
        playlist_scroll = Gtk.ScrolledWindow()
        playlist_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        playlist_scroll.set_vexpand(True)
        self.playlist_list_box = Gtk.ListBox()
        self.playlist_list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.playlist_list_box.add_css_class("boxed-list")
        playlist_scroll.set_child(self.playlist_list_box)
        playlist_page.append(playlist_scroll)
        self.playlist_page = playlist_page
        self.results_stack.add_titled(playlist_page, "playlist_contents", _('محتويات القائمة'))
        # Hide the ViewStack page itself; hiding only the child widget leaves
        # its tab visible in Adw.ViewSwitcher.
        set_stack_page_visible(self.results_stack, playlist_page, False)

        # التوب الثاني: الترجمة
        subs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(subs_box, f"set_margin_{side}")(16)
        subs_box.set_valign(Gtk.Align.START)

        self.subs_status = Gtk.Label()
        align_label(self.subs_status)
        self.subs_status.set_wrap(True)
        self.subs_status.add_css_class("dim-label")
        subs_box.append(self.subs_status)

        self.subs_group = Adw.PreferencesGroup()
        subs_box.append(self.subs_group)

        self.results_stack.add_titled(subs_box, "subtitles", _('الترجمة'))

        # Advanced per-task options are saved into the task snapshot on submit.
        advanced_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for side in ("top", "bottom", "start", "end"):
            getattr(advanced_box, f"set_margin_{side}")(16)
        advanced_group, self.advanced_controls = self._build_advanced_options_group(
            _('خيارات هذا التحميل')
        )
        advanced_box.append(advanced_group)
        self.advanced_hint = Gtk.Label(
            label=_('تُحفظ هذه الخيارات مع المهمة ولا تتغير عند تعديل الإعدادات لاحقًا.')
        )
        self.advanced_hint.set_wrap(True)
        align_label(self.advanced_hint)
        self.advanced_hint.add_css_class("dim-label")
        advanced_box.append(self.advanced_hint)
        self.results_stack.add_titled(advanced_box, "advanced", _('المتقدم'))
        self._set_advanced_options(
            self.advanced_controls,
            download_options_from_settings(self.main_window.config),
        )
        self.advanced_controls["audio_format"].connect(
            "notify::selected", self._on_advanced_audio_format_changed
        )

        content_box.append(self.results_stack)

        # زر التحميل (ثابت أسفل)
        btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        btn_bar.set_halign(Gtk.Align.CENTER)
        for side in ("top", "bottom", "start", "end"):
            getattr(btn_bar, f"set_margin_{side}")(14)

        self.result_download_btn = Gtk.Button(label=_('تحميل'))
        self.result_download_btn.add_css_class("suggested-action")
        self.result_download_btn.add_css_class("pill")
        self.result_download_btn.set_size_request(220, -1)
        self.result_download_btn.connect("clicked", self._on_result_download)
        btn_bar.append(self.result_download_btn)
        outer.append(btn_bar)

        self.main_stack.add_named(outer, "results")

    @staticmethod
    def _append_result_metadata(parent, icon_name, title):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.set_direction((Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR))
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(14)
        icon.add_css_class("dim-label")
        row.append(icon)

        label = Gtk.Label(label=f"{title}:")
        align_label(label)
        label.add_css_class("dim-label")
        label.add_css_class("caption")
        row.append(label)

        value = Gtk.Label(label="—")
        align_label(value)
        value.set_hexpand(True)
        value.set_max_width_chars(56)
        value.set_ellipsize(Pango.EllipsizeMode.END)
        value.add_css_class("caption")
        row.append(value)
        parent.append(row)
        return value

    def _build_advanced_options_group(self, title):
        group = Adw.PreferencesGroup()
        group.set_title(title)

        embed_thumbnail = Adw.SwitchRow()
        embed_thumbnail.set_title(_('تضمين الصورة المصغّرة'))
        embed_thumbnail.set_subtitle(_('إضافة صورة الغلاف إلى الملف النهائي عند دعم الصيغة'))
        group.add(embed_thumbnail)

        embed_metadata = Adw.SwitchRow()
        embed_metadata.set_title(_('تضمين البيانات الوصفية'))
        embed_metadata.set_subtitle(_('إضافة العنوان والقناة والتاريخ إلى الملف النهائي'))
        group.add(embed_metadata)

        embed_subtitles = Adw.SwitchRow()
        embed_subtitles.set_title(_('دمج الترجمة داخل الفيديو'))
        embed_subtitles.set_subtitle(_('عند الإيقاف تُحفظ ملفات الترجمة منفصلة بجانب الفيديو'))
        group.add(embed_subtitles)

        video_container = Adw.ComboRow()
        video_container.set_title(_('صيغة الفيديو النهائية'))
        video_container.set_subtitle(_('تلقائي أو إعادة تغليف MP4/MKV دون إعادة ترميز'))
        video_container.set_model(Gtk.StringList.new([_('تلقائي'), "MP4", "MKV"]))
        group.add(video_container)

        subtitle_format = Adw.ComboRow()
        subtitle_format.set_title(_('صيغة ملف الترجمة'))
        subtitle_format.set_model(Gtk.StringList.new([value.upper() for value in SUBTITLE_FORMATS]))
        group.add(subtitle_format)

        audio_format = Adw.ComboRow()
        audio_format.set_title(_('صيغة الصوت النهائية'))
        audio_format.set_subtitle(_('تُستخدم عند تفعيل تحويل الصوت'))
        audio_format.set_model(Gtk.StringList.new([value.upper() for value in AUDIO_FORMATS]))
        group.add(audio_format)

        return group, {
            "embed_thumbnail": embed_thumbnail,
            "embed_metadata": embed_metadata,
            "embed_subtitles": embed_subtitles,
            "video_container": video_container,
            "subtitle_format": subtitle_format,
            "audio_format": audio_format,
        }

    @staticmethod
    def _set_advanced_options(controls, values):
        options = normalize_download_options(values)
        controls["embed_thumbnail"].set_active(options["embed_thumbnail"])
        controls["embed_metadata"].set_active(options["embed_metadata"])
        controls["embed_subtitles"].set_active(options["embed_subtitles"])
        controls["video_container"].set_selected(VIDEO_CONTAINERS.index(options["video_container"]))
        controls["subtitle_format"].set_selected(SUBTITLE_FORMATS.index(options["subtitle_format"]))
        controls["audio_format"].set_selected(AUDIO_FORMATS.index(options["audio_format"]))

    @staticmethod
    def _read_advanced_options(controls):
        video_index = controls["video_container"].get_selected()
        subtitle_index = controls["subtitle_format"].get_selected()
        audio_index = controls["audio_format"].get_selected()
        return normalize_download_options({
            "embed_thumbnail": controls["embed_thumbnail"].get_active(),
            "embed_metadata": controls["embed_metadata"].get_active(),
            "embed_subtitles": controls["embed_subtitles"].get_active(),
            "video_container": (
                VIDEO_CONTAINERS[video_index] if video_index < len(VIDEO_CONTAINERS) else "auto"
            ),
            "subtitle_format": (
                SUBTITLE_FORMATS[subtitle_index] if subtitle_index < len(SUBTITLE_FORMATS) else "srt"
            ),
            "audio_format": (
                AUDIO_FORMATS[audio_index] if audio_index < len(AUDIO_FORMATS) else "mp3"
            ),
        })

    def _set_placeholder_thumb(self):
        try:
            theme = Gtk.IconTheme.get_for_display(self.get_display())
            paintable = theme.lookup_icon(
                "video-x-generic-symbolic", None, 128,
                1, Gtk.TextDirection.NONE, 0
            )
            self.result_thumb.set_paintable(paintable)
        except Exception:
            pass

    def _on_advanced_audio_format_changed(self, *_args):
        if self.result_mp3_check.get_visible():
            self._update_result_audio_conversion_label()

    def _update_result_audio_conversion_label(self):
        audio_format = self._read_advanced_options(self.advanced_controls)[
            "audio_format"
        ].upper()
        suffix = "" if audio_format in ("FLAC", "WAV") else " (192kbps)"
        self.result_mp3_check.set_label(
            f"{_('تحويل الصوت إلى ')}{audio_format}{suffix}"
        )

    @staticmethod
    def _selected_media_choice(row, choices):
        index = row.get_selected()
        if index == Gtk.INVALID_LIST_POSITION or index >= len(choices):
            return None
        return choices[index]

    def _media_choice_label(self, choice, *, media_kind):
        if choice is None:
            return _('بدون')
        if choice == "best":
            return _('أفضل جودة')
        if choice == "worst":
            return _('أسوأ جودة')
        return format_option_label(choice, media_kind=media_kind)

    def _populate_media_format_choices(self, video_formats, audio_formats):
        self.video_format_choices = [None, "best", "worst", *video_formats]
        self.audio_format_choices = [None, "best", "worst", *audio_formats]
        self._media_format_controls_sync = True
        self.result_video_formats_store.splice(
            0,
            self.result_video_formats_store.get_n_items(),
            [
                _('بدون'), _('أفضل جودة'), _('أسوأ جودة'),
                *[
                    format_option_label(item, media_kind="video")
                    for item in video_formats
                ],
            ],
        )
        self.result_audio_formats_store.splice(
            0,
            self.result_audio_formats_store.get_n_items(),
            [
                _('بدون'), _('أفضل جودة'), _('أسوأ جودة'),
                *[
                    format_option_label(item, media_kind="audio")
                    for item in audio_formats
                ],
            ],
        )
        self.result_video_format_row.set_selected(1 if video_formats else 0)
        self.result_audio_format_row.set_selected(1 if audio_formats else 0)
        self._remembered_audio_format_index = 1 if audio_formats else 0
        self._audio_format_locked_by_progressive_video = False
        self._audio_conversion_initialized = False
        self.result_mp3_check.set_active(False)
        self._media_format_controls_sync = False
        self._on_media_format_selection_changed()

    def _on_media_format_selection_changed(self, *_args):
        if self._media_format_controls_sync:
            return

        video_choice = self._selected_media_choice(
            self.result_video_format_row, self.video_format_choices
        )
        audio_choice = self._selected_media_choice(
            self.result_audio_format_row, self.audio_format_choices
        )
        progressive_video = (
            isinstance(video_choice, MediaFormat) and video_choice.is_progressive
        )

        if progressive_video:
            if not self._audio_format_locked_by_progressive_video:
                current_index = self.result_audio_format_row.get_selected()
                if current_index != Gtk.INVALID_LIST_POSITION:
                    self._remembered_audio_format_index = current_index
                self._audio_format_locked_by_progressive_video = True
            if self.result_audio_format_row.get_selected() != 0:
                self._media_format_controls_sync = True
                self.result_audio_format_row.set_selected(0)
                self._media_format_controls_sync = False
            self.result_audio_format_row.set_sensitive(False)
            self.result_audio_format_row.set_subtitle(
                _('صيغة الفيديو المحددة تحتوي بالفعل على الصوت')
            )
            audio_choice = None
        else:
            if self._audio_format_locked_by_progressive_video:
                self._media_format_controls_sync = True
                self.result_audio_format_row.set_sensitive(True)
                last_index = min(
                    self._remembered_audio_format_index,
                    max(0, len(self.audio_format_choices) - 1),
                )
                self.result_audio_format_row.set_selected(last_index)
                self._media_format_controls_sync = False
                self._audio_format_locked_by_progressive_video = False
            self.result_audio_format_row.set_sensitive(bool(self.audio_format_choices))
            self.result_audio_format_row.set_subtitle(
                _('اختر None لتحميل الفيديو فقط أو صيغة صوت متاحة من المصدر')
            )
            audio_choice = self._selected_media_choice(
                self.result_audio_format_row, self.audio_format_choices
            )

        audio_only = video_choice is None and audio_choice is not None
        if audio_only and not self._audio_conversion_initialized:
            self.result_mp3_check.set_active(True)
            self._audio_conversion_initialized = True
        self.result_mp3_check.set_visible(audio_only)
        if audio_only:
            self._update_result_audio_conversion_label()

        subtitles_enabled = video_choice is not None
        self.subs_group.set_sensitive(subtitles_enabled)
        self.advanced_controls["embed_subtitles"].set_sensitive(subtitles_enabled)

        has_selection = video_choice is not None or audio_choice is not None
        self.result_download_btn.set_sensitive(has_selection)

    def _on_browse_result_directory(self, *_args):
        chooser = Gtk.FileDialog()
        chooser.set_title(_('اختر مجلد الحفظ'))
        current = os.path.expanduser(self.result_folder_entry.get_text().strip())
        if current and os.path.isdir(current):
            try:
                chooser.set_initial_folder(Gio.File.new_for_path(current))
            except Exception:
                pass
        else:
            try:
                chooser.set_initial_folder(Gio.File.new_for_path(self._get_download_dir()))
            except Exception:
                pass

        def folder_selected(dialog, result):
            try:
                folder = dialog.select_folder_finish(result)
                if folder is not None and folder.get_path():
                    self.result_folder_entry.set_text(folder.get_path())
            except GLib.Error:
                return

        chooser.select_folder(self, None, folder_selected)

    def _on_result_directory_edited(self, *_args):
        self._result_directory_user_modified = True

    def _populate_subtitles(self, subtitles):
        # Remove only rows explicitly added by this dialog.
        clear_tracked_rows(self.subs_group, self._subtitle_rows)

        if not subtitles:
            self.subs_status.set_text(_('الترجمة غير متوفرة لهذا الفيديو'))
            return

        self.subs_status.set_text(
            f"{len(subtitles)}{_(' لغة متوفرة — اختر ما تريد (اختياري)')}"
        )

        manual = [(k, v) for k, v in subtitles.items() if "(auto)" not in k]
        auto = [(k, v) for k, v in subtitles.items() if "(auto)" in k]

        for lang, subs in manual + auto:
            row = Adw.SwitchRow()
            row.set_title(lang_display_name(lang))
            exts = sorted(set(s.get("ext") for s in subs if s.get("ext")))
            row.set_subtitle(" • ".join(exts) if exts else "")
            row.connect("notify::active", self._on_sub_toggle, lang)
            self.subs_group.add(row)
            self._subtitle_rows.append(row)

    def _on_sub_toggle(self, row, _pspec, lang):
        if row.get_active():
            self.selected_subtitles.add(lang)
        else:
            self.selected_subtitles.discard(lang)

    def _navigate_to_results(self):
        self.header.remove(self.cancel_btn)
        self.header.pack_start(self.back_btn)
        self.header.set_title_widget(
            Adw.WindowTitle(title=_('النتائج'), subtitle="")
        )
        self.results_stack.set_visible_child_name("result")
        self.main_stack.set_visible_child_name("results")

    def _on_back(self, *_args):
        self.header.remove(self.back_btn)
        self.header.pack_start(self.cancel_btn)
        self.header.set_title_widget(
            Adw.WindowTitle(title=_('تحميل جديد'), subtitle="")
        )
        self.main_stack.set_visible_child_name("input")

    def _on_result_download(self, *_args):
        if not self.fetched_data:
            return
        if self.fetched_data.get("is_playlist"):
            base = self._get_download_dir()
            if self.main_window.config.get("ask_download_dir", False):
                chooser = Gtk.FileDialog()
                chooser.set_title(_('اختر المجلد الأساسي لحفظ القائمة'))
                try:
                    chooser.set_initial_folder(Gio.File.new_for_path(base))
                except Exception:
                    pass

                def folder_selected(dialog, result):
                    try:
                        folder = dialog.select_folder_finish(result)
                        if folder is not None and folder.get_path():
                            self._submit_playlist_tasks(folder.get_path())
                    except GLib.Error:
                        return

                chooser.select_folder(self, None, folder_selected)
            else:
                self._submit_playlist_tasks(base)
            return
        video_choice = self._selected_media_choice(
            self.result_video_format_row, self.video_format_choices
        )
        audio_choice = self._selected_media_choice(
            self.result_audio_format_row, self.audio_format_choices
        )
        try:
            format_str = build_format_selector(video_choice, audio_choice)
        except FormatSelectionError as exc:
            self._toast(str(exc))
            return

        output_kind = "audio" if video_choice is None else "video"
        convert_audio = bool(
            output_kind == "audio"
            and self.result_mp3_check.get_visible()
            and self.result_mp3_check.get_active()
        )
        video_label = self._media_choice_label(video_choice, media_kind="video")
        audio_label = self._media_choice_label(audio_choice, media_kind="audio")
        format_label = (
            f"{_('الفيديو')}: {video_label} • {_('الصوت')}: {audio_label}"
        )
        filename = self.result_filename_row.get_text().strip()
        if not filename:
            filename = str(self.fetched_data.get("title") or "download")
        requested_directory = (
            self.result_folder_entry.get_text().strip()
            or str(self._get_download_dir() or "")
        )
        if not requested_directory:
            self._toast(_('حدد مجلد الحفظ أولًا'))
            return

        def submit_to_directory(download_dir):
            try:
                resolved_directory = str(FileService.prepare_directory(download_dir))
            except OutputDirectoryError as exc:
                self._toast(str(exc))
                return

            task_options = self._read_advanced_options(self.advanced_controls)
            task_options.update({
                "output_kind": output_kind,
                "output_filename": filename,
            })
            selected_subtitles = list(self.selected_subtitles) if output_kind == "video" else []
            if output_kind == "audio":
                task_options["embed_subtitles"] = False
            self.on_add(
                self.fetched_data["url"],
                format_str,
                format_label,
                self.fetched_data.get("title", ""),
                convert_audio,
                selected_subtitles,
                resolved_directory,
                self.fetched_data.get("thumbnail_url"),
                self.fetched_data.get("thumb_bytes"),
                task_options,
            )
            self.close()

        if (
            self.main_window.config.get("ask_download_dir", False)
            and not self._result_directory_user_modified
        ):
            chooser = Gtk.FileDialog()
            chooser.set_title(_('اختر مجلد حفظ هذا التحميل'))
            initial_directory = os.path.expanduser(requested_directory)
            if not os.path.isdir(initial_directory):
                initial_directory = self._get_download_dir()
            try:
                chooser.set_initial_folder(Gio.File.new_for_path(initial_directory))
            except Exception:
                pass

            def folder_selected(dialog, result):
                try:
                    folder = dialog.select_folder_finish(result)
                    if folder is not None and folder.get_path():
                        self.result_folder_entry.set_text(folder.get_path())
                        submit_to_directory(folder.get_path())
                except GLib.Error:
                    return

            chooser.select_folder(self, None, folder_selected)
        else:
            submit_to_directory(requested_directory)

    def _toast(self, msg):
        """Show a normal libadwaita toast without writing UI messages to stdout."""
        if self.main_window.config.get("in_app_notifications", True):
            self.toast_overlay.add_toast(Adw.Toast.new(str(msg)))
