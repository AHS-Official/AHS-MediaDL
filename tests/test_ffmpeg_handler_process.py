import io
import os
import signal
import threading
import unittest
from unittest.mock import Mock, call, patch

try:
    from core.ffmpeg_handler import (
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

    @patch("core.ffmpeg_handler.os.killpg")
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

    @patch("core.ffmpeg_handler.time.sleep")
    @patch("core.ffmpeg_handler.time.monotonic")
    @patch("core.ffmpeg_handler.os.killpg")
    def test_termination_escalates_to_sigkill_when_group_survives(
        self, killpg, monotonic, sleep
    ):
        clock = [0.0]
        monotonic.side_effect = lambda: clock[0]
        sleep.side_effect = lambda duration: clock.__setitem__(0, clock[0] + duration + 1.0)
        killpg.return_value = None  # The group remains present until SIGKILL.

        _terminate_process_tree(self.process)

        self.assertIn(
            call(self.process.pid, signal.SIGTERM), killpg.call_args_list
        )
        self.assertIn(
            call(self.process.pid, signal.SIGKILL), killpg.call_args_list
        )

    @patch("core.ffmpeg_handler.os.killpg")
    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_cancel_request_cleans_up_the_process_group(
        self, popen, killpg
    ):
        popen.return_value = self.process
        killpg.side_effect = [None, ProcessLookupError()]

        with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
            run_with_cancellation(
                ["/usr/bin/ffmpeg", "-i", "input.mp4", "output.mp4"],
                cancel_check=lambda: True,
            )

        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertIn(
            call(self.process.pid, signal.SIGTERM), killpg.call_args_list
        )
        self.process.wait.assert_called()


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

    @patch("core.ffmpeg_handler.os.killpg")
    @patch("core.ffmpeg_handler.subprocess.Popen")
    def test_unexpected_callback_error_still_cleans_up_process(
        self, popen, killpg
    ):
        popen.return_value = self.process
        killpg.side_effect = [None, ProcessLookupError()]

        def broken_cancel_check():
            raise RuntimeError("cancel callback failed")

        with self.assertRaisesRegex(RuntimeError, "cancel callback failed"):
            run_with_cancellation(
                ["/usr/bin/ffmpeg", "-i", "input.mp4", "output.mp4"],
                cancel_check=broken_cancel_check,
            )

        self.assertIn(
            call(self.process.pid, signal.SIGTERM), killpg.call_args_list
        )
        self.process.wait.assert_called()


if __name__ == "__main__":
    unittest.main()
