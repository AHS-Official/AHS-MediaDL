"""Regression tests for final media-output validation and safe remux failures."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.ffmpeg_handler import _convert_video_container, validate_media_output


class TestVideoContainerConversion(unittest.TestCase):
    def test_failed_remux_preserves_original_and_does_not_rename_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "clip"
            source = Path(f"{base}.webm")
            target = Path(f"{base}.mp4")
            source.write_bytes(b"original webm")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch(
                    "core.ffmpeg_handler.run_with_cancellation",
                    return_value=subprocess.CompletedProcess([], 1, "", "remux failed"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "original file was retained"):
                    _convert_video_container(None, str(base), str(target), "/usr/bin/ffmpeg")

            self.assertTrue(source.is_file())
            self.assertEqual(source.read_bytes(), b"original webm")
            self.assertFalse(target.exists())

    def test_cancelled_remux_removes_partial_target_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "clip"
            source = Path(f"{base}.webm")
            target = Path(f"{base}.mp4")
            source.write_bytes(b"original webm")

            def cancel_during_remux(*_args, **_kwargs):
                target.write_bytes(b"partial mp4")
                raise RuntimeError("DOWNLOAD_CANCELLED")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch(
                    "core.ffmpeg_handler.run_with_cancellation",
                    side_effect=cancel_during_remux,
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                    _convert_video_container(
                        None,
                        str(base),
                        str(target),
                        "/usr/bin/ffmpeg",
                        cancel_check=lambda: True,
                    )

            self.assertTrue(source.is_file())
            self.assertFalse(target.exists())

    def test_successful_remux_removes_source_only_after_output_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "clip"
            source = Path(f"{base}.webm")
            target = Path(f"{base}.mp4")
            source.write_bytes(b"original webm")

            def remux(*_args, **_kwargs):
                target.write_bytes(b"converted mp4")
                return subprocess.CompletedProcess([], 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=remux),
            ):
                result = _convert_video_container(None, str(base), str(target), "/usr/bin/ffmpeg")

            self.assertEqual(result, str(target))
            self.assertTrue(target.is_file())
            self.assertFalse(source.exists())


class TestFinalMediaOutputValidation(unittest.TestCase):
    def test_missing_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = Path(temp_dir) / "missing.mp4"
            with patch("core.ffmpeg_handler.get_ffprobe_path", return_value=None):
                with self.assertRaises(FileNotFoundError):
                    validate_media_output(str(missing), "video")

    def test_empty_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            empty = Path(temp_dir) / "empty.mp4"
            empty.write_bytes(b"")
            with patch("core.ffmpeg_handler.get_ffprobe_path", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "empty"):
                    validate_media_output(str(empty), "video")

    def test_container_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "clip.mp4"
            output.write_bytes(b"not really mp4")
            probe = {
                "format": {"format_name": "matroska,webm"},
                "streams": [{"codec_type": "video"}],
            }
            completed = subprocess.CompletedProcess([], 0, json.dumps(probe), "")
            with (
                patch("core.ffmpeg_handler.get_ffprobe_path", return_value="/usr/bin/ffprobe"),
                patch("core.ffmpeg_handler.subprocess.run", return_value=completed),
            ):
                with self.assertRaisesRegex(RuntimeError, "container does not match"):
                    validate_media_output(str(output), "video")

    def test_expected_stream_is_required(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "track.mp3"
            output.write_bytes(b"fake audio bytes")
            probe = {
                "format": {"format_name": "mp3"},
                "streams": [{"codec_type": "video"}],
            }
            completed = subprocess.CompletedProcess([], 0, json.dumps(probe), "")
            with (
                patch("core.ffmpeg_handler.get_ffprobe_path", return_value="/usr/bin/ffprobe"),
                patch("core.ffmpeg_handler.subprocess.run", return_value=completed),
            ):
                with self.assertRaisesRegex(RuntimeError, "expected audio stream"):
                    validate_media_output(str(output), "audio")

    def test_audio_codec_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "track.mp3"
            output.write_bytes(b"fake audio bytes")
            probe = {
                "format": {"format_name": "mp3"},
                "streams": [{"codec_type": "audio", "codec_name": "aac"}],
            }
            completed = subprocess.CompletedProcess([], 0, json.dumps(probe), "")
            with (
                patch("core.ffmpeg_handler.get_ffprobe_path", return_value="/usr/bin/ffprobe"),
                patch("core.ffmpeg_handler.subprocess.run", return_value=completed),
            ):
                with self.assertRaisesRegex(RuntimeError, "audio codec does not match"):
                    validate_media_output(str(output), "audio")

    def test_valid_m4a_and_opus_outputs_pass(self):
        fixtures = (
            ("track.m4a", "mov,mp4,m4a,3gp,3g2,mj2", "aac"),
            ("track.opus", "ogg", "opus"),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            for filename, format_name, codec_name in fixtures:
                with self.subTest(filename=filename):
                    output = Path(temp_dir) / filename
                    output.write_bytes(b"fake audio bytes")
                    probe = {
                        "format": {"format_name": format_name},
                        "streams": [
                            {"codec_type": "audio", "codec_name": codec_name}
                        ],
                    }
                    completed = subprocess.CompletedProcess([], 0, json.dumps(probe), "")
                    with (
                        patch(
                            "core.ffmpeg_handler.get_ffprobe_path",
                            return_value="/usr/bin/ffprobe",
                        ),
                        patch("core.ffmpeg_handler.subprocess.run", return_value=completed),
                    ):
                        validate_media_output(str(output), "audio")

    def test_valid_mp3_audio_output_passes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "track.mp3"
            output.write_bytes(b"fake audio bytes")
            probe = {
                "format": {"format_name": "mp3"},
                "streams": [{"codec_type": "audio", "codec_name": "mp3"}],
            }
            completed = subprocess.CompletedProcess([], 0, json.dumps(probe), "")
            with (
                patch("core.ffmpeg_handler.get_ffprobe_path", return_value="/usr/bin/ffprobe"),
                patch("core.ffmpeg_handler.subprocess.run", return_value=completed),
            ):
                validate_media_output(str(output), "audio")


if __name__ == "__main__":
    unittest.main()
