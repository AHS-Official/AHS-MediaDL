"""Modal dialog hosting the existing URL inspection and YouTube search workflow."""

from PySide6.QtWidgets import QDialog, QVBoxLayout

from utils.locales import tr


class AddDownloadDialog(QDialog):
    """Present the existing SearchPage as a focused, standalone workflow."""

    def __init__(self, main_window, search_page):
        super().__init__(main_window)
        self.search_page = search_page
        self.setWindowTitle(tr("add_new_download"))
        self.setModal(True)
        self.resize(940, 700)
        self.setMinimumSize(760, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(0)
        layout.addWidget(self.search_page)

    def closeEvent(self, event):
        """Stop outstanding inspection/search work when the dialog is dismissed."""
        self.search_page.cancel_active_workers()
        super().closeEvent(event)
