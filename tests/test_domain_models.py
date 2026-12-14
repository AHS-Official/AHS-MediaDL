"""Domain-model and status-transition tests for Phase 2."""

import unittest

from ahs_mediadl.core.models import DownloadStatus, DownloadTask
from ahs_mediadl.core.state_machine import (
    InvalidTransitionError,
    allowed_transitions,
    can_transition,
    transition,
)


class DownloadTaskTests(unittest.TestCase):
    def test_legacy_dictionary_round_trip_preserves_fields(self):
        legacy = {
            "id": "task-1",
            "url": "https://example.invalid/video",
            "title": "Example",
            "format_label": "1080p",
            "format_str": "bestvideo+bestaudio/best",
            "convert_mp3": False,
            "subtitles": ["ar"],
            "download_dir": "/tmp/downloads",
            "status": "queued",
            "progress": 0.25,
            "speed_text": "2 MB/s",
            "error": "",
            "filepath": "",
            "created_at": 123.0,
            "finished_at": 0.0,
            "cancel_requested": False,
            "future_metadata": {"origin": "test"},
        }

        task = DownloadTask.from_dict(legacy)
        self.assertIs(task.status, DownloadStatus.QUEUED)
        self.assertEqual(task.to_dict(), legacy)

    def test_new_task_has_stable_defaults(self):
        task = DownloadTask(url="https://example.invalid/video")
        self.assertTrue(task.id)
        self.assertIs(task.status, DownloadStatus.QUEUED)
        self.assertEqual(task.progress, 0.0)
        self.assertEqual(task.subtitles, [])

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            DownloadTask.from_dict({"status": "not-a-real-state"})


class DownloadStateMachineTests(unittest.TestCase):
    def test_normal_download_lifecycle(self):
        self.assertEqual(transition("queued", "downloading"), DownloadStatus.DOWNLOADING)
        self.assertEqual(transition("downloading", "processing"), DownloadStatus.PROCESSING)
        self.assertEqual(transition("processing", "completed"), DownloadStatus.COMPLETED)

    def test_failed_task_can_be_retried(self):
        self.assertTrue(can_transition(DownloadStatus.FAILED, DownloadStatus.QUEUED))
        self.assertEqual(transition("failed", "queued"), DownloadStatus.QUEUED)

    def test_queued_task_can_be_paused_before_it_starts(self):
        self.assertTrue(can_transition(DownloadStatus.QUEUED, DownloadStatus.PAUSED))
        self.assertEqual(transition("queued", "paused"), DownloadStatus.PAUSED)

    def test_completed_task_is_terminal(self):
        self.assertEqual(allowed_transitions("completed"), frozenset())
        with self.assertRaises(InvalidTransitionError):
            transition("completed", "queued")

    def test_same_state_transition_is_idempotent(self):
        self.assertEqual(transition("queued", "queued"), DownloadStatus.QUEUED)


if __name__ == "__main__":
    unittest.main()
