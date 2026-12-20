"""Behavioral tests for notification storage and system-tray delivery."""

import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from managers.notification_manager import NotificationManager


class FakeSettings:
    def __init__(self, notifications=True):
        self.notifications = notifications

    def get(self, key, default=None):
        if key == "notifications":
            return self.notifications
        return default


class FakeTrayIcon:
    def __init__(self, error=None):
        self.messages = []
        self.error = error

    def showMessage(self, *args):
        if self.error is not None:
            raise self.error
        self.messages.append(args)


def install_qt_fakes(test_case):
    """Install minimal PySide6 modules for the lazily imported tray code."""
    created_icons = []

    class FakePixmap:
        def __init__(self, null=False):
            self.null = null

        def isNull(self):
            return self.null

    class FakeIcon:
        def __init__(self, source=None, null=False):
            self.source = source
            self.null = null
            created_icons.append(self)

        def isNull(self):
            return self.null

    qt_package = ModuleType("PySide6")
    qt_package.__path__ = []
    qt_gui = ModuleType("PySide6.QtGui")
    qt_gui.QIcon = FakeIcon
    qt_gui.QPixmap = FakePixmap
    qt_widgets = ModuleType("PySide6.QtWidgets")
    qt_widgets.QSystemTrayIcon = SimpleNamespace(MessageIcon=SimpleNamespace(Information=object()))

    modules = {
        "PySide6": qt_package,
        "PySide6.QtGui": qt_gui,
        "PySide6.QtWidgets": qt_widgets,
    }
    patcher = patch.dict(sys.modules, modules)
    patcher.start()
    test_case.addCleanup(patcher.stop)

    return FakeIcon, FakePixmap, qt_widgets.QSystemTrayIcon.MessageIcon.Information, created_icons


class TestNotificationManager(unittest.TestCase):
    def setUp(self):
        self.manager = NotificationManager(FakeSettings())

    def test_add_notification_stores_newest_first_and_sets_unread(self):
        with patch("managers.notification_manager.datetime") as mocked_datetime:
            mocked_datetime.now.return_value.strftime.return_value = "03:04 PM"
            self.manager.add_notification("First", "First message")
            self.manager.add_notification("Second", "Second message")

        self.assertEqual(
            self.manager.get_notifications(),
            [
                {
                    "title": "Second",
                    "message": "Second message",
                    "time": "03:04 PM",
                    "read": False,
                },
                {
                    "title": "First",
                    "message": "First message",
                    "time": "03:04 PM",
                    "read": False,
                },
            ],
        )
        self.assertTrue(self.manager.has_unread())

    def test_get_notifications_returns_the_live_list(self):
        notifications = self.manager.get_notifications()
        self.manager.add_notification("Title", "Message")

        self.assertIs(notifications, self.manager.notifications_list)
        self.assertEqual(len(notifications), 1)

    def test_mark_all_read_updates_items_and_unread_state(self):
        self.manager.add_notification("One", "Message")
        self.manager.add_notification("Two", "Message")

        self.manager.mark_all_read()

        self.assertTrue(all(item["read"] for item in self.manager.get_notifications()))
        self.assertFalse(self.manager.has_unread())

    def test_clear_notifications_empties_list_and_resets_unread_state(self):
        self.manager.add_notification("Title", "Message")

        self.manager.clear_notifications()

        self.assertEqual(self.manager.get_notifications(), [])
        self.assertFalse(self.manager.has_unread())

    def test_disabled_setting_does_not_show_tray_message(self):
        self.manager.settings = FakeSettings(notifications=False)
        tray = FakeTrayIcon()

        self.manager.add_notification("Title", "Message", tray)

        self.assertEqual(tray.messages, [])
        self.assertEqual(len(self.manager.get_notifications()), 1)
        self.assertTrue(self.manager.has_unread())

    def test_valid_pixmap_is_wrapped_in_qicon(self):
        fake_icon_type, pixmap_type, _, created = install_qt_fakes(self)
        pixmap = pixmap_type()
        tray = FakeTrayIcon()

        self.manager.add_notification("Title", "Message", tray, pixmap)

        self.assertEqual(len(created), 1)
        self.assertIs(created[0].source, pixmap)
        self.assertEqual(tray.messages, [("Title", "Message", created[0], 5000)])
        self.assertIsInstance(tray.messages[0][2], fake_icon_type)

    def test_valid_qicon_is_reused(self):
        icon_type, _, _, _ = install_qt_fakes(self)
        icon = icon_type("custom-icon")
        tray = FakeTrayIcon()

        self.manager.add_notification("Title", "Message", tray, icon)

        self.assertIs(tray.messages[0][2], icon)

    def test_invalid_pixmap_falls_back_to_existing_application_icon(self):
        _, pixmap_type, _, created = install_qt_fakes(self)
        pixmap = pixmap_type(null=True)
        tray = FakeTrayIcon()

        with (
            patch("utils.paths.resource_path", return_value="/fake/app.ico"),
            patch("managers.notification_manager.os.path.exists", return_value=True),
        ):
            self.manager.add_notification("Title", "Message", tray, pixmap)

        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].source, "/fake/app.ico")
        self.assertIs(tray.messages[0][2], created[0])

    def test_missing_custom_icon_uses_existing_application_icon(self):
        _, _, _, created = install_qt_fakes(self)
        tray = FakeTrayIcon()

        with (
            patch("utils.paths.resource_path", return_value="/fake/app.ico"),
            patch("managers.notification_manager.os.path.exists", return_value=True),
        ):
            self.manager.add_notification("Title", "Message", tray)

        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].source, "/fake/app.ico")

    def test_missing_application_icon_uses_information_message_icon(self):
        _, _, information_icon, _ = install_qt_fakes(self)
        tray = FakeTrayIcon()

        with (
            patch("utils.paths.resource_path", return_value="/missing/app.ico"),
            patch("managers.notification_manager.os.path.exists", return_value=False),
        ):
            self.manager.add_notification("Title", "Message", tray, object())

        self.assertIs(tray.messages[0][2], information_icon)

    def test_invalid_qicon_falls_back_to_information_message_icon(self):
        icon_type, _, information_icon, _ = install_qt_fakes(self)
        icon = icon_type("broken", null=True)
        tray = FakeTrayIcon()

        with (
            patch("utils.paths.resource_path", return_value="/missing/app.ico"),
            patch("managers.notification_manager.os.path.exists", return_value=False),
        ):
            self.manager.add_notification("Title", "Message", tray, icon)

        self.assertIs(tray.messages[0][2], information_icon)

    def test_tray_delivery_error_is_logged_and_does_not_escape(self):
        install_qt_fakes(self)
        tray = FakeTrayIcon(error=RuntimeError("tray unavailable"))

        with patch("managers.notification_manager.logger.warning") as warning:
            self.manager.add_notification("Title", "Message", tray, object())

        warning.assert_called_once()
        self.assertIn("tray unavailable", warning.call_args.args[0])
        self.assertTrue(self.manager.has_unread())

    def test_qt_import_error_is_logged_and_does_not_escape(self):
        tray = FakeTrayIcon()
        blocked_imports = {"PySide6": None, "PySide6.QtGui": None, "PySide6.QtWidgets": None}

        with (
            patch.dict(sys.modules, blocked_imports),
            patch("managers.notification_manager.logger.warning") as warning,
        ):
            self.manager.add_notification("Title", "Message", tray, object())

        warning.assert_called_once()
        self.assertIn("Error showing tray message", warning.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
