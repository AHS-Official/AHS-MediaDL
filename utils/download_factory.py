"""
download_factory.py
───────────────────
دالة مشتركة لإنشاء DownloadCard + DownloadWorker مع ربط كل الإشارات.
تقلل التكرار في 4 أماكن: search_page.start_download و dialogs.start_download.
"""

from utils.locales import tr


def create_download_card(
    main_app,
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
    """
    Creates a DownloadCard + DownloadWorker, connects all signals,
    and adds the worker to download_manager's queue.

    Returns:
        tuple: (new_card, worker)
    """
    from gui.components.cards import DownloadCard
    from core.downloader import DownloadWorker

    # 1. Create the card
    new_card = DownloadCard(title, thumbnail_pixmap, save_path)
    new_card.url = url
    new_card.format_code = format_code
    new_card.sub_lang = sub_lang
    new_card.is_playlist_sub = is_playlist_sub
    new_card.media_type = media_type
    new_card.duration = duration
    new_card.thumbnail_url = thumbnail_url

    main_app.cards_layout.insertWidget(0, new_card)

    # 2. Create and connect the worker
    worker = DownloadWorker(
        url, format_code, save_path,
        sub_lang=sub_lang,
        is_playlist_sub=is_playlist_sub,
        thumbnail_url=thumbnail_url,
    )
    new_card.attach_worker(worker)

    # 3. Connect reload button
    new_card.btn_reload.clicked.connect(
        lambda checked=False, c=new_card, u=url, f=format_code, s=save_path, sb=sub_lang, ips=is_playlist_sub, thumb=thumbnail_url:
        main_app.download_manager.reload_download(c, u, f, s, sb, ips, thumb)
    )

    # 4. Add to download queue
    main_app.download_manager.add_worker(worker)
    new_card.update_status(tr("status_waiting_queue", "⏳ Waiting in queue..."))

    return new_card, worker