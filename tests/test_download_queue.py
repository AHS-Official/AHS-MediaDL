import unittest

from managers.download_queue import get_worker_queue_action, take_next_startable_worker


class FakeWorker:
    def __init__(self, *, paused=False, pause_reason=None, cancelled=False):
        self.is_paused = paused
        self.pause_reason = pause_reason
        self.is_cancelled = cancelled


class TestDownloadQueuePolicy(unittest.TestCase):
    def test_active_worker_is_startable(self):
        self.assertEqual(get_worker_queue_action(FakeWorker()), "start")

    def test_manually_paused_worker_stays_queued(self):
        worker = FakeWorker(paused=True, pause_reason="manual")
        self.assertEqual(get_worker_queue_action(worker), "keep")

    def test_unknown_pause_reason_is_treated_as_manual(self):
        worker = FakeWorker(paused=True)
        self.assertEqual(get_worker_queue_action(worker), "keep")

    def test_network_paused_worker_can_be_reactivated(self):
        worker = FakeWorker(paused=True, pause_reason="network")
        self.assertEqual(get_worker_queue_action(worker), "start")

    def test_cancelled_worker_is_discarded_even_if_paused(self):
        worker = FakeWorker(paused=True, pause_reason="manual", cancelled=True)
        self.assertEqual(get_worker_queue_action(worker), "discard")

    def test_previously_started_finished_thread_is_not_restarted(self):
        worker = FakeWorker()
        worker._manager_started = True
        worker.isFinished = lambda: True
        self.assertEqual(get_worker_queue_action(worker), "discard")

    def test_scheduler_skips_manual_pause_and_preserves_order(self):
        paused_first = FakeWorker(paused=True, pause_reason="manual")
        runnable = FakeWorker()
        paused_last = FakeWorker(paused=True, pause_reason="manual")
        queue = [paused_first, runnable, paused_last]

        selected, discarded = take_next_startable_worker(queue)

        self.assertIs(selected, runnable)
        self.assertEqual(discarded, [])
        self.assertEqual(queue, [paused_first, paused_last])

    def test_scheduler_discards_cancelled_and_selects_next_worker(self):
        cancelled = FakeWorker(cancelled=True)
        runnable = FakeWorker()
        queue = [cancelled, runnable]

        selected, discarded = take_next_startable_worker(queue)

        self.assertIs(selected, runnable)
        self.assertEqual(discarded, [cancelled])
        self.assertEqual(queue, [])

    def test_scheduler_does_not_start_when_every_worker_is_manually_paused(self):
        first = FakeWorker(paused=True, pause_reason="manual")
        second = FakeWorker(paused=True, pause_reason="manual")
        queue = [first, second]

        selected, discarded = take_next_startable_worker(queue)

        self.assertIsNone(selected)
        self.assertEqual(discarded, [])
        self.assertEqual(queue, [first, second])


if __name__ == "__main__":
    unittest.main()
