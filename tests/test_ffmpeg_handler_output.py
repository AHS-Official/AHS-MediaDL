"""Regression tests for final media-output validation and safe remux failures."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.ffmpeg_handler import (
    _convert_and_extract_audio,
    _convert_video_container,
    _embed_selected_subtitles,
    _embed_subtitles_to_video,
    validate_media_output,
)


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

    def test_invalid_remux_output_is_removed_and_original_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "clip"
            source = Path(f"{base}.webm")
            target = Path(f"{base}.mp4")
            source.write_bytes(b"original webm")

            def remux(*_args, **_kwargs):
                target.write_bytes(b"invalid mp4 output")
                return subprocess.CompletedProcess([], 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch(
                    "core.ffmpeg_handler.run_with_cancellation",
                    side_effect=remux,
                ),
                patch(
                    "core.ffmpeg_handler.validate_media_output",
                    side_effect=RuntimeError("invalid container"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "failed validation"):
                    _convert_video_container(
                        None, str(base), str(target), "/usr/bin/ffmpeg"
                    )

            self.assertTrue(source.exists())
            self.assertEqual(source.read_bytes(), b"original webm")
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
                patch("core.ffmpeg_handler.validate_media_output") as validate,
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=remux),
            ):
                result = _convert_video_container(None, str(base), str(target), "/usr/bin/ffmpeg")

            self.assertEqual(result, str(target))
            self.assertTrue(target.is_file())
            self.assertFalse(source.exists())
            validate.assert_called_once_with(str(target), "video")



class TestAudioOutputConversion(unittest.TestCase):
    def test_failed_conversion_preserves_source_and_does_not_leave_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "track"
            source = Path(f"{base}.m4a")
            target = Path(f"{base}.mp3")
            source.write_bytes(b"original m4a")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch(
                    "core.ffmpeg_handler.run_with_cancellation",
                    return_value=subprocess.CompletedProcess([], 1, "", "conversion failed"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "original audio was retained"):
                    _convert_and_extract_audio(
                        None, str(base), str(target), "mp3", "/usr/bin/ffmpeg"
                    )

            self.assertTrue(source.is_file())
            self.assertEqual(source.read_bytes(), b"original m4a")
            self.assertFalse(target.exists())
            self.assertFalse(Path(f"{base}.ahs-tmp.mp3").exists())

    def test_successful_conversion_validates_temporary_file_before_removing_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "track"
            source = Path(f"{base}.m4a")
            target = Path(f"{base}.mp3")
            temporary = Path(f"{base}.ahs-tmp.mp3")
            source.write_bytes(b"original m4a")

            def convert(command, **_kwargs):
                Path(command[-1]).write_bytes(b"converted mp3")
                return subprocess.CompletedProcess(command, 0, "", "")

            def validate(path, expected_kind):
                self.assertEqual(path, str(temporary))
                self.assertEqual(expected_kind, "audio")
                self.assertTrue(source.exists())
                self.assertFalse(target.exists())

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=convert),
                patch("core.ffmpeg_handler.validate_media_output", side_effect=validate) as check,
            ):
                result = _convert_and_extract_audio(
                    None, str(base), str(target), "mp3", "/usr/bin/ffmpeg"
                )

            self.assertEqual(result, str(target))
            self.assertTrue(target.exists())
            self.assertFalse(source.exists())
            check.assert_called_once_with(str(temporary), "audio")

    def test_invalid_converted_audio_preserves_original_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "track"
            source = Path(f"{base}.m4a")
            target = Path(f"{base}.mp3")
            source.write_bytes(b"original m4a")

            def convert(command, **_kwargs):
                Path(command[-1]).write_bytes(b"wrong codec output")
                return subprocess.CompletedProcess(command, 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=convert),
                patch(
                    "core.ffmpeg_handler.validate_media_output",
                    side_effect=RuntimeError("audio codec mismatch"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "audio codec mismatch"):
                    _convert_and_extract_audio(
                        None, str(base), str(target), "mp3", "/usr/bin/ffmpeg"
                    )

            self.assertTrue(source.exists())
            self.assertFalse(target.exists())
            self.assertFalse(Path(f"{base}.ahs-tmp.mp3").exists())


class TestSubtitleEmbeddingSafety(unittest.TestCase):
    def test_single_subtitle_embedding_uses_optional_stream_mapping_and_replaces_video(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "clip.mp4"
            subtitle = Path(temp_dir) / "clip.srt"
            temporary = Path(f"{video}.temp.mp4")
            video.write_bytes(b"original video")
            subtitle.write_text("subtitle", encoding="utf-8")
            captured = {}

            def embed(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                Path(command[-1]).write_bytes(b"embedded video")
                return subprocess.CompletedProcess(command, 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=12.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=embed),
                patch("core.ffmpeg_handler.validate_media_output") as validate,
            ):
                result = _embed_subtitles_to_video(
                    None,
                    str(video.with_suffix("")),
                    str(video),
                    str(subtitle),
                    True,
                    True,
                    "srt",
                    "/usr/bin/ffmpeg",
                )

            command = captured["command"]
            self.assertEqual(result, str(video))
            self.assertEqual(video.read_bytes(), b"embedded video")
            self.assertFalse(subtitle.exists())
            self.assertFalse(temporary.exists())
            self.assertIn(["-map", "1:s?"], [command[index:index + 2] for index in range(len(command) - 1)])
            self.assertIn(["-c:s", "mov_text"], [command[index:index + 2] for index in range(len(command) - 1)])
            self.assertIn(["-disposition:s:0", "default"], [
                command[index:index + 2] for index in range(len(command) - 1)
            ])
            validate.assert_called_once_with(str(temporary), "video")
            self.assertEqual(captured["kwargs"]["total_duration"], 12.0)

    def test_multiple_subtitle_embedding_maps_each_first_stream_and_replaces_video(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "clip.webm"
            subtitles = [
                Path(temp_dir) / "clip.ar.srt",
                Path(temp_dir) / "clip.en.srt",
            ]
            temporary = Path(f"{video}.temp.webm")
            video.write_bytes(b"original video")
            for subtitle in subtitles:
                subtitle.write_text("subtitle", encoding="utf-8")
            captured = {}

            def embed(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                Path(command[-1]).write_bytes(b"embedded video")
                return subprocess.CompletedProcess(command, 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=20.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=embed),
                patch("core.ffmpeg_handler.validate_media_output") as validate,
            ):
                result = _embed_selected_subtitles(
                    None,
                    str(video),
                    [str(path) for path in subtitles],
                    "/usr/bin/ffmpeg",
                    autoplay_subtitles=True,
                )

            command = captured["command"]
            pairs = [command[index:index + 2] for index in range(len(command) - 1)]
            self.assertEqual(result, str(video))
            self.assertEqual(video.read_bytes(), b"embedded video")
            self.assertTrue(all(not subtitle.exists() for subtitle in subtitles))
            self.assertFalse(temporary.exists())
            self.assertIn(["-map", "1:s:0"], pairs)
            self.assertIn(["-map", "2:s:0"], pairs)
            self.assertIn(["-c:s", "webvtt"], pairs)
            self.assertIn(["-disposition:s:0", "default"], pairs)
            validate.assert_called_once_with(str(temporary), "video")
            self.assertEqual(captured["kwargs"]["total_duration"], 20.0)

    def test_single_subtitle_embedding_keeps_original_when_temp_is_invalid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "clip.mp4"
            subtitle = Path(temp_dir) / "clip.srt"
            temporary = Path(f"{video}.temp.mp4")
            video.write_bytes(b"original valid video")
            subtitle.write_text("1\n00:00:01,000 --> 00:00:02,000\nText\n", encoding="utf-8")

            def embed(command, **_kwargs):
                Path(command[-1]).write_bytes(b"corrupt embedded video")
                return subprocess.CompletedProcess(command, 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=embed),
                patch(
                    "core.ffmpeg_handler.validate_media_output",
                    side_effect=RuntimeError("invalid embedded video"),
                ),
            ):
                result = _embed_subtitles_to_video(
                    None,
                    str(video.with_suffix("")),
                    str(video),
                    str(subtitle),
                    True,
                    False,
                    "srt",
                    "/usr/bin/ffmpeg",
                )

            self.assertEqual(result, str(video))
            self.assertEqual(video.read_bytes(), b"original valid video")
            self.assertTrue(subtitle.exists())
            self.assertFalse(temporary.exists())

    def test_multiple_subtitle_embedding_keeps_original_when_temp_is_invalid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "clip.mp4"
            subtitle = Path(temp_dir) / "clip.ar.srt"
            temporary = Path(f"{video}.temp.mp4")
            video.write_bytes(b"original valid video")
            subtitle.write_text("subtitle", encoding="utf-8")

            def embed(command, **_kwargs):
                Path(command[-1]).write_bytes(b"corrupt embedded video")
                return subprocess.CompletedProcess(command, 0, "", "")

            with (
                patch("core.ffmpeg_handler.get_media_duration_seconds", return_value=10.0),
                patch("core.ffmpeg_handler.run_with_cancellation", side_effect=embed),
                patch(
                    "core.ffmpeg_handler.validate_media_output",
                    side_effect=RuntimeError("invalid embedded video"),
                ),
            ):
                result = _embed_selected_subtitles(
                    None,
                    str(video),
                    [str(subtitle)],
                    "/usr/bin/ffmpeg",
                )

            self.assertEqual(result, str(video))
            self.assertEqual(video.read_bytes(), b"original valid video")
            self.assertTrue(subtitle.exists())
            self.assertFalse(temporary.exists())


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
