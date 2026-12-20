"""Tests for rendering the original SVG application icon with dynamic accents."""

import unittest
import xml.etree.ElementTree as ET

from utils.app_icon import render_app_icon_svg


def _gradient(root, gradient_id):
    return next(
        element
        for element in root.iter()
        if (
            element.tag.endswith("linearGradient")
            or element.tag.endswith("radialGradient")
        )
        and element.get("id") == gradient_id
    )


class TestApplicationIconRendering(unittest.TestCase):
    def test_original_background_gradient_tracks_the_selected_accent(self):
        cases = (
            ("#ff5e3a", "#e01a4f"),
            ("#3b82f6", "#1e3a8a"),
            ("#8b5cf6", "#4c1d95"),
            ("#10b981", "#064e3b"),
        )
        for accent_start, accent_end in cases:
            with self.subTest(accent_start=accent_start):
                root = ET.fromstring(render_app_icon_svg(accent_start, accent_end))
                stops = [
                    element
                    for element in _gradient(root, "bgGrad")
                    if element.tag.endswith("stop")
                ]
                self.assertEqual(stops[0].get("stop-color"), accent_start)
                self.assertEqual(stops[-1].get("stop-color"), accent_end)
                self.assertGreaterEqual(len(stops), 4)
                self.assertNotEqual(stops[1].get("stop-color"), "#ff5324")

    def test_original_white_cloud_download_and_lettering_are_preserved(self):
        root = ET.fromstring(render_app_icon_svg("#8b5cf6", "#4c1d95"))
        foreground_stops = [
            element.get("stop-color")
            for element in _gradient(root, "fgGrad")
            if element.tag.endswith("stop")
        ]
        self.assertEqual(foreground_stops, ["#ffffff", "#ececec"])
        self.assertTrue(
            any(
                element.tag.endswith("path") and element.get("fill") == "url(#fgGrad)"
                for element in root.iter()
            )
        )
        shadow = next(element for element in root.iter() if element.tag.endswith("feDropShadow"))
        self.assertNotEqual(shadow.get("flood-color"), "#9e2000")

    def test_background_sheen_and_rim_follow_the_selected_accent_family(self):
        root = ET.fromstring(render_app_icon_svg("#3b82f6", "#1e3a8a"))
        sheen = [
            element for element in _gradient(root, "topSheen")
            if element.tag.endswith("stop")
        ]
        rim = [
            element for element in _gradient(root, "rimGrad")
            if element.tag.endswith("stop")
        ]
        self.assertNotEqual(sheen[0].get("stop-color"), "#ffd05a")
        self.assertNotEqual(rim[-1].get("stop-color"), "#8a1a00")

    def test_invalid_accent_colors_are_rejected(self):
        with self.assertRaises(ValueError):
            render_app_icon_svg("orange", "#1e3a8a")


if __name__ == "__main__":
    unittest.main()
