"""Shared inspection-worker lifecycle helpers for selection dialogs."""


_INSPECTION_SIGNAL_NAMES = (
    "result_signal",
    "playlist_signal",
    "error_signal",
    "thumbnail_signal",
)


def start_inspection_worker(dialog, *, on_result, on_playlist):
    """Create and start an InspectWorker using handlers supplied by the dialog."""
    from gui.workers.yt_dlp_workers import InspectWorker

    worker = InspectWorker(dialog.url, settings=dialog.main_app.settings_manager)
    worker.result_signal.connect(on_result)
    worker.playlist_signal.connect(on_playlist)
    worker.error_signal.connect(dialog.on_inspect_error)
    worker.thumbnail_signal.connect(dialog.on_inspect_thumbnail_loaded)
    worker.finished.connect(worker.deleteLater)
    dialog.inspect_worker = worker
    worker.start()
    return worker


def show_inspection_error(dialog, error_message):
    """Switch the dialog from its loading/content view to the error view."""
    dialog.loading_widget.hide()
    dialog.scroll_area.hide()
    dialog.error_lbl.setText(error_message)
    dialog.error_widget.show()
    dialog.center_on_parent()


def center_dialog_on_parent(dialog):
    """Center a selection dialog over its parent window when available."""
    top_level = dialog.window()
    if dialog.parentWidget():
        top_level = dialog.parentWidget().window()
    if top_level:
        parent_geometry = top_level.geometry()
        dialog_geometry = dialog.geometry()
        x = parent_geometry.x() + (
            parent_geometry.width() - dialog_geometry.width()
        ) // 2
        y = parent_geometry.y() + (
            parent_geometry.height() - dialog_geometry.height()
        ) // 2
        dialog.move(x, y)


def cancel_inspection_worker(dialog):
    """Request inspection cancellation and disconnect callbacks while it runs."""
    worker = getattr(dialog, "inspect_worker", None)
    if worker is None:
        return

    try:
        if hasattr(worker, "cancel"):
            worker.cancel()
        if worker.isRunning():
            for signal_name in _INSPECTION_SIGNAL_NAMES:
                signal = getattr(worker, signal_name, None)
                if signal:
                    try:
                        signal.disconnect()
                    except Exception:
                        pass
    except (RuntimeError, ReferenceError):
        pass
    except Exception:
        pass
    dialog.inspect_worker = None
