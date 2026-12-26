import os
from typing import cast

from PySide6.QtCore import QObject, QThread, Signal
from shiboken6 import Shiboken

from managers.download_queue import take_next_startable_worker


class DownloadManager(QObject):
    queue_updated = Signal()
    download_finished = Signal(object)  # worker
    download_started = Signal(object)  # worker
    worker_added = Signal(object)  # worker
    network_paused = Signal()
    network_resumed = Signal()

    def __init__(self, settings_manager, network_manager, *, worker_factory):
        super().__init__()
        self.settings = settings_manager
        self.network = network_manager
        self.worker_factory = worker_factory
        self.active_workers = []
        self.waiting_workers = []
        self.zombie_workers = []
        self.shutdown_workers = []
        self.is_paused_by_network = False
        self.is_shutting_down = False
        self._connection_check_pending = False

        self.update_max_concurrent()

        self.network.connection_restored.connect(self._on_connection_restored)
        # Background TCP probes to fixed DNS hosts are advisory only and must
        # not block downloads in restricted or proxy-only networks (AUDIT-001).

    def update_max_concurrent(self):
        c_type = self.settings.get("concurrent_type", "3")
        if c_type == "custom":
            self.max_concurrent = self.settings.get("custom_concurrent_value", 3)
        else:
            try:
                self.max_concurrent = int(c_type)
            except Exception:
                self.max_concurrent = 3

    def get_total_rate_limit_bps(self) -> int | None:
        """Return the configured aggregate download speed limit in bytes/sec."""
        speed_type = self.settings.get("speed_limit_type", "unlimited")
        if speed_type == "2M":
            return 2 * 1024 * 1024
        if speed_type == "1M":
            return 1024 * 1024
        if speed_type == "500K":
            return 500 * 1024
        if speed_type == "custom":
            val = self.settings.get("custom_speed_value", 100)
            unit = self.settings.get("custom_speed_unit", "KB")
            mult = 1024 * 1024 if unit == "MB" else 1024
            try:
                parsed = int(val * mult)
            except (TypeError, ValueError):
                return None
            return parsed if parsed > 0 else None
        return None

    def _apply_rate_limit_before_start(self, worker) -> None:
        """Assign the per-worker rate limit before launching yt-dlp (AUDIT-021)."""
        updater = getattr(worker, "update_rate_limit", None)
        if not callable(updater):
            return
        limit_bps = self.get_total_rate_limit_bps()
        if limit_bps is None:
            updater(None)
            return
        projected_active = max(
            len(self.active_workers),
            min(self.max_concurrent, len(self.active_workers) + len(self.waiting_workers)),
        )
        updater(int(limit_bps / max(1, projected_active)))

    def restart_download(
        self,
        old_worker,
        url,
        format_code,
        save_path,
        sub_lang=None,
        is_playlist_sub=False,
        thumbnail_url=None,
        download_options=None,
    ):
        """
        Safely cancels and detaches the old worker, creates a replacement
        through the injected factory, and puts it at the front of the queue.
        """
        if old_worker and Shiboken.isValid(old_worker):
            self.remove_worker(old_worker)

            def _safe_disconnect(sig):
                try:
                    sig.disconnect()
                except (TypeError, RuntimeError):
                    pass

            _safe_disconnect(old_worker.progress_signal)
            progress_details_signal = getattr(old_worker, "progress_details_signal", None)
            if progress_details_signal is not None:
                _safe_disconnect(progress_details_signal)
            _safe_disconnect(old_worker.status_signal)
            state_signal = getattr(old_worker, "download_state_changed", None)
            if state_signal is not None:
                _safe_disconnect(state_signal)
            _safe_disconnect(old_worker.finished_signal)
            _safe_disconnect(old_worker.finished)
            for marker in (
                "_ahs_download_manager_finished_connected",
                "_ahs_download_manager_cleanup_connected",
                "_ahs_download_manager_delete_later_connected",
            ):
                try:
                    setattr(old_worker, marker, False)
                except (AttributeError, RuntimeError):
                    pass
            try:
                if old_worker.isRunning():
                    old_worker.cancel()
                    self.zombie_workers.append(old_worker)
                    self._connect_worker_slot_once(
                        old_worker,
                        "finished",
                        self._on_worker_finished_cleanup,
                        "_ahs_download_manager_cleanup_connected",
                    )
                    self._connect_worker_slot_once(
                        old_worker,
                        "finished",
                        old_worker.deleteLater,
                        "_ahs_download_manager_delete_later_connected",
                    )
                else:
                    old_worker.deleteLater()
            except RuntimeError:
                pass

        worker_kwargs = {
            "thumbnail_url": thumbnail_url,
            "settings": self.settings,
        }
        if download_options is not None:
            worker_kwargs["download_options"] = dict(download_options)
        worker = self.worker_factory(
            url,
            format_code,
            save_path,
            sub_lang,
            is_playlist_sub,
            **worker_kwargs,
        )
        self._track_worker(worker)
        self.waiting_workers.insert(0, worker)
        self.worker_added.emit(worker)
        self.process_queue()
        return worker

    @staticmethod
    def _connect_worker_slot_once(worker, signal_name, slot, marker):
        """Connect a manager-owned slot once without probing via disconnect()."""
        if getattr(worker, marker, False):
            return

        signal = getattr(worker, signal_name, None)
        if signal is None:
            return

        try:
            signal.connect(slot)
            setattr(worker, marker, True)
        except (AttributeError, RuntimeError, TypeError):
            pass

    @staticmethod
    def _disconnect_worker_slot_if_connected(worker, signal_name, slot, marker):
        """Disconnect only a slot this manager previously connected."""
        if not getattr(worker, marker, False):
            return

        signal = getattr(worker, signal_name, None)
        try:
            if signal is not None:
                signal.disconnect(slot)
        except (AttributeError, RuntimeError, TypeError):
            pass
        finally:
            try:
                setattr(worker, marker, False)
            except (AttributeError, RuntimeError):
                pass

    def _track_worker(self, worker):
        """Connect a worker's state changes to queue scheduling exactly once."""
        self._connect_worker_slot_once(
            worker,
            "state_changed",
            self._on_worker_state_changed,
            "_ahs_download_manager_state_connected",
        )

    def _on_worker_state_changed(self):
        """Reevaluate queued work after pause, resume or cancellation."""
        if self.is_shutting_down:
            return

        worker = self.sender()
        if worker is None or worker not in self.waiting_workers:
            return

        if getattr(worker, "is_cancelled", False):
            self.waiting_workers.remove(worker)
            try:
                is_running = Shiboken.isValid(worker) and cast(QThread, worker).isRunning()
            except (AttributeError, RuntimeError, TypeError):
                is_running = False

            # A network-paused worker is still a live QThread. Keep it tracked
            # until its finished signal arrives, even if the user cancels.
            if is_running and worker not in self.active_workers:
                self.active_workers.append(worker)

            self.queue_updated.emit()
            if not self.is_paused_by_network:
                self.process_queue()
            return

        # A manually paused queued item becomes eligible as soon as the user
        # resumes it; do not wait for another download to finish.
        if not getattr(worker, "is_paused", False) and not self.is_paused_by_network:
            self.process_queue()

    def _take_next_startable_worker(self):
        """Choose the next eligible item and retain live stale references."""
        worker, discarded_workers = take_next_startable_worker(self.waiting_workers)

        for discarded in discarded_workers:
            try:
                is_running = Shiboken.isValid(discarded) and discarded.isRunning()
            except (AttributeError, RuntimeError, TypeError):
                is_running = False
            if is_running and discarded not in self.active_workers:
                self.active_workers.append(discarded)

        if worker is not None and getattr(worker, "is_paused", False):
            # Only a network-owned pause may be cleared automatically.
            worker.resume(expected_reason="network")

        return worker

    def reorder_waiting_workers(self, ordered_workers):
        """Replace waiting order without touching active or cancelled workers."""
        current = list(self.waiting_workers)
        requested = list(ordered_workers)
        if (
            len(requested) != len(current)
            or len({id(worker) for worker in requested}) != len(requested)
            or {id(worker) for worker in requested} != {id(worker) for worker in current}
        ):
            return False
        if requested == current:
            return False
        self.waiting_workers[:] = requested
        self.queue_updated.emit()
        return True

    def remove_worker(self, worker):
        if worker in self.active_workers:
            self.active_workers.remove(worker)
        if worker in self.waiting_workers:
            self.waiting_workers.remove(worker)

    def add_worker(self, worker, start_immediately=False):
        base_path, ext = os.path.splitext(worker.save_path)
        counter = 1
        new_path = worker.save_path

        def is_path_in_use(path):
            # yt-dlp temporary/sidecar files are keyed off base_path, so enforce
            # uniqueness across active/waiting workers ignoring the extension (AUDIT-005).
            norm_base = os.path.normpath(os.path.splitext(path)[0])
            for w in self.active_workers + self.waiting_workers:
                w_p = getattr(w, "save_path", None)
                if w_p and os.path.normpath(os.path.splitext(w_p)[0]) == norm_base:
                    return True
            return False

        while is_path_in_use(new_path) or os.path.exists(new_path):
            new_path = f"{base_path}_{counter}{ext}"
            counter += 1

        worker.save_path = new_path
        self._track_worker(worker)

        self.waiting_workers.append(worker)
        self.worker_added.emit(worker)
        if start_immediately:
            self.process_queue()

    def process_queue(self):
        if self.is_shutting_down or self.is_paused_by_network:
            return

        self.update_max_concurrent()
        started_any = False
        while len(self.active_workers) < self.max_concurrent and self.waiting_workers:
            worker = self._take_next_startable_worker()
            if worker is None:
                break

            self._track_worker(worker)
            self.active_workers.append(worker)

            # A network-paused worker retains its one completion connection.
            self._connect_worker_slot_once(
                worker,
                "finished",
                self.on_worker_finished,
                "_ahs_download_manager_finished_connected",
            )

            # A network-paused worker is still running inside its pause loop.
            # Resume it, but never call QThread.start() a second time.
            try:
                is_running = worker.isRunning()
            except (AttributeError, RuntimeError):
                is_running = False

            if not is_running:
                self._apply_rate_limit_before_start(worker)
                worker._manager_started = True
                worker.start()

            self.download_started.emit(worker)
            started_any = True

        if started_any:
            self.queue_updated.emit()

    def on_worker_finished(self):
        worker = self.sender()
        if self.is_shutting_down:
            self.remove_worker(worker)
            self._on_worker_finished_cleanup_for(worker)
            return

        is_conn_err = getattr(worker, "is_connection_error", False)

        self.remove_worker(worker)
        self.download_finished.emit(worker)

        if is_conn_err:
            self._request_connection_check_after_download_error()

        if not self.is_paused_by_network and not self._connection_check_pending:
            self.process_queue()

    def _request_connection_check_after_download_error(self):
        """Defer queue scheduling until an asynchronous connectivity probe completes."""
        if self.is_shutting_down or self._connection_check_pending:
            return

        self._connection_check_pending = True
        self.network.check_connection_async(self._on_download_connection_check_completed)

    def _on_download_connection_check_completed(self, is_connected: bool):
        self._connection_check_pending = False
        if self.is_shutting_down:
            return

        has_proxy = bool(str(self.settings.get("proxy", "") or "").strip())
        if not is_connected and not has_proxy:
            if not self.is_paused_by_network:
                self.is_paused_by_network = True
                self.network_paused.emit()
            self.network.start_polling(5000)
            return

        if not self.is_paused_by_network:
            self.process_queue()

    def _on_connection_lost(self):
        self.is_paused_by_network = True
        # إيقاف مؤقت لكل التحميلات النشطة وإرجاعها لطابور الانتظار
        for worker in list(self.active_workers):
            try:
                if not Shiboken.isValid(worker):
                    self.remove_worker(worker)
                    continue

                # Keep finished/canceled workers tracked until their finished
                # signal is delivered; they must not be returned to the queue.
                if not worker.isRunning() or getattr(worker, "is_cancelled", False):
                    continue

                # Preserve manual pauses. Only an actively running worker gets
                # a network-owned pause here.
                if not getattr(worker, "is_paused", False):
                    worker.pause(reason="network")

                self.remove_worker(worker)
                self.waiting_workers.insert(0, worker)
            except (RuntimeError, TypeError):
                self.remove_worker(worker)
        self.network_paused.emit()

    def _on_connection_restored(self):
        self.is_paused_by_network = False
        self.network_resumed.emit()
        # A failed worker may be waiting for the result callback from this same
        # probe. Let that callback perform the single queue restart.
        if not self._connection_check_pending:
            self.process_queue()

    def pause_all(self) -> int:
        """Manually pause every running active worker and notify queue listeners."""
        updated = 0
        for worker in list(self.active_workers):
            try:
                if not Shiboken.isValid(worker) or getattr(worker, "is_cancelled", False):
                    continue
                if not getattr(worker, "is_paused", False):
                    worker.pause(reason="manual")
                    updated += 1
            except (RuntimeError, TypeError):
                continue
        if updated:
            self.queue_updated.emit()
        return updated

    def resume_all(self) -> int:
        """Resume manually paused active workers without overriding network pauses."""
        updated = 0
        for worker in list(self.active_workers):
            try:
                if not Shiboken.isValid(worker) or getattr(worker, "is_cancelled", False):
                    continue
                if worker.resume(expected_reason="manual"):
                    updated += 1
            except (RuntimeError, TypeError):
                continue
        if updated:
            self.queue_updated.emit()
        return updated

    def cancel_all_downloads(self, preserve_partial_files: bool = False) -> int:
        """Cancel all queued and active downloads without shutting down the manager."""
        had_waiting = bool(self.waiting_workers)
        workers = []
        seen = set()
        for group in (self.waiting_workers, self.active_workers):
            for worker in list(group):
                worker_id = id(worker)
                if worker_id not in seen:
                    seen.add(worker_id)
                    workers.append(worker)

        # Clear waiting queue first so cancelling an active worker does not launch the next one.
        self.waiting_workers.clear()

        cancelled = 0
        for worker in workers:
            try:
                if not Shiboken.isValid(worker):
                    self.remove_worker(worker)
                    continue
                worker.cancel(preserve_partial_files=preserve_partial_files)
                cancelled += 1
                try:
                    is_running = worker.isRunning()
                except (AttributeError, RuntimeError):
                    is_running = False
                if not is_running:
                    self.remove_worker(worker)
            except (RuntimeError, TypeError):
                self.remove_worker(worker)

        if had_waiting or cancelled:
            self.queue_updated.emit()
        return cancelled

    def cancel_all(self, preserve_partial_files=True):
        """Cancel every queued/running worker and retain live QThreads until exit.

        Graceful shutdown preserves yt-dlp partial files by default so resumed
        downloads can continue from their previous byte position. This method
        deliberately does not wait: the GUI event loop must remain active while
        QThreads finish.
        """
        self.is_shutting_down = True

        workers = []
        seen = set()
        for group in (self.active_workers, self.waiting_workers, self.zombie_workers):
            for worker in list(group):
                worker_id = id(worker)
                if worker_id not in seen:
                    seen.add(worker_id)
                    workers.append(worker)

        # Stop scheduling before cancel() emits state_changed on queued workers.
        self.active_workers.clear()
        self.waiting_workers.clear()

        for worker in workers:
            try:
                if not Shiboken.isValid(worker):
                    continue

                is_running = worker.isRunning()
                if is_running:
                    if worker not in self.shutdown_workers:
                        self.shutdown_workers.append(worker)
                    if worker not in self.zombie_workers:
                        self.zombie_workers.append(worker)

                    # Suppress normal completion handling while the application
                    # is exiting, but preserve one cleanup callback and deletion.
                    self._disconnect_worker_slot_if_connected(
                        worker,
                        "finished",
                        self.on_worker_finished,
                        "_ahs_download_manager_finished_connected",
                    )
                    self._connect_worker_slot_once(
                        worker,
                        "finished",
                        self._on_worker_finished_cleanup,
                        "_ahs_download_manager_cleanup_connected",
                    )
                    self._connect_worker_slot_once(
                        worker,
                        "finished",
                        worker.deleteLater,
                        "_ahs_download_manager_delete_later_connected",
                    )

                worker.cancel(preserve_partial_files=preserve_partial_files)
            except (RuntimeError, TypeError):
                # The Qt wrapper may already have been deleted during teardown.
                continue

    def _on_worker_finished_cleanup(self):
        self._on_worker_finished_cleanup_for(self.sender())

    def _on_worker_finished_cleanup_for(self, worker):
        if worker in self.zombie_workers:
            self.zombie_workers.remove(worker)
        if worker in self.shutdown_workers:
            self.shutdown_workers.remove(worker)

    def has_running_workers(self):
        """Return whether any worker retained for shutdown is still running."""
        running_workers = []
        for worker in list(self.shutdown_workers):
            try:
                if not Shiboken.isValid(worker):
                    self._on_worker_finished_cleanup_for(worker)
                    continue

                # isRunning() becomes false as the thread finishes its run
                # function; wait(0) also confirms native thread termination
                # without blocking the GUI event loop.
                if worker.isRunning() or not worker.wait(0):
                    running_workers.append(worker)
                else:
                    self._on_worker_finished_cleanup_for(worker)
            except (RuntimeError, TypeError):
                self._on_worker_finished_cleanup_for(worker)

        self.shutdown_workers[:] = running_workers
        return bool(running_workers)

    def is_path_active(self, path):
        norm_path = os.path.normpath(path)
        for w in self.active_workers + self.waiting_workers:
            w_path = getattr(w, "save_path", None)
            if w_path and os.path.normpath(w_path) == norm_path:
                return True
        return False
