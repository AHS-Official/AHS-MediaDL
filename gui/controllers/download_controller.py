"""GUI orchestration for creating and completing download workflows."""

import hashlib
import os
from datetime import datetime

from PySide6.QtCore import QObject, Signal, Slot

from utils.locales import tr
from utils.logger import logger
from utils.paths import get_data_path


class DownloadController(QObject):
    """Coordinate download cards, history persistence and queue workflows."""

    terminal_state_requested = Signal(object, object, str)

    def __init__(self, main_app):
        super().__init__()
        self.main_app = main_app
        self.terminal_state_requested.connect(self._record_terminal_download_state)

    def create_download_card(
        self,
        url,
        title,
        format_code,
        save_path,
        sub_lang=None,
        is_playlist_sub=False,
        media_type="video",
        duration="00:00",
        thumbnail_pixmap=None,
        thumbnail_url=None,
        download_options=None,
    ):
        """Create a download card and worker, connect them, and enqueue the worker."""
        from gui.components.cards import DownloadCard
        from gui.workers.download_worker import DownloadWorker

        main_app = self.main_app

        card = DownloadCard(
            title, thumbnail_pixmap, save_path, theme_manager=main_app.theme_manager
        )
        card.url = url
        card.format_code = format_code
        card.sub_lang = sub_lang
        card.is_playlist_sub = is_playlist_sub
        card.media_type = media_type
        card.duration = duration
        card.thumbnail_url = thumbnail_url
        card.download_options = (
            dict(download_options) if download_options is not None else None
        )

        main_app.cards_layout.insertWidget(0, card)

        worker_kwargs = {
            "sub_lang": sub_lang,
            "is_playlist_sub": is_playlist_sub,
            "thumbnail_url": thumbnail_url,
            "settings": main_app.settings_manager,
        }
        if download_options is not None:
            worker_kwargs["download_options"] = dict(download_options)
        worker = DownloadWorker(url, format_code, save_path, **worker_kwargs)
        card.attach_worker(worker)
        self._connect_completion_handling(card)
        self._connect_terminal_state_handling(card, worker)

        card.btn_reload.clicked.connect(
            lambda checked=False, c=card, u=url, f=format_code, s=save_path,
            sb=sub_lang, ips=is_playlist_sub, thumb=thumbnail_url,
            options=card.download_options: self.reload_download(
                c, u, f, s, sb, ips, thumb, options
            )
        )

        main_app.download_manager.add_worker(worker)
        card.update_status(tr("status_waiting_queue"))
        return card, worker

    def _connect_completion_handling(self, card):
        """Handle the card's completion event in the GUI thread."""
        completion_signal = getattr(card, "completion_reached", None)
        if completion_signal is None:
            return
        completion_signal.connect(
            lambda current_card=card: self._handle_card_completed(current_card)
        )

    def _handle_card_completed(self, card):
        """Run application side effects once for the card's current worker."""
        worker = getattr(card, "worker", None)
        if worker is None or getattr(worker, "_completion_recorded", False):
            return

        worker._completion_recorded = True
        self._record_completed_download(card, worker)

    def _connect_terminal_state_handling(self, card, worker):
        """Queue failed/cancelled history writes onto the controller's GUI thread."""
        state_signal = getattr(worker, "download_state_changed", None)
        if state_signal is None:
            return
        state_signal.connect(
            lambda state, current_card=card, current_worker=worker:
                self.terminal_state_requested.emit(
                    current_card, current_worker, str(state)
                )
        )

    def _persist_history_entry(
        self,
        history_manager,
        *,
        title,
        duration,
        size_text,
        url,
        media_type,
        thumbnail_path,
        save_path,
        status="completed",
        error_message="",
    ):
        """Persist one history record and mirror it into the visible history page."""
        history_kwargs = {}
        if status != "completed" or error_message:
            history_kwargs = {"status": status, "error_message": error_message}

        row_id = history_manager.add_to_history(
            title,
            duration,
            size_text,
            url,
            media_type,
            thumb_path=thumbnail_path,
            save_path=save_path,
            **history_kwargs,
        )
        history_page = getattr(self.main_app, "page_history", None)
        if history_page is None:
            return None

        history_page.add_history_item(
            {
                "id": row_id,
                "title": title,
                "url": url,
                "type": media_type,
                "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "thumb_path": thumbnail_path,
                "save_path": save_path,
                "duration": duration,
                "size": size_text,
                "status": status,
                "error_message": error_message,
            }
        )
        return history_page

    @Slot(object, object, str)
    def _record_terminal_download_state(self, card, worker, state):
        """Persist one failed or cancelled attempt without touching the UI from a worker thread."""
        if state not in {"failed", "cancelled"}:
            return
        if getattr(worker, "_history_terminal_recorded", False):
            return
        worker._history_terminal_recorded = True

        main_app = self.main_app
        history_manager = getattr(main_app, "history_manager", None)
        if history_manager is None:
            return

        save_path = getattr(worker, "save_path", "") or getattr(card, "save_path", "")
        url = getattr(card, "url", None) or getattr(worker, "url", "N/A")
        title_label = getattr(card, "title_label", None)
        title = getattr(title_label, "_full_text", None)
        if title is None and title_label is not None:
            title = title_label.text()
        title = title or tr("unknown_title")
        duration = getattr(card, "duration", "00:00")
        media_type = getattr(card, "media_type", "video")
        error_message = getattr(worker, "error_message", "") or ""

        try:
            size_bytes = (
                os.path.getsize(save_path)
                if save_path and os.path.isfile(save_path)
                else 0
            )
            size_mb = size_bytes / (1024 * 1024)
            size_text = f"{size_bytes / 1024:.1f} KB" if size_mb < 1 else f"{size_mb:.1f} MB"
            thumbnail_path = self._save_completion_thumbnail(card, url)
            self._persist_history_entry(
                history_manager,
                title=title,
                duration=duration,
                size_text=size_text,
                url=url,
                media_type=media_type,
                thumbnail_path=thumbnail_path,
                save_path=save_path,
                status=state,
                error_message=error_message,
            )
        except Exception as error:
            logger.warning("Error recording terminal download attempt: %s", error)

    def _record_completed_download(self, card, worker):
        """Persist completion details and notify the user outside the card widget."""
        main_app = self.main_app
        save_path = getattr(worker, "save_path", "") or getattr(card, "save_path", "")
        url = getattr(card, "url", None) or getattr(worker, "url", "N/A")
        title_label = getattr(card, "title_label", None)
        title = getattr(title_label, "_full_text", None)
        if title is None and title_label is not None:
            title = title_label.text()
        title = title or tr("unknown_title")
        duration = getattr(card, "duration", "00:00")
        media_type = getattr(card, "media_type", "video")

        try:
            size_bytes = (
                os.path.getsize(save_path) if save_path and os.path.exists(save_path) else 0
            )
            size_mb = size_bytes / (1024 * 1024)
            size_text = f"{size_bytes / 1024:.1f} KB" if size_mb < 1 else f"{size_mb:.1f} MB"
            set_completed_size = getattr(card, "set_completed_size", None)
            if callable(set_completed_size):
                set_completed_size(size_text)

            thumbnail_path = self._save_completion_thumbnail(card, url)
            history_manager = getattr(main_app, "history_manager", None)
            if history_manager is None:
                return

            history_page = self._persist_history_entry(
                history_manager,
                title=title,
                duration=duration,
                size_text=size_text,
                url=url,
                media_type=media_type,
                thumbnail_path=thumbnail_path,
                save_path=save_path,
            )
            if history_page is not None:
                show_notification = getattr(main_app, "show_notification", None)
                if callable(show_notification):
                    show_notification(tr("status_done"), title, card.thumb_label.pixmap())
        except Exception as error:
            logger.warning("Error recording completed download: %s", error)

    @staticmethod
    def _save_completion_thumbnail(card, url):
        """Save the card thumbnail for the history entry when one is available."""
        if not getattr(card, "has_real_thumbnail", False):
            return ""

        thumbnail_label = getattr(card, "thumb_label", None)
        pixmap = thumbnail_label.pixmap() if thumbnail_label is not None else None
        if pixmap is None or pixmap.isNull():
            return ""

        thumbnail_dir = get_data_path(os.path.join("data", "thumbnails"))
        os.makedirs(thumbnail_dir, exist_ok=True)
        url_hash = hashlib.md5(url.encode("utf-8")).hexdigest()
        thumbnail_path = os.path.join(thumbnail_dir, f"{url_hash}.png")
        return thumbnail_path if pixmap.save(thumbnail_path, "PNG") else ""

    def reload_download(
        self,
        card,
        url,
        format_code,
        save_path,
        sub_lang=None,
        is_playlist_sub=False,
        thumbnail_url=None,
        download_options=None,
    ):
        """Reset a download card and ask the manager to restart its worker."""
        card.reset_for_retry()
        old_worker = getattr(card, "worker", None)
        if thumbnail_url is None:
            thumbnail_url = getattr(card, "thumbnail_url", None)

        if download_options is None:
            worker = self.main_app.download_manager.restart_download(
                old_worker,
                url,
                format_code,
                save_path,
                sub_lang,
                is_playlist_sub,
                thumbnail_url,
            )
        else:
            worker = self.main_app.download_manager.restart_download(
                old_worker,
                url,
                format_code,
                save_path,
                sub_lang,
                is_playlist_sub,
                thumbnail_url,
                download_options=dict(download_options),
            )
        card.download_options = (
            dict(download_options) if download_options is not None else None
        )
        card.attach_worker(worker)
        self._connect_terminal_state_handling(card, worker)
        return worker
