"""Accent-aware rendering for the application's SVG icon."""

import re
import xml.etree.ElementTree as ET

from utils.paths import resource_path

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
HEX_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def render_app_icon_svg(accent_start: str, accent_end: str) -> str:
    """Render the original app icon with the selected accent gradient."""
    for color in (accent_start, accent_end):
        if not HEX_COLOR_PATTERN.fullmatch(color):
            raise ValueError(f"Invalid application icon color: {color!r}")

    icon_path = resource_path("assets/com.ahs.mediadl.svg")
    root = ET.parse(icon_path).getroot()

    background_gradient = next(
        (
            element
            for element in root.iter()
            if element.tag.endswith("linearGradient") and element.get("id") == "bg"
        ),
        None,
    )
    if background_gradient is None:
        raise ValueError("Application icon background gradient was not found")

    stops = {
        element.get("id"): element
        for element in background_gradient
        if element.tag.endswith("stop")
    }
    start_stop = stops.get("bg-accent-start")
    end_stop = stops.get("bg-accent-end")
    if start_stop is None or end_stop is None:
        raise ValueError("Application icon accent stops were not found")

    start_stop.set("stop-color", accent_start)
    end_stop.set("stop-color", accent_end)

    ET.register_namespace("", SVG_NAMESPACE)
    return ET.tostring(root, encoding="unicode")
