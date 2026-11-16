"""GUI orchestration for creating download cards and their workers."""

from utils.locales import tr


class DownloadController:
    """Coordinate the UI card, worker and download queue for a new download."""

    def __init__(self, main_app):
        self.main_app = main_app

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
    ):
        """Create a download card and worker, connect them, and enqueue the worker."""
        from gui.components.cards import DownloadCard
        from gui.workers.download_worker import DownloadWorker

        main_app = self.main_app

        card = DownloadCard(title, thumbnail_pixmap, save_path, theme_manager=main_app.theme_manager)
        card.url = url
        card.format_code = format_code
        card.sub_lang = sub_lang
        card.is_playlist_sub = is_playlist_sub
        card.media_type = media_type
        card.duration = duration
        card.thumbnail_url = thumbnail_url

        main_app.cards_layout.insertWidget(0, card)

        worker = DownloadWorker(
            url,
            format_code,
            save_path,
            sub_lang=sub_lang,
            is_playlist_sub=is_playlist_sub,
            thumbnail_url=thumbnail_url,
            settings=main_app.settings_manager,
        )
        card.attach_worker(worker)

        card.btn_reload.clicked.connect(
            lambda checked=False, c=card, u=url, f=format_code, s=save_path, sb=sub_lang, ips=is_playlist_sub, thumb=thumbnail_url:
            self.reload_download(c, u, f, s, sb, ips, thumb)
        )

        main_app.download_manager.add_worker(worker)
        card.update_status(tr("status_waiting_queue"))
        return card, worker

    def reload_download(
        self, card, url, format_code, save_path, sub_lang=None,
        is_playlist_sub=False, thumbnail_url=None,
    ):
        """Reset a download card and ask the manager to restart its worker."""
        card.reset_for_retry()
        old_worker = getattr(card, "worker", None)
        if thumbnail_url is None:
            thumbnail_url = getattr(card, "thumbnail_url", None)

        worker = self.main_app.download_manager.restart_download(
            old_worker, url, format_code, save_path, sub_lang,
            is_playlist_sub, thumbnail_url,
        )
        card.attach_worker(worker)
        return worker
