"""Qt runnable dedicated to loading playlist-item thumbnails."""

import urllib.request

from PySide6.QtCore import QObject, QRunnable, Signal

from services.thumbnail_service import fetch_thumbnail_bytes, normalize_thumbnail_url
from utils.logger import logger


class ThumbnailRunnableSignals(QObject):
    thumb_loaded = Signal(int, bytes)
    thumb_finished = Signal(int)


class ThumbnailRunnable(QRunnable):
    """Download one thumbnail and emit completion signals for its queue slot."""

    def __init__(self, index, thumbnail_url):
        super().__init__()
        self.setAutoDelete(False)
        self.index = index
        self.thumbnail_url = thumbnail_url
        self.signals = ThumbnailRunnableSignals()

    def run(self):
        try:
            url = normalize_thumbnail_url(
                self.thumbnail_url,
                fallback_video_id=self.thumbnail_url,
            )
            if not url:
                return
            data = fetch_thumbnail_bytes(
                url,
                timeout=10,
                opener=urllib.request.urlopen,
            )
            self.signals.thumb_loaded.emit(self.index, data)
        except Exception as error:
            logger.warning("Thumbnail error for %s: %s", self.thumbnail_url, error)
        finally:
            self.signals.thumb_finished.emit(self.index)
