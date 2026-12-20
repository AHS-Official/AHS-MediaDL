"""AHS-MediaDL - Main entry point."""

import logging
import sys

from app.logging_config import configure_logging


def _setup_early_logging() -> None:
    """Configure the application's single logging pipeline before startup."""
    configure_logging()


def _install_excepthook() -> None:
    """Logs uncaught exceptions instead of losing them silently."""
    log = logging.getLogger("ahsd.excepthook")

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        log.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_tb))
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def main() -> int:
    """Main entry point for AHS-MediaDL."""
    _setup_early_logging()
    _install_excepthook()

    log = logging.getLogger("ahsd.main")
    log.info("=" * 60)
    log.info("AHS-MediaDL starting (Python %s)", sys.version.split()[0])
    log.info("=" * 60)

    try:
        from app.bootstrap import run_main_app_mode

        run_main_app_mode()
        return 0
    except SystemExit:
        raise
    except Exception:
        log.exception("Fatal error during application startup")
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance():
                QMessageBox.critical(
                    None,
                    "AHS-MediaDL - Fatal Error",
                    "An unexpected error occurred during startup.\n"
                    "Details have been written to logs/app_errors.log",
                )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
