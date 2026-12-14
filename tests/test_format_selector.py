from __future__ import annotations

import unittest

from ahs_mediadl.services.errors import FormatSelectionError
from ahs_mediadl.services.format_selector import (
    MediaFormat,
    build_format_selector,
    build_playlist_format_selector,
    build_quick_audio_selector,
    build_quick_video_selector,
    get_available_audio_formats,
    get_available_video_formats,
    format_option_label,
)


class AvailableFormatTests(unittest.TestCase):
    def setUp(self):
        self.info = {
            "formats": [
                {
                    "format_id": "v720-h264", "ext": "mp4", "width": 1280,
                    "height": 720, "fps": 30, "vcodec": "avc1.64001f",
                    "acodec": "none", "vbr": 1800, "tbr": 1900,
                    "filesize": 8_000_000, "format_note": "720p",
                    "dynamic_range": "SDR",
                },
                {
                    "format_id": "v720-vp9", "ext": "webm", "width": 1280,
                    "height": 720, "fps": 60, "vcodec": "vp9",
                    "acodec": "none", "vbr": 2400, "tbr": 2500,
                    "filesize_approx": 10_000_000,
                },
                {
                    "format_id": "v1080-progressive", "ext": "mp4",
                    "width": 1920, "height": 1080, "fps": 30,
                    "vcodec": "avc1", "acodec": "mp4a.40.2",
                    "tbr": 3500, "filesize": 20_000_000,
                },
                {
                    "format_id": "aopus", "ext": "webm", "vcodec": "none",
                    "acodec": "opus", "abr": 160, "asr": 48000,
                    "audio_channels": 2, "filesize_approx": 1_500_000,
                    "language": "ar",
                },
                {
                    "format_id": "aaac", "ext": "m4a", "vcodec": "none",
                    "acodec": "mp4a.40.2", "abr": 128, "asr": 44100,
                    "audio_channels": 2, "filesize": 1_200_000,
                },
                {"format_id": "thumbnail", "vcodec": "none", "acodec": "none"},
                {"format_id": "invalid-no-codecs"},
                None,
                {"height": 720, "vcodec": "avc1", "acodec": "none"},
            ]
        }

    def test_video_formats_include_every_variant_and_sort_highest_first(self):
        formats = get_available_video_formats(self.info)
        self.assertEqual(
            [item.format_id for item in formats],
            ["v1080-progressive", "v720-vp9", "v720-h264"],
        )
        self.assertEqual(formats[1].resolution, "1280×720")
        self.assertEqual(formats[1].fps, 60)
        self.assertEqual(formats[1].vcodec, "vp9")
        self.assertEqual(formats[1].bitrate_kbps, 2400)

    def test_same_resolution_is_not_collapsed_to_one_format(self):
        formats = get_available_video_formats(self.info)
        self.assertEqual(sum(item.height == 720 for item in formats), 2)

    def test_progressive_video_is_identified(self):
        formats = get_available_video_formats(self.info)
        progressive = formats[0]
        self.assertTrue(progressive.has_video)
        self.assertTrue(progressive.has_audio)
        self.assertTrue(progressive.is_progressive)

    def test_audio_formats_are_standalone_and_sorted_by_bitrate(self):
        formats = get_available_audio_formats(self.info)
        self.assertEqual([item.format_id for item in formats], ["aopus", "aaac"])
        self.assertEqual(formats[0].sample_rate, 48000)
        self.assertEqual(formats[0].audio_channels, 2)
        self.assertEqual(formats[0].language, "ar")

    def test_size_prefers_exact_then_approximate_and_marks_estimate(self):
        formats = {item.format_id: item for item in get_available_video_formats(self.info)}
        self.assertEqual(formats["v720-h264"].size_bytes, 8_000_000)
        self.assertFalse(formats["v720-h264"].size_is_approximate)
        self.assertEqual(formats["v720-vp9"].size_bytes, 10_000_000)
        self.assertTrue(formats["v720-vp9"].size_is_approximate)

    def test_malformed_numeric_metadata_is_ignored(self):
        info = {"formats": [{
            "format_id": "bad-metadata", "vcodec": "avc1", "acodec": "none",
            "height": "not-a-number", "width": True, "fps": float("nan"),
            "vbr": float("inf"), "filesize": -10,
        }]}
        item = get_available_video_formats(info)[0]
        self.assertIsNone(item.height)
        self.assertIsNone(item.width)
        self.assertIsNone(item.fps)
        self.assertIsNone(item.vbr)
        self.assertIsNone(item.filesize)

    def test_missing_or_invalid_formats_return_empty_collections(self):
        self.assertEqual(get_available_video_formats(None), ())
        self.assertEqual(get_available_audio_formats({"formats": None}), ())
        self.assertEqual(get_available_video_formats({"formats": "not-a-list"}), ())

    def test_unsafe_source_format_ids_are_not_exposed_as_choices(self):
        info = {"formats": [{
            "format_id": "137+251/best[height>720]",
            "height": 720,
            "vcodec": "avc1",
            "acodec": "none",
        }]}
        self.assertEqual(get_available_video_formats(info), ())

    def test_video_format_label_shows_resolution_codec_fps_bitrate_size_and_id(self):
        item = get_available_video_formats(self.info)[1]
        label = format_option_label(item, media_kind="video")
        for expected in ("1280×720", "VP9", "60 FPS", "2400 kbps", "~9.5 MB", "ID v720-vp9"):
            with self.subTest(expected=expected):
                self.assertIn(expected, label)

    def test_audio_format_label_shows_codec_bitrate_sample_rate_and_id(self):
        item = get_available_audio_formats(self.info)[0]
        label = format_option_label(item, media_kind="audio")
        for expected in ("OPUS", "160 kbps", "48 kHz", "2 ch", "WEBM", "~1.4 MB", "ID aopus"):
            with self.subTest(expected=expected):
                self.assertIn(expected, label)


