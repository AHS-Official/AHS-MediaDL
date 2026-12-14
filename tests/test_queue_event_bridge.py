from __future__ import annotations

import queue
import threading
import unittest

from ahs_mediadl.core.queue_manager import QueueEvent, QueueEventType
from ahs_mediadl.ui.queue_event_bridge import QueueEventBridge


class QueueEventBridgeTests(unittest.TestCase):
    def test_event_is_delivered_only_when_dispatcher_runs_callback(self):
        pending = queue.Queue()
        received = []

        def schedule(callback, *args):
            pending.put((callback, args))
            return 17

        bridge = QueueEventBridge(schedule, received.append)
        event = QueueEvent(QueueEventType.QUEUE_CHANGED, queue_ids=("a", "b"))

        result = bridge(event)

        self.assertEqual(result, 17)
        self.assertEqual(received, [])
        callback, args = pending.get_nowait()
        self.assertIs(callback(*args), False)
        self.assertEqual(received, [event])

    def test_worker_thread_only_schedules_the_ui_callback(self):
        pending = queue.Queue()
        received = []
        callback_thread = []
        schedule_thread = []

        def schedule(callback, *args):
            schedule_thread.append(threading.get_ident())
            pending.put((callback, args))

        def handler(event):
            callback_thread.append(threading.get_ident())
            received.append(event)

        bridge = QueueEventBridge(schedule, handler)
        event = QueueEvent(QueueEventType.QUEUE_CHANGED)
        worker = threading.Thread(target=bridge, args=(event,))
        worker.start()
        worker.join(timeout=2)

        self.assertFalse(worker.is_alive())
        self.assertEqual(received, [])
        self.assertEqual(len(schedule_thread), 1)

        callback, args = pending.get_nowait()
        callback(*args)
        self.assertEqual(received, [event])
        self.assertEqual(callback_thread, [threading.get_ident()])

    def test_non_callable_dependencies_are_rejected(self):
        with self.assertRaises(TypeError):
            QueueEventBridge(None, lambda _event: None)
        with self.assertRaises(TypeError):
            QueueEventBridge(lambda *_args: None, None)


if __name__ == "__main__":
    unittest.main()
