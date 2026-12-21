"""Coordinate URL inspection workers without coupling the workflow to UI widgets."""

from gui.workers.yt_dlp_workers import InspectWorker


class InspectionWorkflowController:
    """Own the lifecycle of one active URL or multi-URL inspection worker."""

    _SIGNAL_NAMES = (
        "result_signal",
        "playlist_signal",
        "error_signal",
        "thumbnail_signal",
    )

    def __init__(
        self,
        settings,
        *,
        inspect_result_callback,
        inspect_playlist_callback,
        inspect_error_callback,
        inspect_thumbnail_callback,
    ):
        self.settings = settings
        self._inspect_callbacks = (
            inspect_result_callback,
            inspect_playlist_callback,
            inspect_error_callback,
            inspect_thumbnail_callback,
        )
        self.inspect_worker = None

    @staticmethod
    def _disconnect_worker_signals(worker):
        for signal_name in InspectionWorkflowController._SIGNAL_NAMES:
            signal = getattr(worker, signal_name, None)
            if signal is None:
                continue
            try:
                signal.disconnect()
            except (TypeError, RuntimeError):
                pass

    def _cancel_active_worker(self):
        worker = self.inspect_worker
        if worker is None:
            return

        self._disconnect_worker_signals(worker)
        cancel = getattr(worker, "cancel", None)
        if callable(cancel):
            cancel()
        self.inspect_worker = None

    def cancel_active_workers(self):
        """Request cancellation and detach callbacks from the active inspection worker."""
        self._cancel_active_worker()

    @staticmethod
    def _release_finished_worker(controller, worker):
        if controller.inspect_worker is worker:
            controller.inspect_worker = None

    def start_inspection(self, url):
        """Start inspecting one URL or a batch of URLs."""
        self._cancel_active_worker()
        worker = InspectWorker(url, settings=self.settings)
        result_callback, playlist_callback, error_callback, thumbnail_callback = (
            self._inspect_callbacks
        )
        worker.result_signal.connect(result_callback)
        worker.playlist_signal.connect(playlist_callback)
        worker.error_signal.connect(error_callback)
        worker.thumbnail_signal.connect(thumbnail_callback)
        worker.finished.connect(
            lambda current=worker: self._release_finished_worker(self, current)
        )
        worker.finished.connect(worker.deleteLater)
        self.inspect_worker = worker
        worker.start()
        return worker
