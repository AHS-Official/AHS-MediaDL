"""Shared pytest fixtures for the Qt-based test suite."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication


@pytest.fixture(scope="session")
def qapp():
    """Create one application instance for tests that use Qt threads/signals."""
    app = QCoreApplication.instance()
    if app is None:
        app = QCoreApplication([])
    return app
