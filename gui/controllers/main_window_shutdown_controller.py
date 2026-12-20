"""Safe application close and graceful download shutdown handling."""

import json
import os

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from utils.locales import tr
from utils.logger import logger
from utils.paths import get_data_path


class MainWindowShutdownController:
    """Persist resumable downloads and wait for worker processes before exit."""

    @staticmethod
    def _has_pending_downloads(window):
        manager = getattr(window, "download_manager", None)
        if manager is None:
            return False

        from shiboken6 import Shiboken

        for worker in list(manager.active_workers) + list(manager.waiting_workers):
            try:
                if Shiboken.isValid(worker) and not getattr(worker, "is_cancelled", False):
                    return True
            except (RuntimeError, TypeError):
                continue
        return False

    @staticmethod
    def _confirm_exit_with_downloads(window):
        if not window._has_pending_downloads():
            return True

        from PySide6.QtWidgets import QMessageBox

        dialog = QMessageBox(window)
        dialog.setWindowTitle(tr("confirm_exit_downloads_title"))
        dialog.setText(
            tr(
                "confirm_exit_downloads_message",
            )
        )
        dialog.setIcon(QMessageBox.Icon.Warning)
        exit_button = dialog.addButton(
            tr("btn_exit_save_downloads"),
            QMessageBox.ButtonRole.AcceptRole,
        )
        cancel_button = dialog.addButton(
            tr("btn_cancel"),
            QMessageBox.ButtonRole.RejectRole,
        )
        dialog.setDefaultButton(cancel_button)
        dialog.setEscapeButton(cancel_button)
        dialog.exec()
        return dialog.clickedButton() == exit_button

    @staticmethod
    def closeEvent(window, event):
        run_in_background = window.settings_manager.get("run_in_background", False)
        if run_in_background and not getattr(window, "bypass_close_event", False):
            event.ignore()
            window.hide()
            from utils.platform import trim_working_set_memory

            trim_working_set_memory()
            return

        if window._shutdown_complete:
            event.accept()
            QApplication.quit()
            return

        # Keep the window and Qt event loop alive until all download threads stop.
        event.ignore()
        if window.is_exiting:
            return

        if not window._confirm_exit_with_downloads():
            # The tray Exit action bypasses run-in-background; reset it when the
            # user cancels the confirmation so the next close behaves normally.
            window.bypass_close_event = False
            return

        window.is_exiting = True
        window._begin_graceful_shutdown()

    @staticmethod
    def _begin_graceful_shutdown(window):
        """Persist resumable work, request cancellation and poll thread status."""
        # Save truly incomplete downloads before cancellation changes their state.
        incomplete = []
        from core.downloads.recovery import get_persisted_pause_reason
        from gui.components.cards import DownloadCard

        for i in range(window.cards_layout.count()):
            item = window.cards_layout.itemAt(i)
            if item:
                widget = item.widget()
                if isinstance(widget, DownloadCard):
                    worker = getattr(widget, "worker", None)
                    is_cancelled = getattr(worker, "is_cancelled", False) if worker else False
                    is_finished_or_failed = (
                        not widget.btn_open.isHidden()
                        or not widget.btn_reload.isHidden()
                        or is_cancelled
                    )
                    if not is_finished_or_failed:
                        incomplete.append(
                            {
                                "title": widget.title_label._full_text,
                                "url": widget.url,
                                "format_code": widget.format_code,
                                "save_path": widget.save_path,
                                "sub_lang": widget.sub_lang,
                                "is_playlist_sub": widget.is_playlist_sub,
                                "media_type": getattr(widget, "media_type", "video"),
                                "duration": getattr(widget, "duration", "00:00"),
                                "thumbnail_url": getattr(widget, "thumbnail_url", None),
                                "download_options": getattr(widget, "download_options", None),
                                "pause_reason": get_persisted_pause_reason(worker),
                            }
                        )

        inc_file = get_data_path(os.path.join("data", "incomplete_downloads.json"))
        try:
            if incomplete:
                os.makedirs(os.path.dirname(inc_file), exist_ok=True)
                temp_file = inc_file + ".tmp"
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(incomplete, f, ensure_ascii=False, indent=4)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temp_file, inc_file)
            elif os.path.exists(inc_file):
                os.remove(inc_file)
        except Exception as e:
            logger.warning(f"Error saving incomplete downloads: {e}")
            temp_file = locals().get("temp_file")
            if temp_file and os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except OSError:
                    pass

            from PySide6.QtWidgets import QMessageBox

            QMessageBox.critical(
                window,
                tr("recovery_save_failed_title"),
                tr(
                    "recovery_save_failed_message",
                ).format(error=e),
            )
            window.is_exiting = False
            window.bypass_close_event = False
            return

        # Stop sources that could enqueue more work during shutdown.
        if hasattr(window, "network_manager"):
            window.network_manager.stop_polling()
        if hasattr(window, "global_progress_timer") and window.global_progress_timer.isActive():
            window.global_progress_timer.stop()
        if (
            hasattr(window, "_global_state_refresh_timer")
            and window._global_state_refresh_timer.isActive()
        ):
            window._global_state_refresh_timer.stop()
        ipc_server = getattr(window, "_ipc_server", None)
        if ipc_server is not None:
            ipc_server.close()
        if hasattr(window, "tray_icon"):
            window.tray_icon.hide()

        if hasattr(window, "download_manager"):
            window.download_manager.cancel_all(preserve_partial_files=True)

        window._shutdown_timer = QTimer(window)
        window._shutdown_timer.setInterval(100)
        window._shutdown_timer.timeout.connect(window._poll_graceful_shutdown)
        window._shutdown_timer.start()

    @staticmethod
    def _poll_graceful_shutdown(window):
        manager = getattr(window, "download_manager", None)
        if manager is not None and manager.has_running_workers():
            return

        if window._shutdown_timer is not None:
            window._shutdown_timer.stop()

        # Flush deferred network-usage statistics after downloads have stopped.
        tracker = getattr(window, "network_tracker", None)
        if tracker is not None:
            try:
                if not tracker.flush_pending_stats():
                    logger.warning(
                        "Failed to flush pending network-usage statistics during shutdown"
                    )
            except Exception:
                logger.exception("Unexpected error while flushing network-usage statistics")
            finally:
                tracker.save_timer.stop()

        window._shutdown_complete = True
        window.close()
