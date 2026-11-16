import unittest
from unittest.mock import patch

try:
    from PyQt6.QtWidgets import QApplication

    from managers.network_manager import NetworkManager

    PYQT6_AVAILABLE = True
except ImportError:
    PYQT6_AVAILABLE = False


@unittest.skipUnless(PYQT6_AVAILABLE, "PyQt6 is required for NetworkManager")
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


if __name__ == "__main__":
    unittest.main()
