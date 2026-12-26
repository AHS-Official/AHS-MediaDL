"""Lifecycle and process tests for DownloadWorker."""

import io
import os
import threading
import unittest
from unittest.mock import MagicMock, Mock, patch

from utils.locales import tr

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from core.downloads.state import DownloadState
    from gui.workers.download_worker import DownloadWorker

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


class _SettingsStub:
    def get(self, _key, default=None):
        return default


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for DownloadWorker lifecycle tests")
class TestDownloadWorkerLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.worker = DownloadWorker(
            "https://example.test/video",
            "best",
            "/tmp/ahs-download-worker-lifecycle.mp4",
            settings=_SettingsStub(),
        )

    def test_pause_and_resume_restore_the_previous_download_state(self):
        states = []
        self.worker.download_state_changed.connect(states.append)
        self.worker.set_download_state(DownloadState.DOWNLOADING)

        self.worker.pause("manual")

        self.assertEqual(self.worker.download_state, DownloadState.PAUSED)
        self.assertFalse(self.worker.resume(expected_reason="network"))
        self.assertTrue(self.worker.is_paused)
        self.assertTrue(self.worker.resume(expected_reason="manual"))
        self.assertEqual(self.worker.download_state, DownloadState.DOWNLOADING)
        self.assertEqual(states, ["downloading", "paused", "downloading"])

    def test_cancel_is_terminal_and_prevents_later_pause_or_resume(self):
        states = []
        self.worker.download_state_changed.connect(states.append)
        self.worker.set_download_state(DownloadState.DOWNLOADING)
        self.worker._kill_proc = Mock()

        self.worker.cancel()
        self.worker.pause("manual")

        self.assertFalse(self.worker.resume())
        self.assertTrue(self.worker.is_cancelled)
        self.assertEqual(self.worker.download_state, DownloadState.CANCELLED)
        self.assertEqual(states, ["downloading", "cancelled"])
        self.worker._kill_proc.assert_called_once_with()

    def test_unsupported_download_state_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported download state"):
            self.worker.set_download_state("not-a-real-state")

    def test_playlist_subtitle_inspection_passes_cancel_check_and_stops_worker(self):
        self.worker.is_playlist_sub = True
        self.worker.download_options = {
            "playlist_subtitle_policy": {"enabled": True},
        }
        self.worker._cleanup_after_cancellation = Mock()
        execute_download = Mock()
        self.worker._execute_download = execute_download

        def cancel_during_inspection(*_args, cancel_check=None, **_kwargs):
            self.assertIsNotNone(cancel_check)
            self.assertFalse(cancel_check())
            self.worker.is_cancelled = True
            self.assertTrue(cancel_check())
            raise Exception("CANCELLED")

        with patch(
            "gui.workers.download_worker.run_ytdlp_json",
            side_effect=cancel_during_inspection,
        ) as run_json:
            self.worker.run()

        self.assertTrue(callable(run_json.call_args.kwargs["cancel_check"]))
        execute_download.assert_not_called()
        self.worker._cleanup_after_cancellation.assert_called_once_with()
        self.assertEqual(self.worker.download_state, DownloadState.CANCELLED)

    def test_legacy_playlist_subtitle_inspection_propagates_cancellation(self):
        self.worker.is_playlist_sub = True
        self.worker._cleanup_after_cancellation = Mock()

        def cancel_during_inspection(*_args, cancel_check=None, **_kwargs):
            self.worker.is_cancelled = True
            self.assertTrue(cancel_check())
            raise Exception("CANCELLED")

        with patch(
            "gui.workers.download_worker.run_ytdlp_json",
            side_effect=cancel_during_inspection,
        ):
            with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
                self.worker._resolve_subtitles("Example")

    def test_thumbnail_metadata_lookup_propagates_cancellation(self):
        self.worker.needs_thumbnail = True
        self.worker.thumbnail_url = None

        def cancel_metadata_lookup(*_args, cancel_check=None, **_kwargs):
            self.worker.is_cancelled = True
            self.assertTrue(cancel_check())
            raise Exception("CANCELLED")

        with patch(
            "gui.workers.download_worker.run_ytdlp_json",
            side_effect=cancel_metadata_lookup,
        ) as run_json, patch(
            "gui.workers.download_worker.urllib.request.urlopen"
        ) as urlopen:
            with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
                self.worker._load_thumbnail_if_needed()

        self.assertTrue(callable(run_json.call_args.kwargs["cancel_check"]))
        urlopen.assert_not_called()

    def test_playlist_metadata_is_reused_for_thumbnail_lookup(self):
        self.worker.is_playlist_sub = True
        self.worker.download_options = {
            "playlist_subtitle_policy": {"enabled": True},
        }
        self.worker.needs_thumbnail = True
        info = {
            "thumbnail": "https://example.test/thumbnail.jpg",
            "subtitles": {"en": [{"ext": "srt"}]},
        }
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = [b"image-data", b""]

        with patch(
            "gui.workers.download_worker.run_ytdlp_json",
            return_value=info,
        ) as run_json, patch(
            "gui.workers.download_worker.urllib.request.urlopen",
            return_value=response,
        ) as urlopen:
            catalog = self.worker._inspect_subtitle_catalog()
            self.worker._load_thumbnail_if_needed()

        self.assertIn("en", catalog)
        run_json.assert_called_once()
        urlopen.assert_called_once()

    def test_queued_metadata_is_reused_by_subtitle_inspection(self):
        self.worker.download_options = {
            "resolve_metadata_in_queue": True,
            "playlist_subtitle_policy": {"enabled": True},
        }
        info = {
            "title": "Queued video",
            "duration": 125,
            "subtitles": {"en": [{"ext": "srt"}]},
        }

        with patch(
            "gui.workers.download_worker.run_ytdlp_json",
            return_value=info,
        ) as run_json:
            self.worker._resolve_queued_metadata()
            catalog = self.worker._inspect_subtitle_catalog()

        self.assertIn("en", catalog)
        run_json.assert_called_once()

    def test_thumbnail_response_read_stops_before_emitting_after_cancellation(self):
        self.worker.needs_thumbnail = True
        self.worker.thumbnail_url = "https://example.test/thumbnail.jpg"
        response = MagicMock()
        response.__enter__.return_value = response
        emitted_images = []
        self.worker.thumb_loaded_signal.connect(emitted_images.append)

        def cancel_after_chunk(_size):
            self.worker.is_cancelled = True
            return b"image-data"

        response.read.side_effect = cancel_after_chunk
        with patch(
            "gui.workers.download_worker.urllib.request.urlopen",
            return_value=response,
        ):
            with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
                self.worker._load_thumbnail_if_needed()

        self.assertEqual(emitted_images, [])

    @patch("gui.workers.download_worker.BinaryManager.get_binary_path", return_value="/fake/yt-dlp")
    @patch("gui.workers.download_worker.subprocess.Popen")
    def test_process_streams_progress_and_uses_an_isolated_posix_session(self, popen, _get_binary):
        process = Mock()
        process.stdout = io.StringIO(
            "download-progress:50%|1MiB/s|00:10|500B|1kB|downloading|video.mp4\n"
        )
        process.wait.return_value = 0
        popen.return_value = process
        self.worker._kill_proc = Mock()
        self.worker._parse_progress_line = Mock()

        self.worker._run_download_process(["--newline"])

        self.worker._parse_progress_line.assert_called_once_with(
            "download-progress:50%|1MiB/s|00:10|500B|1kB|downloading|video.mp4"
        )
        process.wait.assert_called_once_with()
        self.worker._kill_proc.assert_called_once_with()
        self.assertIsNone(self.worker.proc)
        self.assertTrue(process.stdout.closed)
        if os.name == "posix":
            self.assertTrue(popen.call_args.kwargs["start_new_session"])

    @patch("gui.workers.download_worker.BinaryManager.get_binary_path", return_value="/fake/yt-dlp")
    @patch("gui.workers.download_worker.subprocess.Popen")
    def test_nonzero_process_exit_preserves_yt_dlp_error_output(self, popen, _get_binary):
        process = Mock()
        process.stdout = io.StringIO("ERROR: requested format is unavailable\n")
        process.wait.return_value = 7
        popen.return_value = process
        self.worker._kill_proc = Mock()

        with self.assertRaisesRegex(Exception, "requested format is unavailable"):
            self.worker._run_download_process([])

    def test_process_exit_with_open_stdout_pipe_triggers_tree_cleanup(self):
        class BlockingStdout:
            def __init__(self):
                self.release = threading.Event()
                self.closed = False

            def readline(self):
                self.release.wait(timeout=5)
                return ""

            def close(self):
                self.closed = True
                self.release.set()

        process = Mock()
        process.pid = 54321
        process.stdout = BlockingStdout()
        process.poll.return_value = 0
        process.wait.return_value = 0
        self.worker._kill_proc = Mock()

        with (
            patch("gui.workers.download_worker.BinaryManager.get_binary_path", return_value="/fake/yt-dlp"),
            patch("gui.workers.download_worker.subprocess.Popen", return_value=process),
        ):
            with self.assertRaisesRegex(RuntimeError, "output stream did not close"):
                self.worker._run_download_process([])

        self.worker._kill_proc.assert_called_once_with()
        self.assertTrue(process.stdout.closed)
        self.assertIsNone(self.worker.proc)

    @patch("gui.workers.download_worker.BinaryManager.get_binary_path", return_value=None)
    @patch("gui.workers.download_worker.subprocess.Popen")
    def test_missing_yt_dlp_binary_fails_before_starting_a_process(self, popen, _get_binary):
        with self.assertRaisesRegex(Exception, "yt-dlp"):
            self.worker._run_download_process([])
        popen.assert_not_called()

    @patch("gui.workers.download_worker.BinaryManager.get_binary_path", return_value="/fake/yt-dlp")
    @patch("gui.workers.download_worker.subprocess.Popen")
    def test_pre_cancelled_worker_stops_the_process_before_reading_output(self, popen, _get_binary):
        process = Mock()
        process.stdout = io.StringIO("")
        popen.return_value = process
        self.worker.is_cancelled = True
        self.worker._kill_proc = Mock()

        with self.assertRaisesRegex(Exception, "DOWNLOAD_CANCELLED"):
            self.worker._run_download_process([])

        self.worker._kill_proc.assert_called_once_with()
        process.wait.assert_not_called()

    @patch("services.yt_dlp_service.time.sleep")
    def test_network_failure_retries_and_finalizes_after_recovery(self, sleep):
        run_process = Mock(side_effect=[Exception("connection reset"), None])
        self.worker._run_download_process = run_process
        self.worker._finalize_download = Mock()

        self.worker._execute_download([], "Video")

        self.assertEqual(run_process.call_count, 2)
        self.worker._finalize_download.assert_called_once_with()
        self.assertEqual(self.worker.download_state, DownloadState.RETRYING)
        self.assertEqual(sleep.call_count, 30)

    def test_retryable_http_status_errors_are_retried(self):
        for status in (408, 425, 429, 500, 503, 520):
            with self.subTest(status=status):
                worker = DownloadWorker(
                    "https://example.test/video",
                    "best",
                    "/tmp/ahs-download-http-retry.mp4",
                    settings=_SettingsStub(),
                )
                worker._run_download_process = Mock(
                    side_effect=[
                        Exception(f"HTTP Error {status}: temporary server response"),
                        None,
                    ]
                )
                worker._finalize_download = Mock()

                with patch("services.yt_dlp_service.time.sleep") as sleep:
                    worker._execute_download([], "Video")

                self.assertEqual(worker._run_download_process.call_count, 2)
                worker._finalize_download.assert_called_once_with()
                expected_waits = 50 if status == 429 else 30
                self.assertEqual(sleep.call_count, expected_waits)

    @patch("services.yt_dlp_service.time.sleep")
    def test_permanent_http_403_error_is_not_retried(self, sleep):
        self.worker._run_download_process = Mock(
            side_effect=Exception("ERROR: HTTP Error 403: Forbidden")
        )
        self.worker._handle_download_error = Mock()

        self.worker._execute_download([], "Video")

        self.worker._run_download_process.assert_called_once_with([])
        self.worker._handle_download_error.assert_called_once()
        sleep.assert_not_called()

    @patch("services.yt_dlp_service.time.sleep")
    def test_exhausted_http_429_is_reported_as_a_connection_error(self, sleep):
        statuses = []
        self.worker.status_signal.connect(statuses.append)
        self.worker._run_download_process = Mock(
            side_effect=Exception("ERROR: HTTP Error 429: Too Many Requests")
        )

        self.worker._execute_download([], "Video")

        self.assertEqual(self.worker._run_download_process.call_count, 3)
        self.assertEqual(sleep.call_count, 150)
        self.assertTrue(self.worker.is_connection_error)
        self.assertEqual(self.worker.download_state, DownloadState.FAILED)
        self.assertEqual(statuses[-1], tr("status_error_conn"))

    @patch("services.yt_dlp_service.time.sleep")
    def test_safe_format_fallback_uses_transient_network_retries(self, sleep):
        self.worker._run_download_process = Mock(
            side_effect=[
                Exception("ERROR: requested format is not available"),
                Exception("ERROR: HTTP Error 503: Service Unavailable"),
                None,
            ]
        )
        self.worker._build_cli_args = Mock(return_value=["--format", "fallback"])
        self.worker._finalize_download = Mock()

        self.worker._execute_download(["--format", "original"], "Video")

        self.assertEqual(self.worker._run_download_process.call_count, 3)
        self.worker._build_cli_args.assert_called_once()
        self.worker._finalize_download.assert_called_once_with()
        self.assertEqual(sleep.call_count, 30)

    @patch("services.yt_dlp_service.time.sleep")
    def test_subtitle_fallback_uses_transient_network_retries(self, sleep):
        self.worker.sub_lang = "en"
        self.worker._run_download_process = Mock(
            side_effect=[
                Exception("subtitle download failed"),
                Exception("ERROR: HTTP Error 503: Service Unavailable"),
                None,
            ]
        )
        self.worker._build_cli_args = Mock(return_value=["--skip-subs"])
        self.worker._finalize_download = Mock()

        self.worker._execute_download(["--write-subs"], "Video")

        self.assertIsNone(self.worker.sub_lang)
        self.assertEqual(self.worker._run_download_process.call_count, 3)
        self.worker._build_cli_args.assert_called_once_with(
            "/tmp/ahs-download-worker-lifecycle", skip_subs=True
        )
        self.worker._finalize_download.assert_called_once_with()
        self.assertEqual(sleep.call_count, 30)

    @patch("services.yt_dlp_service.time.sleep")
    def test_non_network_failure_is_not_retried(self, sleep):
        self.worker._run_download_process = Mock(side_effect=Exception("invalid media URL"))
        self.worker._handle_download_error = Mock()

        self.worker._execute_download([], "Video")

        self.worker._run_download_process.assert_called_once_with([])
        self.worker._handle_download_error.assert_called_once()
        sleep.assert_not_called()

    @patch("services.yt_dlp_service.time.sleep")
    def test_network_failure_stops_after_the_configured_retry_limit(self, sleep):
        self.worker._run_download_process = Mock(side_effect=Exception("connection reset"))
        self.worker._handle_download_error = Mock()

        self.worker._execute_download([], "Video")

        self.assertEqual(self.worker._run_download_process.call_count, 3)
        self.worker._handle_download_error.assert_called_once()
        self.assertEqual(sleep.call_count, 60)

    @patch("services.yt_dlp_service.time.sleep")
    def test_cancellation_during_network_retry_does_not_start_another_attempt(self, sleep):
        run_process = Mock(side_effect=Exception("connection reset"))
        self.worker._run_download_process = run_process
        self.worker._finalize_download = Mock()
        self.worker._cleanup_after_cancellation = Mock()

        def cancel_during_wait(_duration):
            self.worker.is_cancelled = True

        sleep.side_effect = cancel_during_wait
        self.worker._execute_download([], "Video")

        run_process.assert_called_once_with([])
        self.worker._finalize_download.assert_not_called()
        self.worker._cleanup_after_cancellation.assert_called_once_with()
        self.assertEqual(self.worker.download_state, DownloadState.CANCELLED)

    def test_subtitle_failure_retries_without_subtitles(self):
        self.worker.sub_lang = "en"
        self.worker._build_cli_args = Mock(return_value=["--skip-subs"])
        self.worker._run_download_process = Mock(
            side_effect=[Exception("subtitle download failed"), None]
        )
        self.worker._finalize_download = Mock()

        self.worker._execute_download(["--write-subs"], "Video")

        self.assertIsNone(self.worker.sub_lang)
        self.assertEqual(self.worker.subtitle_status, "failed")
        self.worker._build_cli_args.assert_called_once_with(
            "/tmp/ahs-download-worker-lifecycle", skip_subs=True
        )
        self.assertEqual(self.worker._run_download_process.call_count, 2)
        self.worker._finalize_download.assert_called_once_with()

    def test_finalization_emits_the_processed_path_and_completion_state(self):
        completed_paths = []
        self.worker.finished_signal.connect(completed_paths.append)

        with patch(
            "gui.workers.download_worker.process_download_post_processing",
            return_value="/tmp/final-video.mp4",
        ) as post_process:
            self.worker._finalize_download()

        post_process.assert_called_once()
        self.assertEqual(self.worker.save_path, "/tmp/final-video.mp4")
        self.assertEqual(completed_paths, ["/tmp/final-video.mp4"])
        self.assertEqual(self.worker.download_state, DownloadState.COMPLETED)

    def test_finalization_is_skipped_after_cancellation(self):
        self.worker.is_cancelled = True
        with patch("gui.workers.download_worker.process_download_post_processing") as post_process:
            self.worker._finalize_download()
        post_process.assert_not_called()

    def test_existing_file_does_not_turn_an_unrelated_error_into_completion(self):
        with patch("gui.workers.download_worker.os.path.isfile", return_value=True), patch(
            "gui.workers.download_worker.os.path.getsize", return_value=1024
        ):
            self.worker._handle_download_error(
                "FFmpeg remux failed",
                "FFmpeg remux failed while converting the output",
            )

        self.assertEqual(self.worker.download_state, DownloadState.FAILED)

    def test_ffmpeg_processing_error_is_not_reported_as_missing_tool(self):
        statuses = []
        self.worker.status_signal.connect(statuses.append)

        self.worker._handle_download_error(
            "FFmpeg remux failed",
            "FFmpeg remux failed while converting the output",
        )

        self.assertEqual(
            statuses,
            [tr("status_error_prefix") + "FFmpeg remux failed while converting the output"],
        )
        self.assertEqual(self.worker.download_state, DownloadState.FAILED)

    def test_missing_ffmpeg_error_uses_missing_tool_status(self):
        statuses = []
        self.worker.status_signal.connect(statuses.append)
        missing_message = tr("error_ffmpeg_missing")

        self.worker._handle_download_error(missing_message, missing_message)

        self.assertEqual(statuses, [tr("status_ffmpeg_missing")])
        self.assertEqual(self.worker.download_state, DownloadState.FAILED)

    def test_thumbnail_error_can_warn_without_losing_valid_download(self):
        with (
            patch("gui.workers.download_worker.os.path.isfile", return_value=True),
            patch("gui.workers.download_worker.os.path.getsize", return_value=1024),
            patch("gui.workers.download_worker.validate_media_output"),
        ):
            self.worker._handle_download_error(
                "Thumbnail embedding failed",
                "Unable to embed thumbnail in the media file",
            )

        self.assertEqual(self.worker.download_state, DownloadState.COMPLETED)

    def test_invalid_output_is_not_completed_after_thumbnail_error(self):
        with (
            patch("gui.workers.download_worker.os.path.isfile", return_value=True),
            patch("gui.workers.download_worker.os.path.getsize", return_value=1024),
            patch(
                "gui.workers.download_worker.validate_media_output",
                side_effect=RuntimeError("invalid media container"),
            ),
        ):
            self.worker._handle_download_error(
                "Thumbnail embedding failed",
                "Unable to embed thumbnail in the media file",
            )

        self.assertEqual(self.worker.download_state, DownloadState.FAILED)
        self.assertEqual(self.worker.error_message, "invalid media container")

    @patch("gui.workers.download_command_builder.get_ffmpeg_path", return_value="/usr/bin/ffmpeg")
    @patch("gui.workers.download_command_builder.get_ytdlp_cli_args", return_value=[])
    def test_legacy_manual_subtitle_mode_does_not_request_automatic_captions(
        self, _get_args, _get_ffmpeg
    ):
        self.worker.sub_lang = "fr"
        self.worker.subtitle_kind = "manual"

        args = self.worker._build_cli_args("/tmp/ahs-manual-subtitle-test")

        self.assertIn("--write-sub", args)
        self.assertNotIn("--write-auto-sub", args)

    @patch("gui.workers.download_command_builder.get_ffmpeg_path", return_value="/usr/bin/ffmpeg")
    @patch("gui.workers.download_command_builder.get_ytdlp_cli_args", return_value=[])
    def test_legacy_automatic_subtitle_mode_does_not_request_manual_captions(
        self, _get_args, _get_ffmpeg
    ):
        self.worker.sub_lang = "ar-orig"
        self.worker.subtitle_kind = "auto"

        args = self.worker._build_cli_args("/tmp/ahs-auto-subtitle-test")

        self.assertIn("--write-auto-sub", args)
        self.assertNotIn("--write-sub", args)


if __name__ == "__main__":
    unittest.main()