class FormatSelectorBuilderTests(unittest.TestCase):
    def setUp(self):
        self.video = MediaFormat(
            format_id="137", height=1080, vcodec="avc1", acodec="none"
        )
        self.progressive = MediaFormat(
            format_id="22", height=720, vcodec="avc1", acodec="mp4a"
        )
        self.audio = MediaFormat(
            format_id="251", vcodec="none", acodec="opus", abr=160
        )

    def test_explicit_video_and_audio_formats_are_combined(self):
        self.assertEqual(build_format_selector(self.video, self.audio), "137+251")

    def test_video_only_is_supported(self):
        self.assertEqual(build_format_selector(self.video, None), "137")

    def test_audio_only_is_supported(self):
        self.assertEqual(build_format_selector(None, self.audio), "251")

    def test_best_and_worst_aliases_are_stream_specific(self):
        self.assertEqual(build_format_selector("best", "best"), "bestvideo+bestaudio/best")
        self.assertEqual(build_format_selector("worst", "worst"), "worstvideo+worstaudio/worst")
        self.assertEqual(build_format_selector("best", "worst"), "bestvideo+worstaudio")
        self.assertEqual(build_format_selector("worst", None), "worstvideo/worst")
        self.assertEqual(build_format_selector(None, "best"), "bestaudio/best")
        self.assertEqual(build_format_selector(None, "worst"), "worstaudio/worst")

    def test_both_none_is_rejected(self):
        with self.assertRaises(FormatSelectionError):
            build_format_selector(None, None)

    def test_wrong_stream_type_is_rejected(self):
        with self.assertRaises(FormatSelectionError):
            build_format_selector(self.audio, None)
        with self.assertRaises(FormatSelectionError):
            build_format_selector(None, self.video)

    def test_progressive_video_cannot_be_combined_with_a_second_audio_track(self):
        with self.assertRaises(FormatSelectionError):
            build_format_selector(self.progressive, self.audio)

    def test_format_ids_cannot_inject_selector_operators(self):
        for unsafe in ("137+251", "137/best", "137[height>720]", "137 251"):
            with self.subTest(unsafe=unsafe):
                with self.assertRaises(FormatSelectionError):
                    build_format_selector(unsafe, None)

    def test_manually_constructed_media_format_ids_are_validated_too(self):
        unsafe = MediaFormat(
            format_id="137+251", height=720, vcodec="avc1", acodec="none"
        )
        with self.assertRaises(FormatSelectionError):
            build_format_selector(unsafe, None)


class QuickSelectorTests(unittest.TestCase):
    def test_video_best_and_worst_selectors_keep_best_audio_when_possible(self):
        self.assertEqual(
            build_quick_video_selector("best"), "bestvideo+bestaudio/best"
        )
        self.assertEqual(
            build_quick_video_selector("worst"), "worstvideo+bestaudio/worst"
        )

    def test_video_resolution_is_a_ceiling_not_an_exact_match(self):
        self.assertEqual(
            build_quick_video_selector(720),
            "bestvideo[height<=720]+bestaudio/best[height<=720]",
        )
        self.assertEqual(
            build_quick_video_selector("480p"),
            "bestvideo[height<=480]+bestaudio/best[height<=480]",
        )

    def test_legacy_none_still_means_best_video(self):
        self.assertEqual(build_quick_video_selector(), "bestvideo+bestaudio/best")

    def test_invalid_video_quality_is_rejected(self):
        for invalid in (True, 0, -1, "ultra", "1080p+worst"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(FormatSelectionError):
                    build_quick_video_selector(invalid)

    def test_audio_best_and_worst_selectors(self):
        self.assertEqual(build_quick_audio_selector("best"), "bestaudio/best")
        self.assertEqual(build_quick_audio_selector("worst"), "worstaudio/worst")

    def test_invalid_audio_quality_is_rejected(self):
        for invalid in ("medium", "Best/best", 160):
            with self.subTest(invalid=invalid):
                with self.assertRaises(FormatSelectionError):
                    build_quick_audio_selector(invalid)


class PlaylistSelectorTests(unittest.TestCase):
    def test_default_playlist_selector_uses_best_video_and_audio(self):
        self.assertEqual(
            build_playlist_format_selector(),
            "bestvideo+bestaudio/best",
        )

    def test_playlist_selector_supports_worst_video_and_audio_independently(self):
        self.assertEqual(
            build_playlist_format_selector("worst", "best"),
            "worstvideo+bestaudio/worst",
        )
        self.assertEqual(
            build_playlist_format_selector("best", "worst"),
            "bestvideo+worstaudio/best",
        )
        self.assertEqual(
            build_playlist_format_selector("worst", "worst"),
            "worstvideo+worstaudio/worst",
        )

    def test_playlist_height_choices_are_maximums_and_keep_audio_choice(self):
        self.assertEqual(
            build_playlist_format_selector(720, "best"),
            "bestvideo[height<=720]+bestaudio/best[height<=720]",
        )
        self.assertEqual(
            build_playlist_format_selector("480p", "worst"),
            "bestvideo[height<=480]+worstaudio/best[height<=480]",
        )

    def test_invalid_playlist_audio_or_video_quality_is_rejected(self):
        with self.assertRaises(FormatSelectionError):
            build_playlist_format_selector("ultra", "best")
        with self.assertRaises(FormatSelectionError):
            build_playlist_format_selector("best", "medium")


if __name__ == "__main__":
    unittest.main()
