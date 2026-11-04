"""AHS-MediaDL - Main entry point."""
import sys
import logging
from pathlib import Path


def _setup_early_logging() -> None:
    """Sets up logging before any application code runs."""
    try:
        from utils.helpers import get_data_path
        log_dir = Path(get_data_path("logs"))
    except Exception:
        log_dir = Path(__file__).parent / "logs"

    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    log_file = log_dir / "app_errors.log"

    handlers = [logging.StreamHandler()]
    try:
        from logging.handlers import RotatingFileHandler
        handlers.append(
            RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8")
        )
    except Exception:
        pass

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )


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
        from utils.single_instance import run_main_app_mode
        run_main_app_mode()
        return 0
    except SystemExit:
        raise
    except Exception:
        log.exception("Fatal error during application startup")
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox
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