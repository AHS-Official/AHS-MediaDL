"""Public card-widget exports.

The implementations live in focused modules; this module preserves the
existing import path used by the application and external integrations.
"""

from gui.components.download_card import DownloadCard
from gui.components.history_card import HistoryCard
from gui.components.search_result_card import SearchResultCard

__all__ = ["DownloadCard", "HistoryCard", "SearchResultCard"]
