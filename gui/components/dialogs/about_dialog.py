"""About dialog with copyable, privacy-conscious diagnostics."""

import PySide6
from PySide6.QtCore import QThread, Signal, qVersion
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from services.diagnostics_service import build_diagnostics_text
from utils.locales import tr


class _DiagnosticsWorker(QThread):
    """Collect diagnostics off the GUI thread so the About dialog opens immediately."""

    report_ready = Signal(str)

    def __init__(self, settings_manager, ui_runtime_info, parent=None):
        super().__init__(parent)
        self._settings_manager = settings_manager
        self._ui_runtime_info = dict(ui_runtime_info)

    def run(self):
        report = build_diagnostics_text(
            self._settings_manager,
            ui_runtime_info=self._ui_runtime_info,
        )
        self.report_ready.emit(report)


class AboutDialog(QDialog):
    """Show product information and an exportable diagnostics report."""

    def __init__(self, parent=None, *, theme_manager=None):
        super().__init__(parent)
        self.theme_manager = theme_manager
        self.setWindowTitle(tr("nav_about"))
        self.setMinimumSize(680, 540)
        self.resize(760, 620)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)

        title = QLabel("AHS-MediaDL", self)
        title_font = QFont(title.font())
        title_font.setPointSize(title_font.pointSize() + 5)
        title_font.setBold(True)
        title.setFont(title_font)
        layout.addWidget(title)

        subtitle = QLabel(tr("about_dialog_subtitle"), self)
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        diagnostics_heading = QLabel(tr("about_diagnostics_title"), self)
        diagnostics_heading.setStyleSheet("font-weight: bold;")
        layout.addWidget(diagnostics_heading)

        self.report = QTextEdit(self)
        self.report.setReadOnly(True)
        self.report.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.report.setPlainText("AHS-MediaDL diagnostics...")
        layout.addWidget(self.report, 1)

        self.status_label = QLabel("", self)
        self.status_label.setStyleSheet("color: #16a34a;")
        layout.addWidget(self.status_label)

        actions = QHBoxLayout()
        actions.addStretch()
        self.copy_button = QPushButton(tr("about_copy_diagnostics"), self)
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_diagnostics)
        self.close_button = QPushButton(tr("about_close"), self)
        self.close_button.clicked.connect(self.accept)
        actions.addWidget(self.copy_button)
        actions.addWidget(self.close_button)
        layout.addLayout(actions)

        self._apply_theme()
        self._diagnostics_worker = _DiagnosticsWorker(
            getattr(parent, "settings_manager", None),
            {
                "PySide6": getattr(PySide6, "__version__", "unknown"),
                "Qt": qVersion(),
            },
            parent=self,
        )
        self._diagnostics_worker.report_ready.connect(self._on_diagnostics_ready)
        self.finished.connect(self._stop_diagnostics_worker)
        self._diagnostics_worker.start()

    def _on_diagnostics_ready(self, report: str):
        self.report.setPlainText(report)
        self.copy_button.setEnabled(True)

    def _stop_diagnostics_worker(self):
        worker = getattr(self, "_diagnostics_worker", None)
        if worker is not None and worker.isRunning():
            worker.wait(250)

    def _copy_diagnostics(self):
        QApplication.clipboard().setText(self.report.toPlainText())
        self.status_label.setText(tr("about_diagnostics_copied"))

    def _apply_theme(self):
        if self.theme_manager is None:
            return
        is_dark = self.theme_manager.is_dark()
        background = "#151a24" if is_dark else "#ffffff"
        foreground = "#f1f5f9" if is_dark else "#172033"
        border = "#344054" if is_dark else "#dbe2ea"
        self.setStyleSheet(
            f"""
            QDialog {{ background: {background}; color: {foreground}; }}
            QLabel {{ color: {foreground}; }}
            QTextEdit {{
                background: {background};
                color: {foreground};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 8px;
            }}
            QPushButton {{ padding: 7px 14px; border-radius: 7px; }}
            """
        )
