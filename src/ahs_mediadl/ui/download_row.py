"""Queue row widget representing a single DownloadItem."""

from __future__ import annotations

import os
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk, Pango

from ..i18n import Translator, simplify_error_message, translate_postprocessor
from ..models import DownloadItem, DownloadStatus, format_bytes
from .thumb_widget import ThumbnailView

STATUS_CSS_CLASSES = (
    "status-queued",
    "status-downloading",
    "status-processing",
    "status-paused",
    "status-completed",
    "status-failed",
    "status-cancelled",
)

_LRI = "\u2066"
_PDI = "\u2069"
_RLM = "\u200f"


def _bidi_ltr(text: str, is_rtl: bool) -> str:
    """Isolate LTR tokens (sizes, percentages, speeds, filenames) inside RTL sentences."""
    if not text or not is_rtl:
        return text
    return f"{_LRI}{text}{_PDI}"


def _join_meta_parts(parts: list[str], is_rtl: bool) -> str:
    sep = f" {_RLM}·{_RLM} " if is_rtl else " · "
    return sep.join(parts)


def _format_progress_pair(
    progress: float,
    downloaded_bytes: int,
    total_bytes: int,
    translator: Translator,
) -> str:
    is_rtl = translator.is_rtl
    if total_bytes > 0:
        pct = _bidi_ltr(f"{progress * 100:.1f}%", is_rtl)
        size_text = _bidi_ltr(
            translator(
                "progress_of_total",
                downloaded=format_bytes(downloaded_bytes),
                total=format_bytes(total_bytes),
            ),
            is_rtl,
        )
        return _join_meta_parts([pct, size_text], is_rtl)
    if downloaded_bytes > 0:
        return translator(
            "progress_downloaded_only",
            downloaded=_bidi_ltr(format_bytes(downloaded_bytes), is_rtl),
        )
    return ""


def format_download_meta(item: DownloadItem, translator: Translator) -> tuple[str, str, str]:
    """Return (start_text, end_text, tooltip_text) for the row below the progress bar."""
    is_rtl = translator.is_rtl

    if item.status == DownloadStatus.QUEUED:
        return translator("progress_queued"), "", ""

    if item.status == DownloadStatus.FETCHING:
        return translator("progress_fetching"), "", ""

    if item.status == DownloadStatus.DOWNLOADING:
        start_text = (
            _format_progress_pair(item.progress, item.downloaded_bytes, item.total_bytes, translator)
            or translator("progress_starting")
        )
        end_parts: list[str] = []
        if item.speed:
            end_parts.append(translator("progress_speed", speed=_bidi_ltr(item.speed, is_rtl)))
        if item.eta:
            end_parts.append(translator("progress_eta", eta=_bidi_ltr(item.eta, is_rtl)))
        return start_text, _join_meta_parts(end_parts, is_rtl), ""

    if item.status == DownloadStatus.PROCESSING:
        if item.total_bytes > 0:
            start_text = _format_progress_pair(1.0, item.total_bytes, item.total_bytes, translator)
        else:
            start_text = _bidi_ltr("100.0%", is_rtl)
        return start_text, translate_postprocessor(item.status_detail, translator), ""

    if item.status == DownloadStatus.PAUSED:
        return _format_progress_pair(item.progress, item.downloaded_bytes, item.total_bytes, translator), "", ""

    if item.status == DownloadStatus.COMPLETED:
        start_text = _bidi_ltr(format_bytes(item.total_bytes), is_rtl) if item.total_bytes > 0 else ""
        end_text = _bidi_ltr(os.path.basename(item.output_path), is_rtl) if item.output_path else ""
        return start_text, end_text, ""

    if item.status == DownloadStatus.FAILED:
        raw_err = item.error_message or ""
        return simplify_error_message(raw_err, translator), "", raw_err

    return "", "", ""


