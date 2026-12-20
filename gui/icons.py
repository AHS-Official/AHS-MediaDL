"""Qt icon loading, recoloring, and application-icon rendering."""

import os
import threading
from typing import Any

from utils.paths import resource_path

_icon_cache = {}
_app_icon_cache = {}
_icon_cache_lock = threading.Lock()


def get_colored_icon(relative_path: str, color_hex: str) -> Any:
    """
    Reads an SVG icon file and dynamically recolors 'currentColor' to the given hex color.
    Uses caching to improve performance significantly.
    """
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QIcon, QPixmap

    global _icon_cache
    cache_key = (relative_path, color_hex)

    # لو الأيقونة موجودة في الكاش، رجعها فوراً
    with _icon_cache_lock:
        if cache_key in _icon_cache:
            return QIcon(_icon_cache[cache_key])

    # تحديد المسار
    path = resource_path(relative_path)
    if not os.path.exists(path):
        return QIcon()

    try:
        with open(path, encoding="utf-8") as f:
            svg_content = f.read()
        colored_svg = svg_content.replace("currentColor", color_hex)
        ba = QByteArray(colored_svg.encode("utf-8"))
        pixmap = QPixmap()
        if pixmap.loadFromData(ba, "SVG"):
            # احفظ الأيقونة في الكاش عشان المرة الجاية
            with _icon_cache_lock:
                _icon_cache[cache_key] = pixmap
            return QIcon(pixmap)
    except Exception as e:
        from utils.logger import logger

        logger.warning(f"Error coloring icon {relative_path}: {e}")

    return QIcon(path)


def get_app_icon(theme_manager=None) -> Any:
    """Load the application SVG using the user's selected accent colors."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QIcon, QPixmap

    from utils.app_icon import render_app_icon_svg

    if theme_manager is None:
        accent_start, accent_end = "#3584e4", "#1a5fb4"
    else:
        accent_start = theme_manager.get_accent_hex()
        accent_end = theme_manager.get_app_icon_gradient_end_hex()

    cache_key = (accent_start, accent_end)
    with _icon_cache_lock:
        cached_icon = _app_icon_cache.get(cache_key)
        if cached_icon is not None:
            return QIcon(cached_icon)

    try:
        svg_content = render_app_icon_svg(accent_start, accent_end)
        pixmap = QPixmap()
        if pixmap.loadFromData(QByteArray(svg_content.encode("utf-8")), "SVG"):
            icon = QIcon(pixmap)
            with _icon_cache_lock:
                _app_icon_cache[cache_key] = icon
            return QIcon(icon)
    except Exception as exc:
        from utils.logger import logger

        logger.warning("Error loading accent-aware application icon: %s", exc)

    fallback_path = resource_path(os.path.join("assets", "icon.ico"))
    return QIcon(fallback_path) if os.path.exists(fallback_path) else QIcon()


def get_masked_app_icon(
    size: int = 34, radius: int = 8, theme_manager=None
) -> Any:
    """Render the accent-aware application SVG with rounded corners."""
    from PySide6.QtCore import Qt, QSize
    from PySide6.QtGui import QPainter, QPainterPath, QPixmap

    scale_factor = 4
    render_size = size * scale_factor
    render_radius = radius * scale_factor

    original_pixmap = get_app_icon(theme_manager).pixmap(QSize(render_size, render_size))
    if original_pixmap.isNull():
        return original_pixmap

    rounded = QPixmap(render_size, render_size)
    rounded.fill(Qt.GlobalColor.transparent)
    painter = QPainter(rounded)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(0, 0, render_size, render_size, render_radius, render_radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, original_pixmap)
    painter.end()

    rounded.setDevicePixelRatio(scale_factor)
    return rounded
