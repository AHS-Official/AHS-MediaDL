"""Backward-compatible and versioned persistence adapters."""

from .config_store import ConfigStore
from .history_store import HistoryStore
from .json_store import load_config, save_config, load_history, save_history
from .queue_store import QueueStore

__all__ = [
    "ConfigStore",
    "HistoryStore",
    "QueueStore",
    "load_config",
    "save_config",
    "load_history",
    "save_history",
]
