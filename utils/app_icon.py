"""Accent-aware rendering for the original AHS-MediaDL SVG application icon."""

import re
import xml.etree.ElementTree as ET

from utils.paths import resource_path

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
HEX_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def _mix_hex(start: str, end: str, ratio: float) -> str:
    """Interpolate two RGB hex colors without changing the SVG artwork."""
    ratio = max(0.0, min(1.0, ratio))
    start_rgb = tuple(int(start[index : index + 2], 16) for index in (1, 3, 5))
    end_rgb = tuple(int(end[index : index + 2], 16) for index in (1, 3, 5))
    mixed = tuple(
        round(start_value + (end_value - start_value) * ratio)
        for start_value, end_value in zip(start_rgb, end_rgb, strict=True)
    )
    return "#" + "".join(f"{channel:02x}" for channel in mixed)


def _find_gradient(root: ET.Element, gradient_id: str) -> ET.Element | None:
    return next(
        (
            element
            for element in root.iter()
            if (
                element.tag.endswith("linearGradient")
                or element.tag.endswith("radialGradient")
            )
            and element.get("id") == gradient_id
        ),
        None,
    )


def _offset_ratio(offset: str | None) -> float:
    value = (offset or "0").strip()
    if value.endswith("%"):
        return float(value[:-1]) / 100.0
    return float(value)


def render_app_icon_svg(accent_start: str, accent_end: str) -> str:
    """Render assets/Icon.svg with a user-selected background gradient.

    The original white cloud, download arrow, AHS lettering, highlights and
    silhouette stay intact. Only background-related colors follow the accent.
    """
    for color in (accent_start, accent_end):
        if not HEX_COLOR_PATTERN.fullmatch(color):
            raise ValueError(f"Invalid application icon color: {color!r}")

    icon_path = resource_path("assets/Icon.svg")
    root = ET.parse(icon_path).getroot()

    background_gradient = _find_gradient(root, "bgGrad")
    if background_gradient is None:
        raise ValueError("Application icon background gradient was not found")

    background_stops = [
        element for element in background_gradient if element.tag.endswith("stop")
    ]
    if len(background_stops) < 2:
        raise ValueError("Application icon background gradient has insufficient stops")

    for stop in background_stops:
        stop.set(
            "stop-color",
            _mix_hex(accent_start, accent_end, _offset_ratio(stop.get("offset"))),
        )

    top_sheen = _find_gradient(root, "topSheen")
    if top_sheen is not None:
        sheen_stops = [
            element for element in top_sheen if element.tag.endswith("stop")
        ]
        for index, stop in enumerate(sheen_stops):
            stop.set(
                "stop-color",
                _mix_hex(accent_start, "#ffffff", 0.34) if index == 0 else accent_start,
            )

    rim_gradient = _find_gradient(root, "rimGrad")
    if rim_gradient is not None:
        rim_stops = [
            element for element in rim_gradient if element.tag.endswith("stop")
        ]
        if rim_stops:
            rim_stops[-1].set("stop-color", _mix_hex(accent_end, "#000000", 0.52))

    shadow_filter = next(
        (
            element
            for element in root.iter()
            if element.tag.endswith("filter") and element.get("id") == "fgShadow"
        ),
        None,
    )
    if shadow_filter is not None:
        for element in shadow_filter.iter():
            if element.tag.endswith("feDropShadow"):
                element.set("flood-color", _mix_hex(accent_end, "#000000", 0.38))

    ET.register_namespace("", SVG_NAMESPACE)
    return ET.tostring(root, encoding="unicode")
