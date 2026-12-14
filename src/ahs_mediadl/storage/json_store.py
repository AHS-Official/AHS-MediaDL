"""Backward-compatible functions used by the existing GTK application.

The UI continues to receive plain dictionaries/lists. On disk, storage is now
versioned and written atomically. Keeping these function names avoids changing
legacy_app.py during Phase 2.
"""

from .config_store import ConfigStore
from .history_store import HistoryStore

_CONFIG_STORE = ConfigStore()
_HISTORY_STORE = HistoryStore()


def load_config():
    return _CONFIG_STORE.load()


def save_config(cfg):
    _CONFIG_STORE.save(cfg)


def load_history():
    return _HISTORY_STORE.load()


def save_history(items):
    _HISTORY_STORE.save(items)


def get_storage_load_errors() -> list[tuple[str, Exception]]:
    """Return read/validation errors recorded by the shared stores."""
    errors: list[tuple[str, Exception]] = []
    if _CONFIG_STORE.load_error is not None:
        errors.append(("configuration", _CONFIG_STORE.load_error))
    if _HISTORY_STORE.load_error is not None:
        errors.append(("history", _HISTORY_STORE.load_error))
    return errors
