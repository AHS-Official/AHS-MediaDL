"""Shared pytest fixtures for the Qt-based test suite."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp():
    """Create one GUI application instance for widget, thread, and signal tests."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app
