"""UI-facing application controller for clipboard links and URL navigation."""

import os
import sys

from PySide6.QtWidgets import QApplication

from services.platform_integration import update_startup_shortcut
from utils.locales import tr
from utils.media_urls import extract_media_url, normalize_media_url


class SystemController:
    """Coordinate system-related UI actions for the main window."""

    def __init__(self, main_window):
        self.mw = main_window

    @staticmethod
    def _build_restart_command() -> list[str]:
        """Build a clean restart command without re-passing CLI URL arguments."""
        executable = sys.executable
        args = sys.argv
        base_exec = os.path.basename(executable).lower()
        is_python = "python" in base_exec or base_exec in ["py.exe", "py"]
        if is_python:
            return [executable, args[0]] if args else [executable]
        return [executable]

    def restart_application(self):
        """Schedule a replacement process and exit via graceful shutdown (AUDIT-007)."""
        self.mw._restart_command = self._build_restart_command()
        self.mw.bypass_close_event = True
        self.mw.close()

    def handle_incoming_url(self, url):
        self.mw.restore_window()
        self.mw.open_add_download_dialog(initial_url=url)

    def on_clipboard_changed(self):
        clipboard_monitor = self.mw.settings_manager.get("clipboard_monitor", True)
        if not clipboard_monitor:
            return

        try:
            raw_text = QApplication.clipboard().text()
            text = raw_text.strip() if raw_text else ""
        except Exception:
            return

        if not text or getattr(self.mw, "last_monitored_url", None) == text:
            return

        is_dl_prefix = text.casefold().startswith("dl:")
        media_url = (
            normalize_media_url(text)
            if is_dl_prefix
            else extract_media_url(text)
        )
        if not media_url:
            return
        normalized_text = media_url

        self.mw.last_monitored_url = text
        if is_dl_prefix:
            self.handle_incoming_url(normalized_text)
            return

        from gui.components.dialogs import InteractiveToast

        self.mw._clip_toast = InteractiveToast(
            tr("clipboard_toast_title"),
            tr("toast_ask_download"),
            normalized_text,
            self.handle_incoming_url,
            self.mw,
            theme_manager=self.mw.theme_manager,
        )
        self.mw._clip_toast.show()

    def update_startup_shortcut(self, enabled):
        """Delegate startup-entry changes to the OS integration service."""
        update_startup_shortcut(enabled)
