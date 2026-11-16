"""Shared application logger.

Handlers are configured once by :mod:`app.logging_config` from the process
entry point. Modules may import this logger without creating file handlers or
performing filesystem I/O during import.
"""

import logging

logger = logging.getLogger("AHS-MediaDL")
logger.setLevel(logging.WARNING)
logger.propagate = True
