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
    network_paused = pyqtSignal()
    network_resumed = pyqtSignal()

    def __init__(self, settings_manager, network_manager):
        super().__init__()
        self.settings = settings_manager
        self.network = network_manager
        self.active_workers = []
        self.waiting_workers = []
        self.zombie_workers = []
        self.is_paused_by_network = False
        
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

    def restart_download(self, old_worker, url, format_code, save_path, sub_lang=None, is_playlist_sub=False):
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
            _safe_disconnect(old_worker.status_signal)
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

        worker = DownloadWorker(url, format_code, save_path, sub_lang, is_playlist_sub)
        self._track_worker(worker)
        self.waiting_workers.insert(0, worker)
        self.process_queue()
        return worker

    def reload_download(self, card, url, format_code, save_path, sub_lang=None, is_playlist_sub=False):
        """
        Delegates UI reset to the card and restarts the underlying worker.
        Maintains backwards compatibility with existing UI callers.
        """
        if hasattr(card, "reset_for_retry"):
            card.reset_for_retry()
        else:
            card.status_label.setText(tr("status_waiting_queue", "⏳ Waiting in queue..."))
            card.p_bar.setValue(0)
            card.btn_reload.hide()
            card.btn_open.hide()
            card.btn_pause.setToolTip(tr("tooltip_pause", "Pause"))
            card.btn_pause.show()
            card.btn_cancel.show()

        old_worker = getattr(card, 'worker', None)
        worker = self.restart_download(old_worker, url, format_code, save_path, sub_lang, is_playlist_sub)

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
        if start_immediately:
            self.process_queue()

    def process_queue(self):
        if self.is_paused_by_network:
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
        is_conn_err = getattr(worker, 'is_connection_error', False)
        
        self.remove_worker(worker)
        self.download_finished.emit(worker)
        
        if is_conn_err:
            if not self.network.is_internet_available():
                self.is_paused_by_network = True
                self.network.is_connected = False
                self.network.start_polling(5000)
                self.network_paused.emit()
                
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
        self.process_queue()

    def cancel_all(self):
        for worker in list(self.active_workers):
            try:
                if not sip.isdeleted(worker) and worker.isRunning():
                    worker.cancel()
                    try:
                        worker.finished.disconnect()
                    except Exception:
                        pass
                    self.zombie_workers.append(worker)
                    worker.finished.connect(self._on_worker_finished_cleanup)
                    worker.finished.connect(worker.deleteLater)
            except Exception:
                pass
        self.active_workers.clear()
        self.waiting_workers.clear()

    def _on_worker_finished_cleanup(self):
        worker = self.sender()
        if worker in self.zombie_workers:
            self.zombie_workers.remove(worker)

    def is_path_active(self, path):
        norm_path = os.path.normpath(path)
        for w in self.active_workers + self.waiting_workers:
            w_path = getattr(w, 'save_path', None)
            if w_path and os.path.normpath(w_path) == norm_path:
                return True
        return False