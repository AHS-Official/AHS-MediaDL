"""Search-results presentation and thumbnail-request lifecycle."""

from collections import deque

from PyQt6.QtCore import QObject, QThreadPool, QTimer, Qt, pyqtSlot

from gui.components.search_result_card import SearchResultCard
from services.yt_dlp_service import ThumbnailRunnable
from utils.locales import tr


class SearchThumbnailCallback(QObject):
    """Deliver thumbnail worker signals to the results controller on the GUI thread."""

    def __init__(self, controller, generation, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.generation = generation

    @pyqtSlot(int, bytes)
    def on_loaded(self, index, data):
        self.controller.on_thumbnail_loaded(index, data, self.generation)

    @pyqtSlot(int)
    def on_finished(self, index):
        self.controller.on_thumbnail_finished(index, self.generation)


class SearchResultsController:
    """Manage search-result cards, their UI states, and bounded thumbnail loading."""

    MAX_ACTIVE_THUMBNAIL_REQUESTS = 4

    def __init__(self, page, *, thumbnail_pool=None):
        self.page = page
        self._thumb_generation = 0
        self._thumb_runnables = {}
        self._thumb_queue = deque()
        self._thumbnail_pool = thumbnail_pool or QThreadPool.globalInstance()

    def on_search_success(self, results):
        page = self.page
        self.clear_results()
        page.search_empty_state.hide_loading()
        if not results:
            page.search_empty_state.title_label.setText(tr("search_no_results"))
            if hasattr(page.search_empty_state, "subtitle_label"):
                page.search_empty_state.subtitle_label.setText("")
            page.search_empty_state.show()
            page.load_more_btn.hide()
            return

        page.search_empty_state.hide()
        page.search_scroll_area.show()
        self.append_cards(results)

    def on_load_more_success(self, results):
        if results:
            self.append_cards(results)

    def append_cards(self, results):
        page = self.page
        icon_color = page.main_app.theme_manager.get_theme_color()
        start_index = len(page.search_card_widgets)

        page.load_more_spinner.stop()
        page.search_results_layout.removeWidget(page.load_more_spinner)
        page.load_more_spinner.hide()

        button_index = page.search_results_layout.indexOf(page.load_more_btn)
        insert_index = (
            button_index
            if button_index != -1
            else page.search_results_layout.count()
        )

        for offset, entry in enumerate(results):
            card = SearchResultCard(
                title=entry.get("title"),
                url=entry.get("url"),
                uploader=entry.get("uploader"),
                duration_sec=entry.get("duration"),
                view_count=entry.get("view_count"),
                thumbnail_url=entry.get("thumbnail"),
                download_callback=page.on_search_download_requested,
                is_playlist=entry.get("is_playlist", False),
                parent=page.search_results_container,
                inspect_callback=page.inspect_from_search,
                main_app=page.main_app,
            )
            card.update_icon_colors(icon_color)
            page.search_results_layout.insertWidget(insert_index, card)
            page.search_card_widgets.append(card)
            insert_index += 1

            thumbnail = entry.get("thumbnail") or entry.get("id")
            if thumbnail:
                self._thumb_queue.append(
                    (self._thumb_generation, start_index + offset, thumbnail)
                )

        self.schedule_thumbnails()

        if button_index == -1:
            page.search_results_layout.addWidget(page.load_more_btn)

        page.load_more_btn.show()
        if hasattr(page, "_saved_scroll_val"):
            QTimer.singleShot(
                50,
                lambda: page.search_scroll_area.verticalScrollBar().setValue(
                    page._saved_scroll_val
                ),
            )

    def schedule_thumbnails(self):
        """Keep at most four thumbnail runnables active at the same time."""
        page = self.page
        while (
            self._thumb_queue
            and len(self._thumb_runnables) < self.MAX_ACTIVE_THUMBNAIL_REQUESTS
        ):
            generation, index, thumbnail = self._thumb_queue.popleft()
            if generation != self._thumb_generation:
                continue
            if not 0 <= index < len(page.search_card_widgets):
                continue

            key = (generation, index)
            if key in self._thumb_runnables:
                continue

            runnable = ThumbnailRunnable(index, thumbnail)
            callback = SearchThumbnailCallback(self, generation, page)
            runnable.signals.thumb_loaded.connect(callback.on_loaded)
            runnable.signals.thumb_finished.connect(callback.on_finished)
            self._thumb_runnables[key] = (runnable, callback)
            self._thumbnail_pool.start(runnable)

    def on_thumbnail_loaded(self, index, data, generation):
        if generation == self._thumb_generation:
            self.update_card_thumbnail(index, data)

    def on_thumbnail_finished(self, index, generation):
        """Release completed runnables and refill their available worker slots."""
        active = self._thumb_runnables.pop((generation, index), None)
        if active:
            active[1].deleteLater()
        self.schedule_thumbnails()

    def invalidate_thumbnails(self):
        """Discard queued work while retaining references to in-flight runnables."""
        self._thumb_generation += 1
        self._thumb_queue.clear()

    def on_search_error(self, error_message):
        page = self.page
        page.load_more_spinner.stop()
        page.search_results_layout.removeWidget(page.load_more_spinner)
        page.load_more_spinner.hide()
        if not page.search_card_widgets:
            page.search_empty_state.hide_loading()
            page.search_empty_state.title_label.setText(
                tr("status_error_prefix") + tr("status_error_conn")
            )
            if hasattr(page.search_empty_state, "subtitle_label"):
                page.search_empty_state.subtitle_label.setText(error_message)
            page.search_empty_state.show()
            page.load_more_btn.hide()
        else:
            page.load_more_btn.show()

    def on_search_finished(self):
        page = self.page
        page.url_input.setEnabled(True)
        page.inspect_btn.setEnabled(True)
        page.search_empty_state.hide_loading()
        page.search_worker = None

    def update_card_thumbnail(self, index, data):
        page = self.page
        if 0 <= index < len(page.search_card_widgets):
            page.search_card_widgets[index].update_thumbnail(data)

    def clear_results(self):
        page = self.page
        page.search_results_layout.removeWidget(page.load_more_btn)
        page.search_results_layout.removeWidget(page.load_more_spinner)

        while page.search_results_layout.count():
            item = page.search_results_layout.takeAt(0)
            widget = item.widget()
            if widget:
                if widget not in (page.load_more_btn, page.load_more_spinner):
                    widget.deleteLater()
            elif item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0)
                    if child.widget() and child.widget() not in (
                        page.load_more_btn,
                        page.load_more_spinner,
                    ):
                        child.widget().deleteLater()

        page.search_card_widgets.clear()
        self.invalidate_thumbnails()
        page.load_more_btn.hide()
        page.load_more_spinner.hide()
