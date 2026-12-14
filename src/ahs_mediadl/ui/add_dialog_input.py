"""AddDialogInputMixin methods extracted from the legacy UI module."""
from .i18n import _, align_label, is_rtl

from gi.repository import Gtk, Adw
from ..services.playlist_service import is_explicit_playlist_url, is_video_in_playlist_url
from ..services.multi_url_service import parse_multi_urls
from ..services.format_selector import (
    build_quick_audio_selector, build_quick_video_selector,
)
from ..ui.add_dialog_state import (
    QUICK_AUDIO_QUALITY_VALUES, QUICK_VIDEO_QUALITY_VALUES,
    action_label_for_download_mode, download_mode_from_switches,
    is_quick_download_mode, quick_output_kind, quick_quality_label,
    should_use_multi_url_scan,
)


def _add_expander_suffix(expander, widget):
    """Use the modern suffix API, with compatibility for libadwaita < 1.4."""
    add_suffix = getattr(expander, "add_suffix", None)
    if callable(add_suffix):
        add_suffix(widget)
    else:  # pragma: no cover - exercised only on older libadwaita releases
        expander.add_action(widget)


class AddDialogInputMixin:
    """Reusable UI behavior mixin; the owning window provides widget state."""

    def _build_input_page(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        outer.append(scroll)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(16)
        scroll.set_child(box)

        # A compact, centered segmented control switches between one URL
        # and a multiline list of URLs.
        input_mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        input_mode_box.add_css_class("ahs-segmented")
        input_mode_box.set_halign(Gtk.Align.CENTER)
        input_mode_box.set_direction(
            Gtk.TextDirection.RTL if is_rtl() else Gtk.TextDirection.LTR
        )

        self.multi_mode_button = Gtk.ToggleButton()
        self.multi_mode_button.set_tooltip_text(_('إدخال روابط متعددة'))
        multi_mode_content = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6
        )
        multi_mode_content.append(
            Gtk.Image.new_from_icon_name("view-list-symbolic")
        )
        multi_mode_content.append(Gtk.Label(label=_('متعدد')))
        self.multi_mode_button.set_child(multi_mode_content)

        self.single_mode_button = Gtk.ToggleButton()
        self.single_mode_button.set_tooltip_text(_('إدخال رابط واحد'))
        single_mode_content = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6
        )
        single_mode_content.append(
            Gtk.Image.new_from_icon_name("insert-link-symbolic")
        )
        single_mode_content.append(Gtk.Label(label=_('واحد')))
        self.single_mode_button.set_child(single_mode_content)

        self.single_mode_button.set_group(self.multi_mode_button)
        # Single URL is the default mode.
        self.single_mode_button.set_active(True)
        self.multi_mode_button.connect(
            "toggled", self._on_input_mode_button_toggled, "multi"
        )
        self.single_mode_button.connect(
            "toggled", self._on_input_mode_button_toggled, "single"
        )

        # Keep "single" at the logical start: right in Arabic (RTL),
        # left in English (LTR), with the multiple option beside it.
        input_mode_box.append(self.single_mode_button)
        input_mode_box.append(self.multi_mode_button)
        box.append(input_mode_box)

        # Switching the segmented control swaps between a one-line entry and
        # a multiline text view; the two fields are never shown together.
        self.input_stack = Gtk.Stack()
        # Do not reserve the multiline page height while the single-line
        # entry is visible; otherwise a large empty gap appears before
        # the quick-download section.
        self.input_stack.set_vhomogeneous(False)
        self.input_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.input_stack.set_transition_duration(140)

        single_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        single_box.set_valign(Gtk.Align.START)
        self.url_entry = Gtk.Entry()
        self.url_entry.set_placeholder_text(_('الصق رابط الفيديو أو الصوت أو قائمة التشغيل هنا...'))
        self.url_entry.set_direction(Gtk.TextDirection.LTR)
        self.url_entry.set_hexpand(True)
        self.url_entry.connect("activate", self._on_action_clicked)
        single_box.append(self.url_entry)

        paste_btn = Gtk.Button.new_from_icon_name("edit-paste-symbolic")
        paste_btn.set_tooltip_text(_('لصق من الحافظة'))
        paste_btn.add_css_class("flat")
        paste_btn.connect("clicked", self._on_paste)
        single_box.append(paste_btn)
        self.input_stack.add_named(single_box, "single")

        multi_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        multi_box.add_css_class("ahs-input-card")
        multi_label = Gtk.Label(
            label=_('ضع كل رابط في سطر مستقل. سيتم تجاهل الأسطر الفارغة والروابط المكررة.')
        )
        align_label(multi_label)
        multi_label.set_wrap(True)
        multi_label.add_css_class("dim-label")
        multi_label.add_css_class("caption")
        multi_box.append(multi_label)

        multi_scroll = Gtk.ScrolledWindow()
        multi_scroll.set_size_request(-1, 132)
        multi_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        multi_scroll.add_css_class("ahs-multi-url-scroll")

        self.multi_text = Gtk.TextView()
        self.multi_text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.multi_text.set_direction(Gtk.TextDirection.LTR)
        self.multi_text.set_top_margin(8)
        self.multi_text.set_bottom_margin(8)
        self.multi_text.set_left_margin(8)
        self.multi_text.set_right_margin(8)
        multi_scroll.set_child(self.multi_text)
        multi_box.append(multi_scroll)

        multi_paste_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        multi_paste_row.set_halign(Gtk.Align.END)
        multi_paste_button = Gtk.Button()
        multi_paste_button.add_css_class("flat")
        multi_paste_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        multi_paste_content.append(Gtk.Image.new_from_icon_name("edit-paste-symbolic"))
        multi_paste_content.append(Gtk.Label(label=_('لصق من الحافظة')))
        multi_paste_button.set_child(multi_paste_content)
        multi_paste_button.connect("clicked", self._on_multi_paste)
        multi_paste_row.append(multi_paste_button)
        multi_box.append(multi_paste_row)
        self.input_stack.add_named(multi_box, "multi")
        self.input_stack.set_visible_child_name("single")
        self.input_stack.set_vexpand(False)
        box.append(self.input_stack)

        # Separate quick-download switches preserve the normal scan workflow.
        quick_group = Adw.PreferencesGroup()
        quick_group.set_title(_('التحميل السريع'))
        quick_group.set_description(
            _('اترك الخيارين مغلقين لفحص الرابط واختيار الجودة يدويًا')
        )

        # Each quick mode is an expandable row: the switch controls whether
        # the mode is active, while its nested ComboRow selects source quality.
        self.quick_video_expander = Adw.ExpanderRow()
        self.quick_video_expander.set_title(_('التحميل فورًا كفيديو'))
        self.quick_video_expander.set_subtitle(
            _('فعّل التحميل السريع أو افتح السهم لاختيار جودة الفيديو')
        )
        self.quick_video_switch = Gtk.Switch()
        self.quick_video_switch.set_valign(Gtk.Align.CENTER)
        self.quick_video_switch.set_active(False)
        self.quick_video_switch.connect(
            "notify::active", self._on_quick_mode_switch_changed, "video"
        )
        _add_expander_suffix(self.quick_video_expander, self.quick_video_switch)

        video_quality_labels = [
            _('أفضل جودة'), _('أسوأ جودة'),
            *[f"{height}p" for height in QUICK_VIDEO_QUALITY_VALUES[2:]],
        ]
        self.quick_video_quality_row = Adw.ComboRow()
        self.quick_video_quality_row.set_title(_('جودة الفيديو'))
        self.quick_video_quality_row.set_subtitle(
            _('يختار أفضل جودة متاحة لا تتجاوز الدقة المحددة')
        )
        self.quick_video_quality_row.set_model(Gtk.StringList.new(video_quality_labels))
        saved_height = self.main_window.config.get("quick_video_max_height")
        if saved_height is None:
            default_video_quality = 0
        else:
            # Older settings allowed limits above 1080p. Keep their meaning
            # as a ceiling by mapping them to the highest newly offered cap.
            try:
                saved_height = min(int(saved_height), 1080)
                default_video_quality = QUICK_VIDEO_QUALITY_VALUES.index(saved_height)
            except (TypeError, ValueError):
                default_video_quality = 0
        self.quick_video_quality_row.set_selected(default_video_quality)
        self.quick_video_expander.add_row(self.quick_video_quality_row)
        quick_group.add(self.quick_video_expander)

        self.quick_audio_expander = Adw.ExpanderRow()
        self.quick_audio_expander.set_title(_('التحميل فورًا كصوت'))
        self.quick_audio_expander.set_subtitle(
            _('فعّل التحميل السريع أو افتح السهم لاختيار جودة الصوت')
        )
        self.quick_audio_switch = Gtk.Switch()
        self.quick_audio_switch.set_valign(Gtk.Align.CENTER)
        self.quick_audio_switch.set_active(False)
        self.quick_audio_switch.connect(
            "notify::active", self._on_quick_mode_switch_changed, "audio"
        )
        _add_expander_suffix(self.quick_audio_expander, self.quick_audio_switch)

        self.quick_audio_quality_row = Adw.ComboRow()
        self.quick_audio_quality_row.set_title(_('جودة الصوت'))
        self.quick_audio_quality_row.set_model(Gtk.StringList.new([
            _('أفضل جودة'), _('أسوأ جودة'),
        ]))
        self.quick_audio_quality_row.set_selected(0)
        self.quick_audio_expander.add_row(self.quick_audio_quality_row)
        quick_group.add(self.quick_audio_expander)
        box.append(quick_group)

        # Primary action remains anchored to the bottom of the dialog.
        btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        btn_bar.set_halign(Gtk.Align.CENTER)
        for side in ("top", "bottom", "start", "end"):
            getattr(btn_bar, f"set_margin_{side}")(12)

        self.action_btn = Gtk.Button(label=_('فحص واختيار'))
        self.action_btn.add_css_class("suggested-action")
        self.action_btn.add_css_class("pill")
        self.action_btn.set_size_request(230, -1)
        self.action_btn.connect("clicked", self._on_action_clicked)
        btn_bar.append(self.action_btn)
        outer.append(btn_bar)

        self.main_stack.add_named(outer, "input")

    def _on_input_mode_button_toggled(self, button, mode):
        if not button.get_active():
            return
        self.input_mode = mode
        self.input_stack.set_visible_child_name(mode)

    def _on_quick_mode_switch_changed(self, row, _pspec, mode):
        if row.get_active():
            other_switch = (
                self.quick_audio_switch if mode == "video" else self.quick_video_switch
            )
            if other_switch.get_active():
                other_switch.set_active(False)

        self.download_mode = download_mode_from_switches(
            self.quick_video_switch.get_active(),
            self.quick_audio_switch.get_active(),
        )
        self._update_action_button()

    def _update_action_button(self):
        self.action_btn.set_label(action_label_for_download_mode(self.download_mode))

    def _on_paste(self, *_):
        cb = self.get_clipboard()
        cb.read_text_async(None, self._on_paste_done, None)

    def _on_paste_done(self, clipboard, result, _):
        try:
            text = clipboard.read_text_finish(result)
            if text:
                self.url_entry.set_text(text.strip())
        except Exception:
            pass

    def _get_urls(self):
        if self.input_mode == "single":
            url = self.url_entry.get_text().strip()
            return [url] if url else []
        buffer = self.multi_text.get_buffer()
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        return list(parse_multi_urls(text))

    def _on_multi_paste(self, *_):
        clipboard = self.get_clipboard()
        clipboard.read_text_async(None, self._on_multi_paste_done, None)

    def _on_multi_paste_done(self, clipboard, result, _):
        try:
            text = clipboard.read_text_finish(result)
            if text:
                buffer = self.multi_text.get_buffer()
                buffer.set_text(text.strip())
        except Exception:
            pass

    def _on_action_clicked(self, *_args):
        urls = self._get_urls()
        if not urls:
            self._toast(_('الصق رابطًا واحدًا على الأقل'))
            return

        quick = is_quick_download_mode(self.download_mode)
        if should_use_multi_url_scan(self.input_mode, len(urls)):
            if quick:
                self._do_quick_download(urls)
            else:
                self._start_multi_fetch(urls)
            return

        url = urls[0]
        if is_video_in_playlist_url(url):
            self._ask_playlist_scope(url, quick=quick)
            return
        if quick and is_explicit_playlist_url(url):
            self._start_playlist_fetch(url, quick_options=self._quick_options())
        elif quick:
            self._do_quick_download(urls)
        else:
            self._start_fetch(url, allow_playlist=is_explicit_playlist_url(url))

    def _quick_options(self):
        """Snapshot the quick-mode quality controls for the submitted tasks."""
        is_audio = quick_output_kind(self.download_mode) == "audio"
        settings = self.main_window.config
        if is_audio:
            audio_format = settings.get("quick_audio_format", "mp3")
            selected_index = self.quick_audio_quality_row.get_selected()
            audio_quality = (
                QUICK_AUDIO_QUALITY_VALUES[selected_index]
                if selected_index < len(QUICK_AUDIO_QUALITY_VALUES) else "best"
            )
            quality_label = quick_quality_label(audio_quality)
            return {
                "quick_download": True,
                "audio": True,
                "output_kind": "audio",
                "audio_format": audio_format,
                "quick_audio_quality": audio_quality,
                "format_str": build_quick_audio_selector(audio_quality),
                "format_label": f"{_('صوت (')}{audio_format.upper()} • {quality_label})",
                "convert_audio": True,
            }

        selected_index = self.quick_video_quality_row.get_selected()
        video_quality = (
            QUICK_VIDEO_QUALITY_VALUES[selected_index]
            if selected_index < len(QUICK_VIDEO_QUALITY_VALUES) else "best"
        )
        max_height = video_quality if isinstance(video_quality, int) else None
        quality_label = quick_quality_label(video_quality)
        return {
            "quick_download": True,
            "audio": False,
            "output_kind": "video",
            "quick_video_quality": video_quality,
            "max_video_height": max_height,
            "format_str": build_quick_video_selector(video_quality),
            "format_label": f"{_('فيديو (')}{quality_label})",
            "convert_audio": False,
        }
