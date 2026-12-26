import io
import os
import signal
import tempfile
import threading
import unittest
from unittest.mock import Mock, call, patch

try:
    from core.ffmpeg_handler import (
        _convert_subtitle_files,
        _embed_selected_subtitles,
        _embed_subtitles_to_video,
        _handle_subtitles_rename,
        _is_cancellation_error,
        _process_audio_subtitles,
        _terminate_process_tree,
        run_with_cancellation,
    )

    FFMPEG_HANDLER_AVAILABLE = True
except ImportError:
    FFMPEG_HANDLER_AVAILABLE = False


@unittest.skipUnless(
    FFMPEG_HANDLER_AVAILABLE and os.name == "posix",
    "The FFmpeg handler and POSIX process groups are required",
)
class TestFFmpegHandlerProcessLifecycle(unittest.TestCase):
    def setUp(self):
        self.process = Mock()
        self.process.pid = 24680
        self.process.poll.return_value = None
        self.process.stdout = None
        self.process.stderr = None
        self.process.wait.return_value = 0

    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_ffmpeg_starts_in_an_isolated_session(self, popen):
        self.process.poll.return_value = 0
        popen.return_value = self.process

        result = run_with_cancellation(["/usr/bin/ffmpeg", "-version"])

        self.assertIs(result, self.process)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    @patch("services.process_control.os.killpg")
    def test_termination_reaches_children_after_group_leader_exits(self, killpg):
        self.process.poll.return_value = 0
        killpg.side_effect = [None, ProcessLookupError()]

        _terminate_process_tree(self.process)

        self.assertEqual(
            [call.args for call in killpg.call_args_list],
            [
                (self.process.pid, signal.SIGTERM),
                (self.process.pid, 0),
            ],
        )
        self.process.wait.assert_called_with(timeout=1.0)

    @patch("services.process_control.time.sleep")
    @patch("services.process_control.time.monotonic")
    @patch("services.process_control.os.killpg")
    def test_termination_escalates_to_sigkill_when_group_survives(self, killpg, monotonic, sleep):
        clock = [0.0]
        monotonic.side_effect = lambda: clock[0]
        sleep.side_effect = lambda duration: clock.__setitem__(0, clock[0] + duration + 1.0)
        killpg.return_value = None  # The group remains present until SIGKILL.

        _terminate_process_tree(self.process)

        self.assertIn(call(self.process.pid, signal.SIGTERM), killpg.call_args_list)
        self.assertIn(call(self.process.pid, signal.SIGKILL), killpg.call_args_list)

    @patch("services.process_control.os.killpg")
    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_cancel_request_cleans_up_the_process_group(self, popen, killpg):
        popen.return_value = self.process
        killpg.side_effect = [None, ProcessLookupError()]

        cancel_checks = iter((False, True))
        with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
            run_with_cancellation(
                ["/usr/bin/ffmpeg", "-i", "input.mp4", "output.mp4"],
                cancel_check=lambda: next(cancel_checks),
            )

        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertIn(call(self.process.pid, signal.SIGTERM), killpg.call_args_list)
        self.process.wait.assert_called()

    @patch("services.process_control.os.killpg")
    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_cancellation_after_process_exit_still_cleans_up_descendants(self, popen, killpg):
        self.process.poll.return_value = 0
        popen.return_value = self.process
        killpg.side_effect = [None, ProcessLookupError()]
        cancel_checks = iter((False, True))

        with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
            run_with_cancellation(
                ["/usr/bin/ffmpeg", "-i", "input.mp4", "output.mp4"],
                cancel_check=lambda: next(cancel_checks),
            )

        self.assertIn(call(self.process.pid, signal.SIGTERM), killpg.call_args_list)
        self.process.wait.assert_called_with(timeout=1.0)

    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_binary_stderr_reader_stops_at_eof(self, popen):
        self.process.poll.return_value = 0
        self.process.stderr = io.BytesIO(b"frame=1 time=00:00:01.0\n")
        popen.return_value = self.process
        created_threads = []
        original_thread = threading.Thread

        def capture_thread(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            created_threads.append(thread)
            return thread

        worker = Mock()
        with patch("core.ffmpeg_handler.threading.Thread", side_effect=capture_thread):
            run_with_cancellation(
                ["/usr/bin/ffmpeg", "-i", "input.mp4", "output.mp4"],
                worker=worker,
                total_duration=10,
                text=False,
            )

        self.assertEqual(len(created_threads), 1)
        self.assertFalse(created_threads[0].is_alive())

    @patch("services.process_control.os.killpg")
    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_unexpected_callback_error_still_cleans_up_process(self, popen, killpg):
        popen.return_value = self.process
        killpg.side_effect = [None, ProcessLookupError()]

        callback_count = 0

        def broken_cancel_check():
            nonlocal callback_count
            callback_count += 1
            if callback_count > 1:
                raise RuntimeError("cancel callback failed")
            return False

        with self.assertRaisesRegex(RuntimeError, "cancel callback failed"):
            run_with_cancellation(
                ["/usr/bin/ffmpeg", "-i", "input.mp4", "output.mp4"],
                cancel_check=broken_cancel_check,
            )

        self.assertIn(call(self.process.pid, signal.SIGTERM), killpg.call_args_list)
        self.process.wait.assert_called()


@unittest.skipUnless(FFMPEG_HANDLER_AVAILABLE, "The FFmpeg handler is required")
class TestFFmpegCancellationPropagation(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.base_path = os.path.join(self.directory.name, "sample")
        self.video_path = self.base_path + ".mp4"
        self.subtitle_path = self.base_path + ".srt"
        with open(self.video_path, "wb") as video:
            video.write(b"video")
        with open(self.subtitle_path, "w", encoding="utf-8") as subtitle:
            subtitle.write("1\\n00:00:01,000 --> 00:00:02,000\\nText\\n")

    def tearDown(self):
        self.directory.cleanup()

    @staticmethod
    def _raise_cancelled(*_args, **_kwargs):
        raise RuntimeError("DOWNLOAD_CANCELLED")

    def test_run_with_cancellation_does_not_spawn_when_already_cancelled(self):
        with patch("core.ffmpeg_handler.subprocess.Popen") as popen:
            with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                run_with_cancellation(
                    ["/usr/bin/ffmpeg", "-version"],
                    cancel_check=lambda: True,
                )

        popen.assert_not_called()

    def test_subtitle_rename_does_not_swallow_cancellation(self):
        source_path = self.base_path + ".fr.vtt"
        with open(source_path, "w", encoding="utf-8") as source:
            source.write("WEBVTT\\n")

        with patch(
            "core.ffmpeg_handler.run_with_cancellation",
            side_effect=self._raise_cancelled,
        ):
            with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                _handle_subtitles_rename(
                    self.base_path,
                    self.base_path + ".srt",
                    "ffmpeg",
                    cancel_check=lambda: False,
                )

        self.assertTrue(os.path.isfile(source_path))
        self.assertFalse(os.path.exists(self.base_path + ".srt"))

    def test_audio_subtitle_conversion_does_not_swallow_cancellation(self):
        with patch(
            "core.ffmpeg_handler.get_media_duration_seconds",
            return_value=10.0,
        ), patch(
            "core.ffmpeg_handler.run_with_cancellation",
            side_effect=self._raise_cancelled,
        ):
            with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                _process_audio_subtitles(
                    None,
                    self.base_path,
                    self.base_path + ".mp3",
                    self.subtitle_path,
                    "vtt",
                    "ffmpeg",
                    cancel_check=lambda: False,
                )

        self.assertTrue(os.path.isfile(self.subtitle_path))
        self.assertFalse(os.path.exists(self.base_path + ".vtt"))

    def test_video_subtitle_embedding_does_not_swallow_cancellation(self):
        with patch(
            "core.ffmpeg_handler.get_media_duration_seconds",
            return_value=10.0,
        ), patch(
            "core.ffmpeg_handler.run_with_cancellation",
            side_effect=self._raise_cancelled,
        ):
            with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                _embed_subtitles_to_video(
                    None,
                    self.base_path,
                    self.video_path,
                    self.subtitle_path,
                    True,
                    False,
                    "srt",
                    "ffmpeg",
                    cancel_check=lambda: False,
                )

        self.assertTrue(os.path.isfile(self.video_path))
        self.assertTrue(os.path.isfile(self.subtitle_path))
        self.assertFalse(os.path.exists(self.video_path + ".temp.mp4"))

    def test_external_subtitle_conversion_does_not_swallow_cancellation(self):
        with patch(
            "core.ffmpeg_handler.run_with_cancellation",
            side_effect=self._raise_cancelled,
        ):
            with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                _convert_subtitle_files(
                    [self.subtitle_path],
                    "vtt",
                    "ffmpeg",
                    cancel_check=lambda: False,
                )

        self.assertTrue(os.path.isfile(self.subtitle_path))
        self.assertFalse(os.path.exists(self.base_path + ".vtt"))

    def test_selected_subtitle_embedding_does_not_swallow_cancellation(self):
        with patch(
            "core.ffmpeg_handler.get_media_duration_seconds",
            return_value=10.0,
        ), patch(
            "core.ffmpeg_handler.run_with_cancellation",
            side_effect=self._raise_cancelled,
        ):
            with self.assertRaisesRegex(RuntimeError, "DOWNLOAD_CANCELLED"):
                _embed_selected_subtitles(
                    None,
                    self.video_path,
                    [self.subtitle_path],
                    "ffmpeg",
                    cancel_check=lambda: False,
                )

        self.assertTrue(os.path.isfile(self.video_path))
        self.assertTrue(os.path.isfile(self.subtitle_path))
        self.assertFalse(os.path.exists(self.video_path + ".temp.mp4"))


    def test_cancellation_error_check_requires_exact_marker(self):
        self.assertTrue(_is_cancellation_error(RuntimeError("DOWNLOAD_CANCELLED")))
        self.assertTrue(_is_cancellation_error(RuntimeError("CANCELLED")))
        self.assertFalse(_is_cancellation_error(RuntimeError("This live event was cancelled")))
        self.assertTrue(
            _is_cancellation_error(
                RuntimeError("This live event was cancelled"),
                cancel_check=lambda: True,
            )
        )


if __name__ == "__main__":
    unittest.main()
