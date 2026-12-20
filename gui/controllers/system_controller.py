"""UI-facing application controller for clipboard links and URL navigation."""

import os
import subprocess
import sys

from PySide6.QtWidgets import QApplication

from services.platform_integration import update_startup_shortcut
from utils.locales import tr


class SystemController:
    """Coordinate system-related UI actions for the main window."""

    def __init__(self, main_window):
        self.mw = main_window

    def restart_application(self):
        """Start a replacement process and close the current application."""
        executable = sys.executable
        args = sys.argv
        base_exec = os.path.basename(executable).lower()
        is_python = "python" in base_exec or base_exec in ["py.exe", "py"]
        command = [executable] + (args if is_python else args[1:])
        try:
            subprocess.Popen(command)
        except Exception:
            pass
        QApplication.quit()

    def handle_incoming_url(self, url):
        self.mw.restore_window()
        if hasattr(self.mw, "navigation_controller"):
            self.mw.navigation_controller.change_page(0)
        else:
            self.mw.change_page(0)
        self.mw.page_search.url_input.setText(url)
        self.mw.page_search.inspect_url()

    def on_clipboard_changed(self):
        clipboard_monitor = self.mw.settings_manager.get("clipboard_monitor", True)
        auto_collect_links = self.mw.settings_manager.get("auto_collect_links", True)
        if not clipboard_monitor and not auto_collect_links:
            return

        try:
            raw_text = QApplication.clipboard().text()
            text = raw_text.strip() if raw_text else ""
        except Exception:
            return

        if not text or getattr(self.mw, "last_monitored_url", None) == text:
            return

        normalized_text = text
        is_dl_prefix = False
        if text.startswith("dl"):
            is_dl_prefix = True
            normalized_text = text[2:].strip()
            if normalized_text.startswith(":"):
                normalized_text = normalized_text[1:].strip()
            if not normalized_text.startswith("http") and (
                "youtube.com" in normalized_text or "youtu.be" in normalized_text
            ):
                normalized_text = "https://" + normalized_text

        supported_domains = (
            "youtu.be/",
            "youtube.com/",
            "facebook.com/",
            "fb.watch/",
            "tiktok.com/",
            "instagram.com/",
            "twitter.com/",
            "x.com/",
        )
        if not any(domain in normalized_text for domain in supported_domains):
            return

        self.mw.last_monitored_url = text
        if auto_collect_links:
            links = list(self.mw.settings_manager.get("collected_links", []))
            if normalized_text not in links:
                links.append(normalized_text)
                self.mw.settings_manager.set("collected_links", links)

        if not clipboard_monitor:
            return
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
