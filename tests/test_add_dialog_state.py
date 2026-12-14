from __future__ import annotations

import unittest

from ahs_mediadl.ui.add_dialog_state import (
    DOWNLOAD_MODE_AUDIO,
    DOWNLOAD_MODE_SCAN,
    DOWNLOAD_MODE_VIDEO,
    QUICK_AUDIO_QUALITY_VALUES,
    QUICK_VIDEO_QUALITY_VALUES,
    action_label_for_download_mode,
    download_mode_from_switches,
    is_quick_download_mode,
    quick_output_kind,
    quick_quality_label,
    should_use_multi_url_scan,
)


class AddDialogStateTests(unittest.TestCase):
    def test_scan_mode_is_the_default_and_uses_a_scan_action(self):
        self.assertEqual(action_label_for_download_mode(DOWNLOAD_MODE_SCAN), "فحص واختيار")
        self.assertFalse(is_quick_download_mode(DOWNLOAD_MODE_SCAN))
        self.assertIsNone(quick_output_kind(DOWNLOAD_MODE_SCAN))

    def test_video_quick_mode_maps_to_video_output(self):
        self.assertEqual(action_label_for_download_mode(DOWNLOAD_MODE_VIDEO), "تحميل فيديو سريع")
        self.assertTrue(is_quick_download_mode(DOWNLOAD_MODE_VIDEO))
        self.assertEqual(quick_output_kind(DOWNLOAD_MODE_VIDEO), "video")

    def test_audio_quick_mode_maps_to_audio_output(self):
        self.assertEqual(action_label_for_download_mode(DOWNLOAD_MODE_AUDIO), "تحميل صوت سريع")
        self.assertTrue(is_quick_download_mode(DOWNLOAD_MODE_AUDIO))
        self.assertEqual(quick_output_kind(DOWNLOAD_MODE_AUDIO), "audio")

    def test_unknown_mode_falls_back_to_scan_label_and_behavior(self):
        self.assertEqual(action_label_for_download_mode("unknown"), "فحص واختيار")
        self.assertFalse(is_quick_download_mode("unknown"))
        self.assertIsNone(quick_output_kind("unknown"))

    def test_quick_switches_off_means_scan_mode(self):
        self.assertEqual(download_mode_from_switches(False, False), DOWNLOAD_MODE_SCAN)

    def test_video_switch_selects_video_quick_mode(self):
        self.assertEqual(download_mode_from_switches(True, False), DOWNLOAD_MODE_VIDEO)

    def test_audio_switch_selects_audio_quick_mode(self):
        self.assertEqual(download_mode_from_switches(False, True), DOWNLOAD_MODE_AUDIO)

    def test_conflicting_quick_switches_fall_back_to_scan(self):
        self.assertEqual(download_mode_from_switches(True, True), DOWNLOAD_MODE_SCAN)

    def test_explicit_multi_input_uses_multi_scan_even_for_one_url(self):
        self.assertTrue(should_use_multi_url_scan("multi", 1))

    def test_single_input_keeps_single_scan_for_one_url(self):
        self.assertFalse(should_use_multi_url_scan("single", 1))

    def test_multiple_urls_use_multi_scan_even_if_single_mode_was_selected(self):
        self.assertTrue(should_use_multi_url_scan("single", 2))

    def test_invalid_url_count_is_treated_as_empty(self):
        self.assertFalse(should_use_multi_url_scan("single", "invalid"))


    def test_quick_video_quality_choices_match_the_supported_menu(self):
        self.assertEqual(
            QUICK_VIDEO_QUALITY_VALUES,
            ("best", "worst", 144, 240, 360, 480, 720, 1080),
        )

    def test_quick_audio_quality_choices_are_best_and_worst(self):
        self.assertEqual(QUICK_AUDIO_QUALITY_VALUES, ("best", "worst"))

    def test_quick_quality_labels_are_localized(self):
        self.assertEqual(quick_quality_label("best"), "أفضل جودة")
        self.assertEqual(quick_quality_label("worst"), "أسوأ جودة")
        self.assertEqual(quick_quality_label(720), "720p")


if __name__ == "__main__":
    unittest.main()
