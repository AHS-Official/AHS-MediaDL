import unittest
from unittest.mock import patch

try:
    from PySide6.QtWidgets import QApplication

    from managers.network_manager import NetworkManager, _PingRunnable

    PYSIDE6_AVAILABLE = True
except ImportError:
    PYSIDE6_AVAILABLE = False


@unittest.skipUnless(PYSIDE6_AVAILABLE, "PySide6 is required for NetworkManager")
class TestNetworkManagerAsync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.network = NetworkManager()

    def tearDown(self):
        self.network.stop_polling()

    def test_concurrent_requests_share_one_probe_and_receive_its_result(self):
        first_results = []
        second_results = []

        with patch("managers.network_manager.QThreadPool") as thread_pool:
            self.network.check_connection_async(first_results.append)
            self.network.check_connection_async(second_results.append)

            thread_pool.globalInstance.return_value.start.assert_called_once()
            self.assertTrue(self.network._check_in_progress)

            self.network._on_ping_result(False)

        self.assertEqual(first_results, [False])
        self.assertEqual(second_results, [False])
        self.assertFalse(self.network.is_connected)
        self.assertFalse(self.network._check_in_progress)
        self.assertEqual(self.network._pending_check_callbacks, [])

    def test_missing_global_thread_pool_resets_probe_and_allows_retry(self):
        results = []
        with patch("managers.network_manager.QThreadPool") as thread_pool:
            thread_pool.globalInstance.side_effect = [None, thread_pool]

            self.network.check_connection_async(results.append)

            self.assertFalse(self.network._check_in_progress)
            self.assertEqual(len(self.network._pending_check_callbacks), 1)

            self.network.check_connection_async()
            thread_pool.start.assert_called_once()
            self.assertTrue(self.network._check_in_progress)
            self.network._on_ping_result(True)

        self.assertEqual(results, [True])
        self.assertFalse(self.network._check_in_progress)

    def test_callbacks_observe_state_after_transition_signals(self):
        observed = []
        self.network.is_connected = True
        self.network._first_check = False
        self.network.connection_lost.connect(
            lambda: observed.append(("signal", self.network.is_connected))
        )

        with patch("managers.network_manager.QThreadPool") as thread_pool:
            self.network.check_connection_async(
                lambda result: observed.append(("callback", result, self.network.is_connected))
            )
            thread_pool.globalInstance.return_value.start.assert_called_once()
            self.network._on_ping_result(False)

        self.assertEqual(
            observed,
            [("signal", False), ("callback", False, False)],
        )

    def test_callback_registered_during_existing_probe_is_not_lost(self):
        results = []
        self.network._check_in_progress = True

        with patch("managers.network_manager.QThreadPool") as thread_pool:
            self.network.check_connection_async(results.append)
            thread_pool.globalInstance.return_value.start.assert_not_called()
            self.assertEqual(len(self.network._pending_check_callbacks), 1)

            self.network._on_ping_result(True)

        self.assertEqual(results, [True])
        self.assertTrue(self.network.is_connected)
        self.assertFalse(self.network._check_in_progress)

    def test_non_callable_callback_is_rejected(self):
        with self.assertRaises(TypeError):
            self.network.check_connection_async("not callable")

    def test_first_successful_check_emits_status_without_restore_signal(self):
        events = []
        self.network.status_changed.connect(lambda state: events.append(("status", state)))
        self.network.connection_restored.connect(lambda: events.append(("restored",)))
        self.network.connection_lost.connect(lambda: events.append(("lost",)))

        self.network._on_ping_result(True)

        self.assertEqual(events, [("status", True)])
        self.assertFalse(self.network._first_check)

    def test_connection_recovery_emits_status_and_restored_signals(self):
        events = []
        self.network._first_check = False
        self.network.is_connected = False
        self.network.status_changed.connect(lambda state: events.append(("status", state)))
        self.network.connection_restored.connect(lambda: events.append(("restored",)))
        self.network.connection_lost.connect(lambda: events.append(("lost",)))

        self.network._on_ping_result(True)

        self.assertEqual(events, [("status", True), ("restored",)])

    def test_unchanged_connection_state_does_not_emit_transition_signals(self):
        events = []
        self.network._first_check = False
        self.network.status_changed.connect(lambda state: events.append(("status", state)))
        self.network.connection_restored.connect(lambda: events.append(("restored",)))
        self.network.connection_lost.connect(lambda: events.append(("lost",)))

        self.network._on_ping_result(True)

        self.assertEqual(events, [])

    def test_callback_runtime_error_is_ignored_and_later_callbacks_still_run(self):
        results = []

        def destroyed_receiver(_connected):
            raise RuntimeError("receiver was deleted")

        self.network._pending_check_callbacks = [destroyed_receiver, results.append]
        self.network._on_ping_result(True)

        self.assertEqual(results, [True])
        self.assertEqual(self.network._pending_check_callbacks, [])

    def test_callback_exception_is_logged_and_later_callbacks_still_run(self):
        results = []

        def broken_callback(_connected):
            raise ValueError("callback failed")

        self.network._pending_check_callbacks = [broken_callback, results.append]
        with patch("managers.network_manager.logger.exception") as log_exception:
            self.network._on_ping_result(True)

        log_exception.assert_called_once()
        self.assertEqual(results, [True])

    def test_start_polling_starts_timer_once_and_checks_immediately(self):
        with patch.object(self.network, "_check_connection_async") as check:
            self.network.start_polling(250)
            self.assertTrue(self.network.polling_timer.isActive())
            self.assertEqual(self.network.polling_timer.interval(), 250)

            self.network.start_polling(500)

        self.assertEqual(self.network.polling_timer.interval(), 250)
        self.assertEqual(check.call_count, 2)
        self.network.stop_polling()
        self.assertFalse(self.network.polling_timer.isActive())

    def test_ping_runnable_tries_second_host_after_first_failure(self):
        class FakeSocket:
            def __init__(self, error=None):
                self.error = error
                self.connected_to = None
                self.closed = False

            def settimeout(self, timeout):
                self.timeout = timeout

            def connect(self, host):
                self.connected_to = host
                if self.error:
                    raise self.error

            def close(self):
                self.closed = True

        first_socket = FakeSocket(OSError("first host unavailable"))
        second_socket = FakeSocket()
        runnable = _PingRunnable()
        results = []
        runnable.signals.result.connect(results.append)

        with patch(
            "managers.network_manager.socket.socket",
            side_effect=[first_socket, second_socket],
        ) as socket_factory:
            runnable.run()

        self.assertEqual(results, [True])
        self.assertEqual(socket_factory.call_count, 2)
        self.assertEqual(first_socket.timeout, 1.5)
        self.assertEqual(second_socket.connected_to, ("1.1.1.1", 53))
        self.assertTrue(second_socket.closed)

    def test_ping_runnable_emits_false_when_both_hosts_fail(self):
        runnable = _PingRunnable()
        results = []
        runnable.signals.result.connect(results.append)

        with patch(
            "managers.network_manager.socket.socket",
            side_effect=OSError("network unavailable"),
        ) as socket_factory:
            runnable.run()

        self.assertEqual(results, [False])
        self.assertEqual(socket_factory.call_count, 2)

    def test_legacy_sync_probe_returns_false_when_all_hosts_fail(self):
        with patch(
            "managers.network_manager.socket.socket",
            side_effect=OSError("network unavailable"),
        ) as socket_factory:
            self.assertFalse(self.network.is_internet_available())

        self.assertEqual(socket_factory.call_count, 2)


if __name__ == "__main__":
    unittest.main()
