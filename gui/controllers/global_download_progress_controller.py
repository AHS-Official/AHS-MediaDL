"""Global download progress aggregation and UI refresh scheduling."""

from PySide6.QtCore import QTimer


class GlobalDownloadProgressController:
    """Track active download workers and update the global progress indicators."""

    @staticmethod
    def install(window):
        window.global_progress_timer = QTimer(window)
        window.global_progress_timer.timeout.connect(window.update_global_progress_ui)
        window.global_progress_timer.setInterval(500)
        window.download_manager.download_started.connect(
            window._on_global_download_activity_changed
        )
        window.download_manager.download_finished.connect(
            window._on_global_download_activity_changed
        )
        window._global_state_refresh_timer = QTimer(window)
        window._global_state_refresh_timer.setSingleShot(True)
        window._global_state_refresh_timer.setInterval(50)
        window._global_state_refresh_timer.timeout.connect(window._flush_global_download_state)
        window._on_network_status_changed(window.network_manager.is_connected)

    @staticmethod
    def _get_live_active_workers(window):
        """Return only live, unpaused workers currently downloading."""
        from shiboken6 import Shiboken

        active = []
        for worker in list(getattr(window.download_manager, "active_workers", ())):
            try:
                if not Shiboken.isValid(worker) or not worker.isRunning():
                    continue
                if getattr(worker, "is_paused", False) or getattr(worker, "is_cancelled", False):
                    continue
                active.append(worker)
            except (AttributeError, RuntimeError, TypeError):
                continue
        return active

    @staticmethod
    def _sync_global_progress_timer(window):
        """Poll global progress only while at least one download is running."""
        timer = getattr(window, "global_progress_timer", None)
        if timer is None:
            return

        has_active_downloads = bool(window._get_live_active_workers())
        if has_active_downloads:
            if not timer.isActive():
                timer.start(500)
        elif timer.isActive():
            timer.stop()

    @staticmethod
    def _on_global_worker_added(window, worker):
        """Observe pause/resume/cancel events, including queued workers."""
        state_signal = getattr(worker, "state_changed", None)
        if state_signal is None:
            return

        if getattr(worker, "_ahs_global_progress_state_connected", False):
            return

        try:
            state_signal.connect(window._on_global_worker_state_changed)
            setattr(worker, "_ahs_global_progress_state_connected", True)
        except (AttributeError, RuntimeError, TypeError):
            pass

    @staticmethod
    def _schedule_global_download_state_refresh(window):
        """Coalesce bursts of worker state changes into one UI refresh."""
        timer = getattr(window, "_global_state_refresh_timer", None)
        if timer is None:
            window._flush_global_download_state()
        elif not timer.isActive():
            timer.start()

    @staticmethod
    def _on_global_worker_state_changed(window):
        """Schedule a refresh after a worker pause, resume or cancellation."""
        window._schedule_global_download_state_refresh()

    @staticmethod
    def _on_global_download_activity_changed(window, _worker=None):
        """Schedule a refresh when a download starts or finishes."""
        window._schedule_global_download_state_refresh()

    @staticmethod
    def _flush_global_download_state(window):
        """Apply coalesced queue, speed-limit and global-indicator updates."""
        if hasattr(window, "page_downloads"):
            window.page_downloads.check_empty_state()
        window.update_active_speed_limits()
        window._sync_global_progress_timer()
        window.update_global_progress_ui()

    @staticmethod
    def _on_network_status_changed(window, _is_connected):
        """Update the network indicator when connectivity changes."""
        window._sync_global_progress_timer()
        window.update_global_progress_ui()

    @staticmethod
    def update_global_progress_ui(window):
        if not hasattr(window, "btn_dl_progress") or not hasattr(window, "download_manager"):
            return

        active_workers = window._get_live_active_workers()
        progress_values = []
        for worker in active_workers:
            try:
                percent = int(getattr(worker, "last_percent", 0) or 0)
            except (TypeError, ValueError):
                percent = 0
            if percent < 100:
                progress_values.append(max(0, percent))

        if progress_values:
            avg_progress = sum(progress_values) / len(progress_values)
            window.btn_dl_progress.set_progress(avg_progress, is_active=True)
        else:
            window.btn_dl_progress.set_progress(0.0, is_active=False)

        if hasattr(window, "btn_network_speed"):
            is_connected = window.network_manager.is_connected
            total_speed_bps = (
                sum(
                    float(getattr(worker, "current_speed_bps", 0) or 0) for worker in active_workers
                )
                if is_connected
                else 0.0
            )

            tracker = window.network_tracker
            tracker.set_current_speed(total_speed_bps)
            stats = tracker.get_stats()
            window.btn_network_speed.update_speed(is_connected, stats.get("rx_speed", 0))
