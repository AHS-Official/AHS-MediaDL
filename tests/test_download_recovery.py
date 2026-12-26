import unittest
from types import SimpleNamespace

from core.downloads.recovery import (
    get_persisted_pause_reason,
    is_valid_recovery_record,
    should_restore_manual_pause,
)


class TestDownloadRecoveryState(unittest.TestCase):
    def test_manual_pause_is_persisted(self):
        worker = SimpleNamespace(is_paused=True, pause_reason="manual")
        self.assertEqual(get_persisted_pause_reason(worker), "manual")

    def test_network_pause_is_not_persisted_as_manual(self):
        worker = SimpleNamespace(is_paused=True, pause_reason="network")
        self.assertIsNone(get_persisted_pause_reason(worker))

    def test_unpaused_worker_has_no_persisted_pause_reason(self):
        worker = SimpleNamespace(is_paused=False, pause_reason=None)
        self.assertIsNone(get_persisted_pause_reason(worker))

    def test_legacy_record_does_not_restore_manual_pause(self):
        self.assertFalse(should_restore_manual_pause({"url": "https://example.test"}))

    def test_manual_pause_record_is_restored(self):
        self.assertTrue(should_restore_manual_pause({"pause_reason": "manual"}))

    def test_invalid_record_does_not_restore_pause(self):
        self.assertFalse(should_restore_manual_pause(None))

    def test_validates_required_recovery_record_fields(self):
        self.assertTrue(
            is_valid_recovery_record(
                {
                    "url": "https://example.test/video",
                    "format_code": "best",
                    "save_path": "/tmp/video.mp4",
                }
            )
        )
        for invalid in (
            None,
            "not-a-dict",
            {"url": "https://example.test", "format_code": "best"},
            {"url": "", "format_code": "best", "save_path": "/tmp/video.mp4"},
            {"url": "https://example.test", "format_code": "  ", "save_path": "/tmp/v.mp4"},
        ):
            with self.subTest(invalid=invalid):
                self.assertFalse(is_valid_recovery_record(invalid))


if __name__ == "__main__":
    unittest.main()
