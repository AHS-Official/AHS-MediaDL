"""Own search and URL-inspection workers and their lifecycle."""

from gui.workers.yt_dlp_workers import InspectWorker, SearchWorker


class SearchWorkflowController:
    """Coordinate inspection/search workers without building page widgets."""

    def __init__(
        self,
        settings,
        *,
        inspect_result_callback,
        inspect_playlist_callback,
        inspect_error_callback,
        inspect_thumbnail_callback,
        search_results_controller=None,
    ):
        self.settings = settings
        self._inspect_callbacks = (
            inspect_result_callback,
            inspect_playlist_callback,
            inspect_error_callback,
            inspect_thumbnail_callback,
        )
        self.search_results_controller = search_results_controller
        self.inspect_worker = None
        self.search_worker = None
        self.current_query = ""
        self.video_offset = 1
        self.playlist_offset = 1

    @staticmethod
    def _disconnect_worker_signals(worker, signal_names):
        for signal_name in signal_names:
            signal = getattr(worker, signal_name, None)
            if signal is None:
                continue
            try:
                signal.disconnect()
            except (TypeError, RuntimeError):
                pass

    def _cancel_worker(self, attribute, signal_names):
        worker = getattr(self, attribute)
        if worker is None:
            return

        self._disconnect_worker_signals(worker, signal_names)
        if attribute == "search_worker" and self.search_results_controller is not None:
            try:
                worker.finished.disconnect(self.search_results_controller.on_search_finished)
            except (TypeError, RuntimeError):
                pass

        cancel = getattr(worker, "cancel", None)
        if callable(cancel):
            cancel()
        setattr(self, attribute, None)

    def cancel_active_workers(self):
        """Request cancellation and detach callbacks from active workers."""
        self._cancel_worker(
            "search_worker",
            ("results_signal", "error_signal"),
        )
        self._cancel_worker(
            "inspect_worker",
            ("result_signal", "playlist_signal", "error_signal", "thumbnail_signal"),
        )

    @staticmethod
    def _release_finished_worker(controller, attribute, worker):
        if getattr(controller, attribute) is worker:
            setattr(controller, attribute, None)

    def start_inspection(self, url):
        """Start inspecting a URL or a batch of URLs."""
        self._cancel_worker(
            "inspect_worker",
            ("result_signal", "playlist_signal", "error_signal", "thumbnail_signal"),
        )
        worker = InspectWorker(url, settings=self.settings)
        result_callback, playlist_callback, error_callback, thumbnail_callback = (
            self._inspect_callbacks
        )
        worker.result_signal.connect(result_callback)
        worker.playlist_signal.connect(playlist_callback)
        worker.error_signal.connect(error_callback)
        worker.thumbnail_signal.connect(thumbnail_callback)
        worker.finished.connect(
            lambda current=worker: self._release_finished_worker(self, "inspect_worker", current)
        )
        worker.finished.connect(worker.deleteLater)
        self.inspect_worker = worker
        worker.start()
        return worker

    def start_search(self, query=None, *, append=False):
        """Start a new search or fetch the next page of existing results."""
        if self.search_results_controller is None:
            return None
        if append:
            if not self.current_query:
                return None
            self.video_offset += 10
            self.playlist_offset += 5
            result_callback = self.search_results_controller.on_load_more_success
        else:
            query = (query or "").strip()
            if not query:
                return None
            self.current_query = query
            self.video_offset = 1
            self.playlist_offset = 1
            result_callback = self.search_results_controller.on_search_success

        worker = SearchWorker(
            self.current_query,
            self.video_offset,
            self.playlist_offset,
            settings=self.settings,
        )
        worker.results_signal.connect(result_callback)
        worker.error_signal.connect(self.search_results_controller.on_search_error)
        worker.finished.connect(self.search_results_controller.on_search_finished)
        worker.finished.connect(
            lambda current=worker: self._release_finished_worker(self, "search_worker", current)
        )
        worker.finished.connect(worker.deleteLater)
        self.search_worker = worker
        worker.start()
        return worker
