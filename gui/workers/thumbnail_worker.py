"""Qt runnable dedicated to loading playlist-item thumbnails."""

import urllib.request

from PySide6.QtCore import QObject, QRunnable, Signal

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
            if not self.thumbnail_url:
                return
            url = self.thumbnail_url
            if url.startswith("//"):
                url = f"https:{url}"
            elif not url.startswith("http"):
                url = f"https://img.youtube.com/vi/{self.thumbnail_url}/hqdefault.jpg"
            headers = {"User-Agent": "Mozilla/5.0"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as response:
                data = response.read()
                self.signals.thumb_loaded.emit(self.index, data)
        except Exception as error:
            logger.warning("Thumbnail error for %s: %s", self.thumbnail_url, error)
        finally:
            self.signals.thumb_finished.emit(self.index)
