"""Tests for the accent-aware application icon renderer."""

import unittest
import xml.etree.ElementTree as ET

from utils.app_icon import render_app_icon_svg


class TestApplicationIconRendering(unittest.TestCase):
    def test_background_gradient_tracks_supplied_accent_colors(self):
        cases = (
            ("#ff5e3a", "#e01a4f"),
            ("#3b82f6", "#1e3a8a"),
            ("#8b5cf6", "#4c1d95"),
            ("#10b981", "#064e3b"),
        )
        for accent_start, accent_end in cases:
            with self.subTest(accent_start=accent_start):
                root = ET.fromstring(render_app_icon_svg(accent_start, accent_end))
                stops = {
                    element.get("id"): element
                    for element in root.iter()
                    if element.tag.endswith("stop")
                }
                self.assertEqual(stops["bg-accent-start"].get("stop-color"), accent_start)
                self.assertEqual(stops["bg-accent-end"].get("stop-color"), accent_end)

    def test_foreground_artwork_keeps_its_original_colors(self):
        root = ET.fromstring(render_app_icon_svg("#8b5cf6", "#4c1d95"))
        gradients = {
            element.get("id"): element
            for element in root.iter()
            if element.tag.endswith("linearGradient")
        }
        accent_stops = [
            element.get("stop-color")
            for element in gradients["accent"]
            if element.tag.endswith("stop")
        ]
        self.assertEqual(accent_stops, ["#ffffff", "#dce8f8"])
        self.assertTrue(
            any(
                element.tag.endswith("path") and element.get("fill") == "url(#accent)"
                for element in root.iter()
            )
        )


if __name__ == "__main__":
    unittest.main()
