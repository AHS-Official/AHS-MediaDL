"""Application bootstrap, Qt initialization and single-instance IPC.

Owns process startup, Qt application setup, and the local IPC listener used
to forward links or window-activation requests to an existing instance.
"""

import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from services.platform_integration import (
    create_linux_desktop_entry,
    register_protocol_handler,
    register_start_menu_shortcut,
    set_app_user_model_id,
)

SERVER_NAME = "AHS_MediaDL_SingleInstance_Server"


def send_ipc_message(server_name: str, data: bytes, timeout: int = 300) -> bool:
    """
    Tries to connect to an existing local IPC server and send data.
    """
    socket = QLocalSocket()
    socket.connectToServer(server_name)
    if socket.waitForConnected(timeout):
        if data:
            socket.write(data)
            socket.waitForBytesWritten(timeout)
        socket.disconnectFromServer()
        return True
    return False


def init_qt_app(settings_manager, app_name: str = "AHS-MediaDL") -> QApplication:
    """Initialize Qt using the single settings instance created by bootstrap."""
    try:
        scale = settings_manager.get("scaling", "auto")
        if scale and scale != "auto":
            os.environ["QT_SCALE_FACTOR"] = str(scale)
    except Exception:
        pass
    QGuiApplication.setDesktopFileName(app_name)
    app = QApplication(sys.argv)
    app.setApplicationName(app_name)
    app.setApplicationDisplayName(app_name)
    app.setOrganizationName("AHS")
    return app


def run_main_app_mode() -> None:
    """Runs the application in standard GUI mode."""
    register_protocol_handler()
    register_start_menu_shortcut()
    set_app_user_model_id("AHS-MediaDL")

    from app.application_services import (
        create_application_services,
        create_bootstrap_services,
    )

    # Create settings before QApplication to apply scaling, then reuse the same
    # instances throughout the application lifetime.
    settings_manager, theme_manager = create_bootstrap_services()
    create_linux_desktop_entry(theme_manager)

    from utils.locales import set_current_language

    set_current_language(settings_manager.get("language", "system"))

    # Import GUI modules only after the saved language is activated.
    from gui.main_window import VideoDownloader

    app = init_qt_app(settings_manager)
    app.setQuitOnLastWindowClosed(False)

    cli_arg = ""
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            if not arg.startswith("-"):
                if arg.endswith(".py") or arg.endswith(".exe") or "main.py" in arg:
                    continue
                cli_arg = arg
                break

    ipc_payload = (
        cli_arg.encode("utf-8") if cli_arg else (b"PING" if "--startup" in sys.argv else b"RESTORE")
    )
    if send_ipc_message(SERVER_NAME, ipc_payload, timeout=300):
        sys.exit(0)

    server = QLocalServer()
    server.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)

    # Check and setup essential binaries (FFmpeg, ffprobe, yt-dlp) if missing
    from services.binary_manager import BinaryManager

    if not BinaryManager.are_all_tools_available() and "--startup" not in sys.argv:
        from PySide6.QtWidgets import QDialog

        from gui.components.dialogs.setup_dialog import SetupDialog

        setup = SetupDialog(theme_manager=theme_manager)
        if setup.exec() != QDialog.DialogCode.Accepted:
            if not BinaryManager.are_all_tools_available():
                sys.exit(0)

    application_services = create_application_services(settings_manager, theme_manager)
    ex = VideoDownloader(application_services=application_services)

    def on_new_connection() -> None:
        client_socket = server.nextPendingConnection()
        if client_socket and client_socket.waitForReadyRead(300):
            data = bytes(client_socket.readAll().data()).decode("utf-8", errors="replace").strip()
            if data == "TOGGLE":
                ex.toggle_window_visibility()
            elif data == "RESTORE":
                ex.restore_window()
            elif data == "PING":
                pass
            elif data:
                ex.handle_incoming_url(data)
                ex.restore_window()
        if client_socket:
            client_socket.disconnectFromServer()

    server.newConnection.connect(on_new_connection)
    ex._ipc_server = server

    if cli_arg:
        QTimer.singleShot(500, lambda: ex.handle_incoming_url(cli_arg))

    if "--startup" not in sys.argv:
        ex.show()
    else:
        from utils.platform import trim_working_set_memory

        QTimer.singleShot(1000, trim_working_set_memory)

    sys.exit(app.exec())
