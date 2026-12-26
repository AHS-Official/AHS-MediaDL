import io
import os
import signal
import unittest
from unittest.mock import Mock, call, patch

try:
    from PySide6.QtWidgets import QApplication

    from gui.workers.download_worker import DownloadWorker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class _SettingsStub:
    def get(self, _key, default=None):
        return default


@unittest.skipUnless(
    PYSIDE6_AVAILABLE and os.name == "posix",
    "PySide6 and POSIX process groups are required",
)
class TestDownloadWorkerProcessGroup(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.worker = DownloadWorker(
            "https://example.test/video",
            "best",
            "/tmp/ahs-process-group-test.mp4",
            settings=_SettingsStub(),
        )

    @patch("gui.workers.download_worker.BinaryManager.get_binary_path", return_value="/fake/yt-dlp")
    @patch("gui.workers.download_worker.subprocess.Popen")
    def test_download_process_starts_in_a_new_session(self, popen, _get_binary):
        process = Mock()
        process.pid = 12345
        process.stdout = io.StringIO("")
        process.wait.return_value = 0
        popen.return_value = process
        kill_process_group = Mock()
        self.worker._kill_proc = kill_process_group

        self.worker._run_download_process([])

        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        kill_process_group.assert_called_once_with()

    @patch("gui.workers.download_worker.os.killpg")
    def test_cancel_signals_group_even_if_group_leader_already_exited(self, killpg):
        self.worker.proc = Mock()
        self.worker.proc.pid = 24680
        self.worker.proc.poll.return_value = 0

        def signal_group(_pid, sig):
            if sig == 0:
                raise ProcessLookupError()

        killpg.side_effect = signal_group

        self.worker._kill_proc()

        self.assertEqual(
            [call.args for call in killpg.call_args_list],
            [
                (24680, signal.SIGTERM),
                (24680, signal.SIGCONT),
                (24680, 0),
            ],
        )

    @patch("gui.workers.download_worker.time.sleep")
    @patch("gui.workers.download_worker.time.monotonic")
    @patch("gui.workers.download_worker.os.killpg")
    def test_cancel_escalates_to_sigkill_when_group_does_not_exit(self, killpg, monotonic, sleep):
        clock = [0.0]
        monotonic.side_effect = lambda: clock[0]
        sleep.side_effect = lambda duration: clock.__setitem__(0, clock[0] + duration)
        killpg.return_value = None  # The process group remains present.

        self.worker.proc = Mock()
        self.worker.proc.pid = 13579
        self.worker.proc.poll.return_value = 0

        self.worker._kill_proc()

        self.assertIn(call(13579, signal.SIGTERM), killpg.call_args_list)
        self.assertIn(call(13579, signal.SIGKILL), killpg.call_args_list)

    @patch("gui.workers.download_worker.os.killpg")
    def test_pause_and_resume_group_if_original_leader_exited(self, killpg):
        self.worker.proc = Mock()
        self.worker.proc.pid = 11224
        self.worker.proc.poll.return_value = 0

        self.worker._suspend_proc()
        self.worker._resume_proc()

        self.assertEqual(
            [call.args for call in killpg.call_args_list],
            [
                (11224, signal.SIGSTOP),
                (11224, signal.SIGCONT),
            ],
        )

    @patch("gui.workers.download_worker.os.killpg")
    def test_pause_and_resume_signal_the_whole_process_group(self, killpg):
        self.worker.proc = Mock()
        self.worker.proc.pid = 11223
        self.worker.proc.poll.return_value = None

        self.worker._suspend_proc()
        self.worker._resume_proc()

        self.assertEqual(
            [call.args for call in killpg.call_args_list],
            [
                (11223, signal.SIGSTOP),
                (11223, signal.SIGCONT),
            ],
        )


if __name__ == "__main__":
    unittest.main()
