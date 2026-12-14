"""Backward-compatible imports for the pre-refactor application module.

New code should import UI components from :mod:`ahs_mediadl.ui`.
"""

from .ui.add_dialog import AddDialog
from .ui.main_window import MainWindow
from .ui.downloader_app import DownloaderApp

__all__ = ["AddDialog", "MainWindow", "DownloaderApp"]
