"""Reusable rounded thumbnail widget with fixed bounds, async loading, and fallback icon."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from ..thumbnails import download_thumbnail, find_cached_thumbnail


class ThumbnailView(Gtk.Stack):
    """Fixed-size rounded thumbnail container with symbolic icon fallback."""

    def __init__(
        self,
        width: int = 72,
        height: int = 40,
        icon_name: str = "video-x-generic-symbolic",
        icon_size: int = 20,
    ) -> None:
        super().__init__()
        self._loaded_path = ""
        self._pixbuf: Optional[GdkPixbuf.Pixbuf] = None
        self._destroyed = False
        self._width = width
        self._height = height

        self.set_size_request(width, height)
        self.set_hexpand(False)
        self.set_vexpand(False)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.add_css_class("media-thumb")
        self.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.set_transition_duration(150)

        self._fallback_icon = Gtk.Image.new_from_icon_name(icon_name)
        self._fallback_icon.set_pixel_size(icon_size)
        self._fallback_icon.add_css_class("dim-label")
        self._fallback_icon.set_halign(Gtk.Align.CENTER)
        self._fallback_icon.set_valign(Gtk.Align.CENTER)
        self.add_named(self._fallback_icon, "placeholder")

        self._canvas = Gtk.DrawingArea()
        self._canvas.set_content_width(width)
        self._canvas.set_content_height(height)
        self._canvas.set_hexpand(False)
        self._canvas.set_vexpand(False)
        self._canvas.set_draw_func(self._on_draw)
        self.add_named(self._canvas, "image")

        self.set_visible_child_name("placeholder")
        self.connect("destroy", self._on_destroy)

    def _on_destroy(self, *_: object) -> None:
        self._destroyed = True
        self._pixbuf = None

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        ctx: object,
        w: int,
        h: int,
    ) -> None:
        pb = self._pixbuf
        if pb is None or w <= 0 or h <= 0:
            return
        pw = pb.get_width()
        ph = pb.get_height()
        if pw <= 0 or ph <= 0:
            return
        scale = max(w / pw, h / ph)
        dx = (w - pw * scale) / 2.0
        dy = (h - ph * scale) / 2.0
        ctx.save()
        ctx.translate(dx, dy)
        ctx.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(ctx, pb, 0, 0)
        ctx.paint()
        ctx.restore()

    def set_fallback_icon(self, icon_name: str) -> None:
        self._fallback_icon.set_from_icon_name(icon_name)

    def set_thumbnail_file(self, path: str) -> None:
        clean = (path or "").strip()
        if not clean or not os.path.isfile(clean):
            if self._loaded_path:
                self._loaded_path = ""
                self._pixbuf = None
                self._canvas.queue_draw()
                self.set_visible_child_name("placeholder")
            return
        if clean == self._loaded_path:
            return
        try:
            # Load pre-scaled 2x for crisp HiDPI rendering while keeping memory tiny
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                clean,
                self._width * 2,
                self._height * 2,
                True,
            )
        except Exception:
            return
        if pb is None:
            return
        self._loaded_path = clean
        self._pixbuf = pb
        self._canvas.queue_draw()
        self.set_visible_child_name("image")

    def load_url_async(
        self,
        url: str,
        proxy: str = "",
        executor: Optional[ThreadPoolExecutor] = None,
    ) -> None:
        clean = (url or "").strip()
        if not clean:
            return
        cached = find_cached_thumbnail(clean)
        if cached:
            self.set_thumbnail_file(cached)
            return

        def worker() -> None:
            if self._destroyed:
                return
            local_path = download_thumbnail(clean, proxy=proxy)
            if local_path and not self._destroyed:
                GLib.idle_add(self._apply_async_path, local_path)

        if executor is not None:
            try:
                executor.submit(worker)
                return
            except RuntimeError:
                return
        threading.Thread(target=worker, daemon=True).start()

    def _apply_async_path(self, path: str) -> bool:
        if not self._destroyed:
            self.set_thumbnail_file(path)
        return False
