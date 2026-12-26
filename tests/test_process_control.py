"""Tests for shared cross-platform external process controls."""

import os
import signal
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from services import process_control


class TestProcessControl(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_popen_options_start_an_isolated_session(self):
        self.assertEqual(
            process_control.get_platform_popen_kwargs(),
            {"start_new_session": True},
        )

    @patch("services.process_control.os.killpg")
    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_suspend_and_resume_target_the_entire_process_group(self, killpg):
        process = Mock(pid=12345)

        process_control.suspend_process_tree(process)
        process_control.resume_process_tree(process)

        self.assertEqual(
            killpg.call_args_list,
            [
                call(12345, signal.SIGSTOP),
                call(12345, signal.SIGCONT),
            ],
        )

    @patch("services.process_control.os.killpg")
    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_termination_supports_graceful_and_forced_signals(self, killpg):
        process = Mock(pid=23456)

        process_control.terminate_process_tree(process)
        process_control.terminate_process_tree(process, force=True)

        self.assertEqual(
            killpg.call_args_list,
            [
                call(23456, signal.SIGTERM),
                call(23456, signal.SIGKILL),
            ],
        )

    @patch("services.process_control.os.killpg")
    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_process_group_existence_handles_missing_and_inaccessible_groups(self, killpg):
        self.assertTrue(process_control.process_group_exists(34567))
        killpg.side_effect = ProcessLookupError()
        self.assertFalse(process_control.process_group_exists(34567))
        killpg.side_effect = PermissionError()
        self.assertTrue(process_control.process_group_exists(34567))

    @patch("services.process_control.process_group_exists", return_value=False)
    def test_wait_for_process_group_exit_reaps_leader_and_detects_exit(self, group_exists):
        process = Mock(pid=45670)

        self.assertTrue(
            process_control.wait_for_process_group_exit(
                45670,
                timeout=1.0,
                process=process,
            )
        )

        process.poll.assert_called_once_with()
        group_exists.assert_called_once_with(45670)

    @patch("services.process_control.time.sleep")
    @patch("services.process_control.time.monotonic")
    @patch("services.process_control.process_group_exists", return_value=True)
    def test_wait_for_process_group_exit_stops_at_timeout(
        self, group_exists, monotonic, sleep
    ):
        clock = [0.0]
        monotonic.side_effect = lambda: clock[0]
        sleep.side_effect = lambda duration: clock.__setitem__(
            0, clock[0] + duration
        )
        process = Mock(pid=45671)

        self.assertFalse(
            process_control.wait_for_process_group_exit(
                45671,
                timeout=0.1,
                process=process,
            )
        )

        self.assertGreater(sleep.call_count, 0)
        self.assertGreater(process.poll.call_count, 0)
        self.assertGreater(group_exists.call_count, 0)

    def test_windows_popen_options_hide_the_console_window(self):
        startupinfo = SimpleNamespace(dwFlags=0, wShowWindow=0)
        with (
            patch("services.process_control.os.name", "nt"),
            patch.object(subprocess, "STARTUPINFO", return_value=startupinfo, create=True),
            patch.object(subprocess, "STARTF_USESHOWWINDOW", 1, create=True),
            patch.object(subprocess, "SW_HIDE", 0, create=True),
            patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
        ):
            options = process_control.get_platform_popen_kwargs()

        self.assertIs(options["startupinfo"], startupinfo)
        self.assertEqual(startupinfo.dwFlags, 1)
        self.assertEqual(options["creationflags"], 0x08000000)

    def test_windows_termination_uses_taskkill_for_the_process_tree(self):
        process = Mock(pid=45678)
        with (
            patch("services.process_control.os.name", "nt"),
            patch("services.process_control.subprocess.run") as run,
            patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
        ):
            process_control.terminate_process_tree(process, timeout=3)

        run.assert_called_once_with(
            ["taskkill", "/F", "/T", "/PID", "45678"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            check=False,
            timeout=3,
        )

    def test_windows_suspend_and_resume_close_native_handles(self):
        process = Mock(pid=56789)
        kernel32 = Mock()
        kernel32.OpenProcess.return_value = 789
        ntdll = SimpleNamespace(
            NtSuspendProcess=Mock(),
            NtResumeProcess=Mock(),
        )
        windll = SimpleNamespace(kernel32=kernel32, ntdll=ntdll)

        with (
            patch("services.process_control.os.name", "nt"),
            patch.object(process_control.ctypes, "windll", windll, create=True),
        ):
            process_control.suspend_process_tree(process)
            process_control.resume_process_tree(process)

        ntdll.NtSuspendProcess.assert_called_once_with(789)
        ntdll.NtResumeProcess.assert_called_once_with(789)
        self.assertEqual(kernel32.CloseHandle.call_args_list, [call(789), call(789)])


if __name__ == "__main__":
    unittest.main()
