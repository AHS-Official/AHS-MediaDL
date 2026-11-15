import os
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6 import sip
from core.downloader import DownloadWorker
from utils.locales import tr
from utils.download_queue import take_next_startable_worker

class DownloadManager(QObject):
    queue_updated = pyqtSignal()
    download_finished = pyqtSignal(object) # worker
    download_started = pyqtSignal(object) # worker
    worker_added = pyqtSignal(object) # worker
    network_paused = pyqtSignal()
    network_resumed = pyqtSignal()

    def __init__(self, settings_manager, network_manager):
        super().__init__()
        self.settings = settings_manager
        self.network = network_manager
        self.active_workers = []
        self.waiting_workers = []
        self.zombie_workers = []
        self.shutdown_workers = []
        self.is_paused_by_network = False
        self.is_shutting_down = False
        self._connection_check_pending = False
        
        self.update_max_concurrent()
        
        self.network.connection_restored.connect(self._on_connection_restored)
        self.network.connection_lost.connect(self._on_connection_lost)

    def update_max_concurrent(self):
        c_type = self.settings.get("concurrent_type", "3")
        if c_type == "custom":
            self.max_concurrent = self.settings.get("custom_concurrent_value", 3)
        else:
            try:
                self.max_concurrent = int(c_type)
            except Exception:
                self.max_concurrent = 3

    def restart_download(self, old_worker, url, format_code, save_path, sub_lang=None, is_playlist_sub=False, thumbnail_url=None):
        """
        Safely cancels and detaches old_worker, creates a new DownloadWorker,
        and enqueues it at the top of waiting_workers.
        Returns the new DownloadWorker instance.
        """
        if old_worker and not sip.isdeleted(old_worker):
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
            try:
                if old_worker.isRunning():
                    old_worker.cancel()
                    self.zombie_workers.append(old_worker)
                    old_worker.finished.connect(self._on_worker_finished_cleanup)
                    old_worker.finished.connect(old_worker.deleteLater)
                else:
                    old_worker.deleteLater()
            except RuntimeError:
                pass

        worker = DownloadWorker(
            url, format_code, save_path, sub_lang, is_playlist_sub,
            thumbnail_url=thumbnail_url, settings=self.settings,
        )
        self._track_worker(worker)
        self.waiting_workers.insert(0, worker)
        self.worker_added.emit(worker)
        self.process_queue()
        return worker

    def reload_download(self, card, url, format_code, save_path, sub_lang=None, is_playlist_sub=False, thumbnail_url=None):
        """
        Delegates UI reset to the card and restarts the underlying worker.
        Maintains backwards compatibility with existing UI callers.
        """
        if hasattr(card, "reset_for_retry"):
            card.reset_for_retry()
        else:
            card.status_label.setText(tr("status_waiting_queue"))
            card.p_bar.setValue(0)
            card.btn_reload.hide()
            card.btn_open.hide()
            card.btn_pause.setToolTip(tr("tooltip_pause"))
            card.btn_pause.show()
            card.btn_cancel.show()

        old_worker = getattr(card, 'worker', None)
        if thumbnail_url is None:
            thumbnail_url = getattr(card, "thumbnail_url", None)
        worker = self.restart_download(old_worker, url, format_code, save_path, sub_lang, is_playlist_sub, thumbnail_url)

        if hasattr(card, "attach_worker"):
            card.attach_worker(worker)
        else:
            worker.progress_signal.connect(card.update_progress)
            worker.status_signal.connect(card.update_status)
            worker.finished_signal.connect(card.set_save_path)
            card.set_worker(worker)

        return worker

    def _track_worker(self, worker):
        """Connect a worker's state changes to queue scheduling exactly once."""
        state_signal = getattr(worker, "state_changed", None)
        if state_signal is None:
            return

        try:
            state_signal.disconnect(self._on_worker_state_changed)
        except (TypeError, RuntimeError):
            pass

        try:
            state_signal.connect(self._on_worker_state_changed)
        except (TypeError, RuntimeError):
            pass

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
                is_running = not sip.isdeleted(worker) and worker.isRunning()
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
                is_running = not sip.isdeleted(discarded) and discarded.isRunning()
            except (AttributeError, RuntimeError, TypeError):
                is_running = False
            if is_running and discarded not in self.active_workers:
                self.active_workers.append(discarded)

        if worker is not None and getattr(worker, "is_paused", False):
            # Only a network-owned pause may be cleared automatically.
            worker.resume(expected_reason="network")

        return worker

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
            norm_p = os.path.normpath(path)
            for w in self.active_workers + self.waiting_workers:
                w_p = getattr(w, 'save_path', None)
                if w_p and os.path.normpath(w_p) == norm_p:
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

            # Avoid duplicate signal connections when a worker returns from
            # the network-paused queue.
            try:
                worker.finished.disconnect(self.on_worker_finished)
            except (TypeError, RuntimeError):
                pass
            worker.finished.connect(self.on_worker_finished)

            # A network-paused worker is still running inside its pause loop.
            # Resume it, but never call QThread.start() a second time.
            try:
                is_running = worker.isRunning()
            except (AttributeError, RuntimeError):
                is_running = False

            if not is_running:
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

        is_conn_err = getattr(worker, 'is_connection_error', False)
        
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

        if not is_connected:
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
                if sip.isdeleted(worker):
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
                if sip.isdeleted(worker):
                    continue

                is_running = worker.isRunning()
                if is_running:
                    if worker not in self.shutdown_workers:
                        self.shutdown_workers.append(worker)
                    if worker not in self.zombie_workers:
                        self.zombie_workers.append(worker)

                    # Suppress normal completion handling while the application
                    # is exiting, but preserve one cleanup callback and deletion.
                    try:
                        worker.finished.disconnect(self.on_worker_finished)
                    except (TypeError, RuntimeError):
                        pass
                    try:
                        worker.finished.disconnect(self._on_worker_finished_cleanup)
                    except (TypeError, RuntimeError):
                        pass
                    worker.finished.connect(self._on_worker_finished_cleanup)
                    try:
                        worker.finished.disconnect(worker.deleteLater)
                    except (TypeError, RuntimeError):
                        pass
                    worker.finished.connect(worker.deleteLater)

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
                if sip.isdeleted(worker):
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
            w_path = getattr(w, 'save_path', None)
            if w_path and os.path.normpath(w_path) == norm_path:
                return True
        return False