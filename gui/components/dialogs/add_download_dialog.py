"""Focused add-download dialog with a dedicated URL input workflow."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QStyle,
    QVBoxLayout,
)

from gui.components.dialogs.add_download_input import AddDownloadInputPage
from gui.icons import get_colored_icon
from utils.locales import tr


class AddDownloadDialog(QDialog):
    """Present the GTK-prototype input layout and reuse the existing result page."""

    def __init__(self, main_window, search_page):
        super().__init__(main_window)
        self.main_window = main_window
        self.search_page = search_page
        self.theme_manager = getattr(main_window, "theme_manager", None)
        self._inspection_generation = 0

        self.setObjectName("AddDownloadDialog")
        self.setWindowTitle(tr("add_new_download"))
        self.setModal(True)
        self.resize(940, 700)
        self.setMinimumSize(760, 560)
        self.setLayoutDirection(QApplication.layoutDirection())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 16)
        layout.setSpacing(8)

        self.header = QFrame(self)
        self.header.setObjectName("AddDownloadHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(2, 0, 2, 12)
        header_layout.setSpacing(10)

        self.back_button = QPushButton(self.header)
        self.back_button.setObjectName("AddDownloadBack")
        self.back_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowBack))
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setFixedSize(34, 34)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip(tr("btn_back"))
        self.back_button.clicked.connect(
            lambda _checked=False: self.show_input_page()
        )
        self.back_button.hide()
        header_layout.addWidget(self.back_button)

        self.icon_well = QFrame(self.header)
        self.icon_well.setObjectName("AddDownloadIconWell")
        self.icon_well.setFixedSize(42, 42)
        icon_layout = QVBoxLayout(self.icon_well)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        self.icon_label = QLabel(self.icon_well)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.icon_well)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(3)
        self.title_label = QLabel(tr("add_new_download"), self.header)
        self.title_label.setObjectName("AddDownloadTitle")
        title_layout.addWidget(self.title_label)
        self.subtitle_label = QLabel(tr("add_download_dialog_subtitle"), self.header)
        self.subtitle_label.setObjectName("AddDownloadSubtitle")
        self.subtitle_label.setWordWrap(True)
        title_layout.addWidget(self.subtitle_label)
        header_layout.addLayout(title_layout, 1)

        self.close_button = QPushButton(self.header)
        self.close_button.setObjectName("AddDownloadClose")
        self.close_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarCloseButton)
        )
        self.close_button.setIconSize(QSize(16, 16))
        self.close_button.setFixedSize(34, 34)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip(tr("btn_cancel"))
        self.close_button.clicked.connect(self.close)
        header_layout.addWidget(self.close_button)
        layout.addWidget(self.header)

        self.content_stack = QStackedWidget(self)
        self.content_stack.setObjectName("AddDownloadContentStack")
        self.input_page = AddDownloadInputPage(self.theme_manager, self.content_stack)
        self.content_stack.addWidget(self.input_page)
        self.content_stack.addWidget(search_page)
        layout.addWidget(self.content_stack, 1)
        self.input_page.submitted.connect(self._on_submit)

        if hasattr(search_page, "search_capsule"):
            search_page.search_capsule.hide()
        if hasattr(search_page, "guide_dashboard"):
            search_page.guide_dashboard.hide()
        search_page._add_download_dialog = self
        search_page._quick_download_request = None

        self.update_theme()
        self.retranslate_ui()

    def _set_header_state(self, state):
        states = {
            "loading": ("add_dialog_inspecting_title", "add_dialog_inspecting_subtitle"),
            "results": ("add_dialog_results_title", "add_dialog_results_subtitle"),
            "input": ("add_new_download", "add_download_dialog_subtitle"),
        }
        self._header_state = state if state in states else "input"
        title_key, subtitle_key = states[self._header_state]
        self.title_label.setText(tr(title_key))
        self.subtitle_label.setText(tr(subtitle_key))
        self.setWindowTitle(tr(title_key))

    def _on_submit(self, urls, options):
        if not urls:
            return

        self._inspection_generation += 1
        generation = self._inspection_generation
        self.search_page.cancel_active_workers()
        self.search_page.reset_ui_state()
        self.search_page.search_capsule.hide()
        self.search_page.guide_dashboard.hide()
        self.search_page.url_input.blockSignals(True)
        self.search_page.url_input.setText(urls[0] if len(urls) == 1 else "\n".join(urls))
        self.search_page.url_input.blockSignals(False)
        self.search_page._quick_download_request = (
            dict(options) if options.get("mode") in ("video", "audio") else None
        )

        self.content_stack.setCurrentWidget(self.search_page)
        self.back_button.show()
        self._set_header_state("loading")

        use_multi = options.get("input_mode") == "multi" or len(urls) > 1
        if use_multi:
            self.search_page.inspect_custom_links(urls)
        else:
            self.search_page.inspect_url()

        worker = self.search_page.search_workflow_controller.inspect_worker
        if worker is None:
            self.search_page._quick_download_request = None
            self.content_stack.setCurrentWidget(self.input_page)
            self.back_button.hide()
            self._set_header_state("input")
            return
        worker.finished.connect(
            lambda current=generation: self._on_inspection_finished(current)
        )

    def _on_inspection_finished(self, generation):
        if generation != self._inspection_generation:
            return
        if self.content_stack.currentWidget() is self.search_page:
            self._set_header_state("results")

    def show_input_page(self, *, clear_search=True):
        self._inspection_generation += 1
        if hasattr(self.search_page, "cancel_active_workers"):
            self.search_page.cancel_active_workers()
        if clear_search and hasattr(self.search_page, "reset_ui_state"):
            self.search_page.reset_ui_state()
        if hasattr(self.search_page, "url_input"):
            self.search_page.url_input.clear()
        if hasattr(self.search_page, "search_capsule"):
            self.search_page.search_capsule.hide()
        if hasattr(self.search_page, "guide_dashboard"):
            self.search_page.guide_dashboard.hide()
        self.search_page._quick_download_request = None
        self.content_stack.setCurrentWidget(self.input_page)
        self.back_button.hide()
        self._set_header_state("input")
        self.input_page.url_entry.setFocus()

    def prepare_for_show(self, initial_url=""):
        self.show_input_page(clear_search=True)
        self.input_page.reset_inputs()
        if initial_url:
            self.input_page.set_initial_url(initial_url)

    def submit_initial_url(self):
        self._on_submit(self.input_page._collect_urls(), self.input_page.current_options())

    def accept_download(self):
        self.close()

    def _accent_color(self):
        if self.theme_manager is not None:
            return self.theme_manager.get_accent_hex()
        return "#3b82f6"

    def update_theme(self):
        manager = self.theme_manager
        is_dark = manager.is_dark() if manager is not None else True
        accent = self._accent_color()
        rgb = tuple(int(accent[index : index + 2], 16) for index in (1, 3, 5))
        title_color = "#f8fafc" if is_dark else "#0f172a"
        subtitle_color = "#94a3b8" if is_dark else "#64748b"
        border_color = "#334155" if is_dark else "#e2e8f0"
        hover = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.14)"

        self.header.setStyleSheet(
            f"QFrame#AddDownloadHeader {{ background: transparent; border: none; border-bottom: 1px solid {border_color}; }}"
        )
        self.icon_well.setStyleSheet(
            f"QFrame#AddDownloadIconWell {{ background-color: {hover}; border: none; border-radius: 10px; }}"
        )
        self.icon_label.setPixmap(
            get_colored_icon("assets/icons/plus.svg", accent).pixmap(QSize(21, 21))
        )
        self.title_label.setStyleSheet(
            f"color: {title_color}; background: transparent; font-size: 16px; font-weight: 700;"
        )
        self.subtitle_label.setStyleSheet(
            f"color: {subtitle_color}; background: transparent; font-size: 11px;"
        )
        button_style = f"""
            QPushButton#AddDownloadClose, QPushButton#AddDownloadBack {{
                background: transparent; border: 1px solid transparent;
                border-radius: 8px; padding: 0;
            }}
            QPushButton#AddDownloadClose:hover, QPushButton#AddDownloadBack:hover {{
                background-color: {hover}; border-color: {accent};
            }}
        """
        self.close_button.setStyleSheet(button_style)
        self.back_button.setStyleSheet(button_style)
        self.input_page.update_theme()

    def retranslate_ui(self):
        self.setLayoutDirection(QApplication.layoutDirection())
        self._set_header_state(getattr(self, "_header_state", "input"))
        self.back_button.setToolTip(tr("btn_back"))
        self.close_button.setToolTip(tr("btn_cancel"))
        self.input_page.retranslate_ui()

    def closeEvent(self, event):
        self._inspection_generation += 1
        if hasattr(self.search_page, "cancel_active_workers"):
            self.search_page.cancel_active_workers()
        self.search_page._quick_download_request = None
        super().closeEvent(event)
