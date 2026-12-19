import sys
import os
from PySide6.QtCore import Qt, qInstallMessageHandler, QtMsgType
from PySide6.QtWidgets import QApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QIcon
from gui.main_window import DownloaderApp
from utils.settings import app_config
from gui.theme import apply_theme
from utils import strings
from utils.helpers import get_app_icon

def suppress_qt_warnings(mode, context, message):
    if "Failed to compute left/right minimum bearings" in message:
        return
    if "zwp_text_input_v3_leave" in message or "Got leave event for surface 0x0" in message:
        return
    
    if mode == QtMsgType.QtWarningMsg:
        print(f"Qt Warning: {message}")
    elif mode == QtMsgType.QtCriticalMsg:
        print(f"Qt Critical: {message}")
    elif mode == QtMsgType.QtFatalMsg:
        print(f"Qt Fatal: {message}")

def configure_layout_direction(app, is_ar=None):
    """Apply the application's right-to-left or left-to-right layout direction."""
    if is_ar is None:
        is_ar = strings.is_ar
    direction = (
        Qt.LayoutDirection.RightToLeft
        if is_ar
        else Qt.LayoutDirection.LeftToRight
    )
    app.setLayoutDirection(direction)
    return direction


def forward_to_existing_instance(server_name, startup_message=None, timeout_ms=500):
    """Forward an optional startup URL to an already-running application instance."""
    socket = QLocalSocket()
    socket.connectToServer(server_name)

    if socket.waitForConnected(timeout_ms):
        if startup_message:
            socket.write(startup_message.encode("utf-8"))
            socket.waitForBytesWritten(timeout_ms)
        return True

    QLocalServer.removeServer(server_name)
    return False


qInstallMessageHandler(suppress_qt_warnings)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("AHS-MediaDL")          
    app.setApplicationDisplayName("AHS-MediaDL")
    app.setDesktopFileName("com.ahs.mediadl")
    
    server_name = "AHS_MediaDL_Unique_Instance"

    # الخطوة 1: محاولة الاتصال بنسخة تعمل فعلياً
    startup_message = sys.argv[1] if len(sys.argv) > 1 else None
    if forward_to_existing_instance(server_name, startup_message):
        print("التطبيق يعمل بالفعل، سيتم توجيهك للنسخة الحالية...")
        sys.exit(0)

    # الخطوة 3: الآن نبدأ الاستماع كمزود أساسي (Server)
    server = QLocalServer()
    if not server.listen(server_name):
        print("فشل حرج في بدء خادم المقبس.")
        sys.exit(1) 

    startup_url = sys.argv[1] if len(sys.argv) > 1 else None

    # تطبيق الثيم
    apply_theme(app, app_config.get("theme", "auto"))
    app.setWindowIcon(get_app_icon())
    
    # ضبط اتجاه الواجهة حسب لغة التطبيق
    configure_layout_direction(app)
    
    # تشغيل التطبيق بالاسم الجديد
    window = DownloaderApp(startup_url=startup_url)
    window.show()

    def handle_new_connection():
        client = server.nextPendingConnection()
        if client.waitForReadyRead(500):
            url_data = client.readAll().data().decode('utf-8')
            if url_data:
                window.tabs.setCurrentIndex(0)
                window.tab_home.url_input.setText(url_data)
                window.tab_home.fetch_video_info()

        window.show_normal_and_activate()

    server.newConnection.connect(handle_new_connection)
    
    sys.exit(app.exec())
