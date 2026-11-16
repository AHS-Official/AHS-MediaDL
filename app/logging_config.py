"""Central logging configuration for AHS-MediaDL.

This module deliberately uses only the Python standard library so logging can
be initialized before importing Qt or the rest of the application.
"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


_LOGGER_CONFIGURED_ATTRIBUTE = "_ahsd_logging_configured"
_LOG_FILE_ATTRIBUTE = "_ahsd_log_file"
_MANAGED_HANDLER_ATTRIBUTE = "_ahsd_managed_handler"
_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_MAX_LOG_BYTES = 5 * 1024 * 1024
_BACKUP_COUNT = 2


def _get_application_data_directory() -> Path:
    """Return the same writable data directory used by the application."""
    is_compiled = (
        getattr(sys, "frozen", False)
        or hasattr(sys, "__compiled__")
        or "__compiled__" in globals()
    )
    if not is_compiled:
        return Path(__file__).resolve().parents[1]

    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", str(Path.home()))) / "AHS-MediaDL"
    return Path.home() / ".local" / "share" / "AHS-MediaDL"


def configure_logging(log_directory: str | os.PathLike[str] | None = None) -> Path | None:
    """Install one console handler and one rotating file handler on root.

    The function is safe to call more than once. If the log directory or file
    cannot be created, console logging remains available.

    Args:
        log_directory: Optional directory override, primarily useful for tests.

    Returns:
        The configured log-file path, or ``None`` when file logging is unavailable.
    """
    root_logger = logging.getLogger()
    if getattr(root_logger, _LOGGER_CONFIGURED_ATTRIBUTE, False):
        configured_path = getattr(root_logger, _LOG_FILE_ATTRIBUTE, None)
        return Path(configured_path) if configured_path else None

    formatter = logging.Formatter(_LOG_FORMAT)
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.INFO)
    stream_handler.setFormatter(formatter)
    setattr(stream_handler, _MANAGED_HANDLER_ATTRIBUTE, True)
    root_logger.addHandler(stream_handler)

    log_file: Path | None = None
    try:
        directory = (
            Path(log_directory)
            if log_directory is not None
            else _get_application_data_directory() / "logs"
        )
        directory.mkdir(parents=True, exist_ok=True)
        log_file = directory / "app_errors.log"
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=_MAX_LOG_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        setattr(file_handler, _MANAGED_HANDLER_ATTRIBUTE, True)
        root_logger.addHandler(file_handler)
    except OSError as exc:
        root_logger.warning("File logging is unavailable; using console logging only: %s", exc)
        log_file = None

    root_logger.setLevel(logging.INFO)
    setattr(root_logger, _LOGGER_CONFIGURED_ATTRIBUTE, True)
    setattr(root_logger, _LOG_FILE_ATTRIBUTE, str(log_file) if log_file else None)
    return log_file
