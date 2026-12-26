import os
import signal
import subprocess
import unittest
from unittest.mock import Mock, patch

from services.yt_dlp_service import (
    get_ytdlp_cli_args,
    get_ytdlp_http_status,
    get_ytdlp_retry_delay,
    is_retryable_ytdlp_error,
    run_ytdlp_json,
    run_ytdlp_with_retries,
)


class _SettingsStub:
    def get(self, _key, default=None):
        return default


class TestYtDlpRetryPolicy(unittest.TestCase):
    def test_http_status_classification_only_retries_transient_statuses(self):
        for status in (408, 425, 429, 500, 503, 599):
            with self.subTest(status=status):
                error = f"ERROR: HTTP Error {status}: response"
                self.assertEqual(get_ytdlp_http_status(error), status)
                self.assertTrue(is_retryable_ytdlp_error(error))

        for status in (400, 401, 403, 404):
            with self.subTest(status=status):
                error = f"ERROR: HTTP Error {status}: response"
                self.assertFalse(is_retryable_ytdlp_error(error))

        self.assertFalse(
            is_retryable_ytdlp_error(
                "urllib.error.HTTPError: HTTP Error 403: Forbidden"
            )
        )

    def test_rate_limit_backoff_is_bounded_and_progressive(self):
        error = "HTTP Error 429: Too Many Requests"
        self.assertEqual(get_ytdlp_retry_delay(error, 1), 5.0)
        self.assertEqual(get_ytdlp_retry_delay(error, 2), 10.0)
        self.assertEqual(get_ytdlp_retry_delay(error, 3), 10.0)
        self.assertEqual(get_ytdlp_retry_delay("connection reset", 1), 3.0)

    def test_transient_operation_retries_then_returns_success(self):
        operation = Mock(
            side_effect=[
                RuntimeError("HTTP Error 503: Service Unavailable"),
                {"id": "recovered"},
            ]
        )

        with patch("services.yt_dlp_service.time.sleep") as sleep:
            result = run_ytdlp_with_retries(operation)

        self.assertEqual(result, {"id": "recovered"})
        self.assertEqual(operation.call_count, 2)
        self.assertEqual(sleep.call_count, 30)

    def test_permanent_http_error_is_not_retried(self):
        operation = Mock(side_effect=RuntimeError("HTTP Error 403: Forbidden"))

        with patch("services.yt_dlp_service.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "403"):
                run_ytdlp_with_retries(operation)

        operation.assert_called_once_with()
        sleep.assert_not_called()

    def test_cancellation_during_backoff_prevents_another_attempt(self):
        state = {"cancelled": False}
        operation = Mock(side_effect=RuntimeError("HTTP Error 503: Service Unavailable"))

        def cancel_after_first_wait(_duration):
            state["cancelled"] = True

        with (
            patch(
                "services.yt_dlp_service.time.sleep",
                side_effect=cancel_after_first_wait,
            ) as sleep,
            self.assertRaisesRegex(Exception, "CANCELLED"),
        ):
            run_ytdlp_with_retries(operation, cancel_check=lambda: state["cancelled"])

        operation.assert_called_once_with()
        sleep.assert_called_once()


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

    @patch("services.process_control.os.killpg")
    def test_cancel_terminates_group_and_waits_for_process(self, killpg):
        process = Mock()
        process.pid = 12002
        process.communicate.return_value = ("", "")

        self._run_service(process, lambda: True)

        killpg.assert_called_once_with(12002, signal.SIGTERM)
        process.communicate.assert_called_once_with(timeout=1.0)

    @patch("services.process_control.os.killpg")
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

    @patch("services.process_control.os.killpg")
    def test_cancel_stops_group_even_if_original_process_already_exited(self, killpg):
        process = Mock()
        process.pid = 12004
        process.poll.return_value = 0
        process.communicate.return_value = ("", "")

        self._run_service(process, lambda: True)

        killpg.assert_called_once_with(12004, signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
