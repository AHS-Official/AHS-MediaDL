"""Startup, RTL layout, and local single-instance IPC regression tests."""

from __future__ import annotations

import uuid

import pytest
from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer

from main import configure_layout_direction, forward_to_existing_instance


def unique_server_name():
    return f"ahs_pyside6_test_{uuid.uuid4().hex[:12]}"


def test_layout_direction_can_be_set_to_rtl(qapp):
    direction = configure_layout_direction(qapp, is_ar=True)

    assert direction == Qt.LayoutDirection.RightToLeft
    assert qapp.layoutDirection() == Qt.LayoutDirection.RightToLeft


def test_layout_direction_can_be_set_to_ltr(qapp):
    direction = configure_layout_direction(qapp, is_ar=False)

    assert direction == Qt.LayoutDirection.LeftToRight
    assert qapp.layoutDirection() == Qt.LayoutDirection.LeftToRight


def test_forward_to_existing_instance_sends_startup_url(qapp):
    server_name = unique_server_name()
    server = QLocalServer()
    QLocalServer.removeServer(server_name)

    try:
        assert server.listen(server_name)

        forwarded = forward_to_existing_instance(
            server_name,
            "https://example.invalid/video?x=1",
            timeout_ms=1000,
        )

        assert forwarded is True
        assert server.waitForNewConnection(1000)

        client = server.nextPendingConnection()
        assert client is not None
        assert client.waitForReadyRead(1000)
        assert bytes(client.readAll()) == b"https://example.invalid/video?x=1"
        client.close()
    finally:
        server.close()
        QLocalServer.removeServer(server_name)


def test_forward_to_existing_instance_without_message(qapp):
    server_name = unique_server_name()
    server = QLocalServer()
    QLocalServer.removeServer(server_name)

    try:
        assert server.listen(server_name)
        assert forward_to_existing_instance(
            server_name,
            startup_message=None,
            timeout_ms=1000,
        )
        assert server.waitForNewConnection(1000)
        client = server.nextPendingConnection()
        assert client is not None
        assert not client.waitForReadyRead(50)
        client.close()
    finally:
        server.close()
        QLocalServer.removeServer(server_name)


def test_forward_returns_false_when_no_instance_is_listening(qapp):
    server_name = unique_server_name()
    QLocalServer.removeServer(server_name)

    assert forward_to_existing_instance(
        server_name,
        startup_message="https://example.invalid/video",
        timeout_ms=100,
    ) is False


def test_main_window_smoke_creates_and_switches_pages(monkeypatch, qapp):
    from gui import main_window as main_window_module
    from gui.main_window import DownloaderApp

    # Do not let delayed startup checks open dialogs during this offscreen smoke test.
    monkeypatch.setattr(main_window_module.QTimer, "singleShot", lambda *_args: None)

    window = DownloaderApp()

    assert window.tabs.count() == 3
    assert window.stacked_widget.currentIndex() == 0

    window.switch_tab(1)
    assert window.stacked_widget.currentIndex() == 1

    window.switch_tab(2)
    assert window.stacked_widget.currentIndex() == 2

    window.hide()
    window.deleteLater()
    qapp.sendPostedEvents()