class DownloadRow(Gtk.ListBoxRow):
    """Compact, live-updating card row for a download queue item."""

    def __init__(
        self,
        item: DownloadItem,
        translator: Translator,
        on_pause: Callable[[str], None],
        on_resume: Callable[[str], None],
        on_cancel: Callable[[str], None],
        on_remove: Callable[[str], None],
        on_open_file: Callable[[str], None],
        on_open_folder: Callable[[str], None],
    ) -> None:
        super().__init__(activatable=False, selectable=False)
        self.item_id = item.id
        self._t = translator
        self._on_pause = on_pause
        self._on_resume = on_resume
        self._on_cancel = on_cancel
        self._on_remove = on_remove
        self._on_open_file = on_open_file
        self._on_open_folder = on_open_folder
        self._output_path = item.output_path
        self._pulse_timer_id: int = 0
        self._should_pulse: bool = False
        self.connect("destroy", lambda *_: self._stop_pulse())
        self.connect("unmap", lambda *_: self._stop_pulse())
        self.connect("map", lambda *_: self._start_pulse() if self._should_pulse else None)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.add_css_class("download-row-card")
        self.set_child(outer)

        # Header row: icon + title + badges + action buttons
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        outer.append(top)

        self._thumb = ThumbnailView(
            width=72,
            height=40,
            icon_name="audio-x-generic-symbolic" if item.options.preset.is_audio else "video-x-generic-symbolic",
            icon_size=20,
        )
        top.append(self._thumb)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        top.append(title_box)

        self._title_label = Gtk.Label(xalign=0)
        self._title_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._title_label.set_max_width_chars(64)
        self._title_label.add_css_class("heading")
        title_box.append(self._title_label)

        sub_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_box.append(sub_row)

        self._preset_label = Gtk.Label()
        self._preset_label.add_css_class("preset-badge")
        sub_row.append(self._preset_label)

        self._status_pill = Gtk.Label()
        self._status_pill.add_css_class("status-pill")
        sub_row.append(self._status_pill)

        self._uploader_label = Gtk.Label(xalign=0)
        self._uploader_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._uploader_label.add_css_class("dim-label")
        self._uploader_label.add_css_class("caption")
        sub_row.append(self._uploader_label)

        # Action buttons
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        btn_box.set_valign(Gtk.Align.CENTER)
        top.append(btn_box)

        self._pause_btn = Gtk.Button.new_from_icon_name("media-playback-pause-symbolic")
        self._pause_btn.set_tooltip_text(self._t("action_pause"))
        self._pause_btn.add_css_class("flat")
        self._pause_btn.connect("clicked", lambda *_: self._on_pause(self.item_id))
        btn_box.append(self._pause_btn)

        self._resume_btn = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
        self._resume_btn.set_tooltip_text(self._t("action_resume"))
        self._resume_btn.add_css_class("flat")
        self._resume_btn.connect("clicked", lambda *_: self._on_resume(self.item_id))
        btn_box.append(self._resume_btn)

        self._cancel_btn = Gtk.Button.new_from_icon_name("process-stop-symbolic")
        self._cancel_btn.set_tooltip_text(self._t("action_cancel"))
        self._cancel_btn.add_css_class("flat")
        self._cancel_btn.connect("clicked", lambda *_: self._on_cancel(self.item_id))
        btn_box.append(self._cancel_btn)

        self._open_file_btn = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
        self._open_file_btn.set_tooltip_text(self._t("action_open_file"))
        self._open_file_btn.add_css_class("flat")
        self._open_file_btn.connect("clicked", lambda *_: self._on_open_file(self._output_path))
        btn_box.append(self._open_file_btn)

        self._open_folder_btn = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        self._open_folder_btn.set_tooltip_text(self._t("action_open_folder"))
        self._open_folder_btn.add_css_class("flat")
        self._open_folder_btn.connect("clicked", lambda *_: self._on_open_folder(self._output_path))
        btn_box.append(self._open_folder_btn)

        self._remove_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        self._remove_btn.set_tooltip_text(self._t("action_remove"))
        self._remove_btn.add_css_class("flat")
        self._remove_btn.connect("clicked", lambda *_: self._on_remove(self.item_id))
        btn_box.append(self._remove_btn)

        # Progress bar & stats
        self._progress_bar = Gtk.ProgressBar()
        self._progress_bar.add_css_class("compact-progress")
        outer.append(self._progress_bar)

        self._meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        outer.append(self._meta_box)

        self._meta_start_label = Gtk.Label(xalign=0)
        self._meta_start_label.set_hexpand(True)
        self._meta_start_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._meta_start_label.add_css_class("monospace-meta")
        self._meta_box.append(self._meta_start_label)

        self._meta_end_label = Gtk.Label(xalign=1)
        self._meta_end_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self._meta_end_label.add_css_class("monospace-meta")
        self._meta_box.append(self._meta_end_label)

        self.update_from_item(item)

    def _on_pulse_tick(self) -> bool:
        if self._pulse_timer_id == 0:
            return False
        self._progress_bar.pulse()
        return True

    def _start_pulse(self) -> None:
        if self._pulse_timer_id == 0:
            self._progress_bar.pulse()
            self._pulse_timer_id = GLib.timeout_add(120, self._on_pulse_tick)

    def _stop_pulse(self) -> None:
        if self._pulse_timer_id:
            GLib.source_remove(self._pulse_timer_id)
            self._pulse_timer_id = 0

    def update_from_item(self, item: DownloadItem) -> None:
        self._output_path = item.output_path
        is_audio = item.options.preset.is_audio or item.options.audio_only
        self._thumb.set_fallback_icon(
            "audio-x-generic-symbolic" if is_audio else "video-x-generic-symbolic"
        )
        self._thumb.set_thumbnail_file(item.thumbnail_path)
        self._title_label.set_text(item.title or item.url)
        self._title_label.set_tooltip_text(item.url)
        self._preset_label.set_text(item.options.preset.value.upper())

        if item.uploader:
            self._uploader_label.set_text(item.uploader)
            self._uploader_label.set_visible(True)
        else:
            self._uploader_label.set_visible(False)

        # Status pill styling
        for cls in STATUS_CSS_CLASSES:
            self._status_pill.remove_css_class(cls)

        status_map = {
            DownloadStatus.QUEUED: ("status_queued", "status-queued"),
            DownloadStatus.FETCHING: ("status_fetching", "status-downloading"),
            DownloadStatus.DOWNLOADING: ("status_downloading", "status-downloading"),
            DownloadStatus.PROCESSING: ("status_processing", "status-processing"),
            DownloadStatus.PAUSED: ("status_paused", "status-paused"),
            DownloadStatus.COMPLETED: ("status_completed", "status-completed"),
            DownloadStatus.CANCELLED: ("status_cancelled", "status-cancelled"),
            DownloadStatus.FAILED: ("status_failed", "status-failed"),
        }
        key, css_cls = status_map[item.status]
        self._status_pill.set_text(self._t(key))
        self._status_pill.add_css_class(css_cls)

        # Progress bar: pulse only while inspecting/fetching, then track percentage from 0%
        self._should_pulse = item.status == DownloadStatus.FETCHING
        if item.status == DownloadStatus.FETCHING:
            self._progress_bar.set_visible(True)
            self._start_pulse()
        elif item.status in (DownloadStatus.PROCESSING, DownloadStatus.COMPLETED):
            self._stop_pulse()
            self._progress_bar.set_visible(True)
            self._progress_bar.set_fraction(1.0)
        elif item.status in (DownloadStatus.CANCELLED, DownloadStatus.FAILED):
            self._stop_pulse()
            self._progress_bar.set_visible(False)
        else:
            self._stop_pulse()
            self._progress_bar.set_visible(True)
            self._progress_bar.set_fraction(item.progress)

        # Meta line (split start/end under progress bar)
        start_text, end_text, tooltip_text = format_download_meta(item, self._t)
        self._meta_start_label.set_text(start_text)
        self._meta_start_label.set_visible(bool(start_text))
        self._meta_start_label.set_tooltip_text(tooltip_text or None)
        self._meta_end_label.set_text(end_text)
        self._meta_end_label.set_visible(bool(end_text))
        self._meta_box.set_visible(bool(start_text or end_text))

        # Button visibility
        can_pause = item.status in (DownloadStatus.QUEUED, DownloadStatus.DOWNLOADING, DownloadStatus.FETCHING)
        can_resume = item.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED, DownloadStatus.CANCELLED)
        can_cancel = item.status in (
            DownloadStatus.QUEUED,
            DownloadStatus.PAUSED,
            DownloadStatus.DOWNLOADING,
            DownloadStatus.FETCHING,
            DownloadStatus.PROCESSING,
        )
        is_completed = item.status == DownloadStatus.COMPLETED
        is_terminal = item.status.is_terminal

        self._pause_btn.set_visible(can_pause)
        self._resume_btn.set_visible(can_resume)
        if item.status in (DownloadStatus.FAILED, DownloadStatus.CANCELLED):
            self._resume_btn.set_icon_name("view-refresh-symbolic")
            self._resume_btn.set_tooltip_text(self._t("action_retry"))
        else:
            self._resume_btn.set_icon_name("media-playback-start-symbolic")
            self._resume_btn.set_tooltip_text(self._t("action_resume"))

        self._cancel_btn.set_visible(can_cancel)
        self._open_file_btn.set_visible(is_completed and bool(item.output_path))
        self._open_folder_btn.set_visible(is_completed and bool(item.output_path))
        self._remove_btn.set_visible(is_terminal)
