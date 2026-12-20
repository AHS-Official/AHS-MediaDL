import os
import signal
import subprocess
import unittest
from unittest.mock import Mock, patch

from services.yt_dlp_service import get_ytdlp_cli_args, run_ytdlp_json


class _SettingsStub:
    def get(self, _key, default=None):
        return default


class TestYtDlpRuntimeArguments(unittest.TestCase):
    def test_remote_ejs_download_is_opt_in_and_requires_deno(self):
        class RemoteSettings:
            def get(self, key, default=None):
                return {"yt_dlp_remote_ejs": True}.get(key, default)

        with patch(
            "services.yt_dlp_service.BinaryManager.get_binary_path",
            side_effect=lambda name: "/usr/bin/deno" if name == "deno" else None,
        ):
            args = get_ytdlp_cli_args(RemoteSettings())

        self.assertIn("--js-runtimes", args)
        self.assertIn("deno:/usr/bin/deno", args)
        remote_index = args.index("--remote-components")
        self.assertEqual(args[remote_index + 1], "ejs:npm")

    def test_remote_ejs_is_not_requested_when_deno_is_missing(self):
        class RemoteSettings:
            def get(self, key, default=None):
                return {"yt_dlp_remote_ejs": True}.get(key, default)

        with patch(
            "services.yt_dlp_service.BinaryManager.get_binary_path",
            return_value=None,
        ):
            args = get_ytdlp_cli_args(RemoteSettings())

        self.assertNotIn("--remote-components", args)


@unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
class TestYtDlpServiceProcessLifecycle(unittest.TestCase):
    def _run_service(self, process, cancel_check):
        with (
            patch(
                "services.yt_dlp_service.BinaryManager.get_binary_path",
                return_value="/fake/yt-dlp",
            ),
            patch(
                "services.yt_dlp_service.get_ytdlp_cli_args",
                return_value=[],
            ),
            patch(
                "services.yt_dlp_service.subprocess.Popen",
                return_value=process,
            ) as popen,
        ):
            with self.assertRaisesRegex(Exception, "CANCELLED"):
                run_ytdlp_json(
                    ["https://example.test/video"],
                    cancel_check=cancel_check,
                    settings=_SettingsStub(),
                )
        return popen

    def test_service_process_starts_in_a_new_session(self):
        process = Mock()
        process.pid = 12001
        process.communicate.return_value = ('{"id": "test"}', "")
        process.returncode = 0

        with (
            patch(
                "services.yt_dlp_service.BinaryManager.get_binary_path",
                return_value="/fake/yt-dlp",
            ),
            patch(
                "services.yt_dlp_service.get_ytdlp_cli_args",
                return_value=[],
            ),
            patch(
                "services.yt_dlp_service.subprocess.Popen",
                return_value=process,
            ) as popen,
        ):
            result = run_ytdlp_json(["https://example.test/video"], settings=_SettingsStub())

        self.assertEqual(result["id"], "test")
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    @patch("services.yt_dlp_service.os.killpg")
    def test_cancel_terminates_group_and_waits_for_process(self, killpg):
        process = Mock()
        process.pid = 12002
        process.communicate.return_value = ("", "")

        self._run_service(process, lambda: True)

        killpg.assert_called_once_with(12002, signal.SIGTERM)
        process.communicate.assert_called_once_with(timeout=1.0)

    @patch("services.yt_dlp_service.os.killpg")
    def test_cancel_escalates_to_sigkill_if_group_does_not_exit(self, killpg):
        process = Mock()
        process.pid = 12003
        process.communicate.side_effect = [
            subprocess.TimeoutExpired(cmd="yt-dlp", timeout=1.0),
            ("", ""),
        ]

        self._run_service(process, lambda: True)

        self.assertEqual(
            [call.args for call in killpg.call_args_list],
            [
                (12003, signal.SIGTERM),
                (12003, signal.SIGKILL),
            ],
        )
        self.assertEqual(process.communicate.call_count, 2)

    @patch("services.yt_dlp_service.os.killpg")
    def test_cancel_stops_group_even_if_original_process_already_exited(self, killpg):
        process = Mock()
        process.pid = 12004
        process.poll.return_value = 0
        process.communicate.return_value = ("", "")

        self._run_service(process, lambda: True)

        killpg.assert_called_once_with(12004, signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
