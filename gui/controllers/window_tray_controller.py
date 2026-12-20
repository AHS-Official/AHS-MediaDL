"""System tray and top-level window visibility behavior."""

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from utils.locales import tr


class WindowTrayController:
    """Own the system tray menu and window visibility actions."""

    @staticmethod
    def setup(window, icon):
        window.tray_icon = QSystemTrayIcon(window)
        if icon is not None:
            tray_icon = icon if isinstance(icon, QIcon) else QIcon(icon)
            if not tray_icon.isNull():
                window.tray_icon.setIcon(tray_icon)
        window.tray_icon.setToolTip("AHS-MediaDL")

        window.tray_menu = QMenu(window)
        window.action_restore = window.tray_menu.addAction(tr("tray_restore"))
        window.action_restore.triggered.connect(window.restore_window)
        window.tray_menu.addSeparator()
        window.action_exit = window.tray_menu.addAction(tr("tray_exit"))
        window.action_exit.triggered.connect(window.quit_application)
        window.tray_icon.setContextMenu(window.tray_menu)
        window.tray_icon.activated.connect(window.on_tray_activated)
        window.tray_icon.show()

    @staticmethod
    def retranslate(window):
        action_restore = getattr(window, "action_restore", None)
        if action_restore is not None:
            action_restore.setText(tr("tray_restore"))
        action_exit = getattr(window, "action_exit", None)
        if action_exit is not None:
            action_exit.setText(tr("tray_exit"))

    @staticmethod
    def restore_window(window):
        window.showNormal()
        window.activateWindow()
        window.raise_()
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                hwnd = wintypes.HWND(int(window.winId()))
                user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
                user32.ShowWindow.restype = wintypes.BOOL
                user32.SetForegroundWindow.argtypes = [wintypes.HWND]
                user32.SetForegroundWindow.restype = wintypes.BOOL
                user32.ShowWindow(hwnd, 9)  # 9 = SW_RESTORE
                user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    @staticmethod
    def toggle_window_visibility(window):
        if window.isVisible() and not window.isMinimized():
            window.hide()
            from utils.platform import trim_working_set_memory

            trim_working_set_memory()
        else:
            window.restore_window()

    @staticmethod
    def on_tray_activated(window, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            window.toggle_window_visibility()

    @staticmethod
    def quit_application(window):
        # Explicit tray-menu exit bypasses the "run in background" close action.
        window.bypass_close_event = True
        window.close()
