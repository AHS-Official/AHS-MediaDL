"""Settings section for checking and updating external media tools."""

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from gui.workers.binary_downloader import BinaryDownloaderWorker, BinaryUpdateCheckWorker
from services.binary_manager import BinaryManager
from utils.locales import tr


class EngineToolsWidget(QFrame):
    """Own the external-tool status UI and the corresponding update workers."""

    _TOOL_CONFIG = {
        "yt-dlp": {
            "title_key": "tools_ytdlp_title",
            "download_yt_dlp": True,
            "download_ffmpeg": False,
        },
        "ffmpeg": {
            "title_key": "tools_ffmpeg_title",
            "download_yt_dlp": False,
            "download_ffmpeg": True,
        },
    }

    def __init__(self, download_manager, theme_manager, parent=None):
        super().__init__(parent)
        self.download_manager = download_manager
        self.theme_manager = theme_manager
        self._workers = {}
        self._check_workers = {}
        self._tool_widgets = {}
        self._build_ui()

    def _build_ui(self):
        self.setObjectName("GroupBox")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        self.title_label = QLabel(tr("set_engine_title"), self)
        layout.addWidget(self.title_label)

        for index, tool_name in enumerate(self._TOOL_CONFIG):
            if index:
                separator = QFrame(self)
                separator.setFrameShape(QFrame.Shape.HLine)
                separator.setStyleSheet(
                    "background-color: rgba(128, 128, 128, 0.2); margin: 6px 0;"
                )
                layout.addWidget(separator)
            layout.addWidget(self._create_tool_section(tool_name))

        self.update_accent_colors()

    def _create_tool_section(self, tool_name):
        config = self._TOOL_CONFIG[tool_name]
        section = QFrame(self)
        section_layout = QVBoxLayout(section)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(6)

        title = QLabel(tr(config["title_key"]), section)
        title.setStyleSheet("font-weight: bold; font-size: 13px;")
        section_layout.addWidget(title)

        version = self._get_local_version(tool_name)
        path = BinaryManager.get_binary_path(tool_name) or tr("tools_status_missing")

        info_layout = QHBoxLayout()
        version_label = QLabel(tr("tools_current_version").format(version), section)
        version_label.setStyleSheet("color: gray; font-size: 11px;")
        path_label = QLabel(f"({path})", section)
        path_label.setStyleSheet("color: #64748b; font-size: 11px;")
        info_layout.addWidget(version_label)
        info_layout.addWidget(path_label)
        info_layout.addStretch()
        section_layout.addLayout(info_layout)

        action_layout = QHBoxLayout()
        update_button = QPushButton(tr("tools_btn_check_update"), section)
        update_button.setFixedWidth(140)
        status_label = QLabel("", section)
        status_label.setStyleSheet("color: gray; font-size: 11px;")
        update_button.clicked.connect(
            lambda checked=False, name=tool_name: self._start_update(name)
        )
        action_layout.addWidget(update_button)
        action_layout.addWidget(status_label)
        action_layout.addStretch()
        section_layout.addLayout(action_layout)

        self._tool_widgets[tool_name] = {
            "title": title,
            "version": version_label,
            "path": path_label,
            "button": update_button,
            "status": status_label,
        }
        return section

    @staticmethod
    def _get_local_version(tool_name):
        version = BinaryManager.get_local_version(tool_name)
        if version == "Not Installed":
            return tr("tools_status_missing")
        return version

    def _has_active_downloads(self):
        return any(
            getattr(self.download_manager, name, [])
            for name in ("active_workers", "waiting_workers", "zombie_workers")
        )

    def _start_update(self, tool_name):
        if tool_name in self._workers or tool_name in self._check_workers:
            return
        if self._has_active_downloads():
            QMessageBox.warning(
                self,
                tr("settings_title"),
                tr("tools_active_downloads_warn"),
            )
            return

        widgets = self._tool_widgets[tool_name]
        widgets["button"].setEnabled(False)
        widgets["status"].setText(tr("engine_checking"))
        widgets["status"].setStyleSheet("color: gray;")

        check_worker = BinaryUpdateCheckWorker(tool_name, parent=self)
        self._check_workers[tool_name] = check_worker
        check_worker.check_finished.connect(self._on_check_finished)
        check_worker.finished.connect(self._on_check_worker_thread_finished)
        check_worker.start()

    def _on_check_finished(self, tool_name, info):
        widgets = self._tool_widgets[tool_name]
        if not info.get("supported", False):
            widgets["status"].setText(tr("tools_unsupported_platform"))
            widgets["status"].setStyleSheet("color: #ef4444;")
            widgets["button"].setEnabled(True)
            return

        remote_version = info.get("remote_version")
        if not remote_version:
            widgets["status"].setText(
                tr("engine_update_fail").format(tr("tools_version_check_failed"))
            )
            widgets["status"].setStyleSheet("color: #ef4444;")
            widgets["button"].setEnabled(True)
            return

        local_version = info.get("local_version", "")
        comparison = info.get("comparison")
        if comparison is not None and comparison >= 0:
            widgets["status"].setText(tr("tools_up_to_date").format(local_version))
            widgets["status"].setStyleSheet("color: #10b981; font-weight: bold;")
            widgets["button"].setEnabled(True)
            return

        local_path = info.get("local_path")
        in_app_bin = info.get("in_app_bin", False)
        if local_path and not in_app_bin:
            reply = QMessageBox.question(
                self,
                tr("tools_system_update_confirm_title"),
                tr("tools_system_update_confirm_msg").format(
                    tool=tool_name,
                    path=local_path,
                    current=local_version,
                    latest=remote_version,
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply != QMessageBox.StandardButton.Yes:
                widgets["status"].setText(tr("setup_cancelled"))
                widgets["status"].setStyleSheet("color: gray;")
                widgets["button"].setEnabled(True)
                return

        self._launch_download_worker(tool_name)

    def _launch_download_worker(self, tool_name):
        widgets = self._tool_widgets[tool_name]
        widgets["button"].setEnabled(False)
        config = self._TOOL_CONFIG[tool_name]
        worker = BinaryDownloaderWorker(
            download_yt_dlp=config["download_yt_dlp"],
            download_ffmpeg=config["download_ffmpeg"],
            parent=self,
        )
        self._workers[tool_name] = worker
        if tool_name == "yt-dlp":
            worker.progress_signal.connect(self._on_ytdlp_progress)
            worker.finished_signal.connect(self._on_ytdlp_update_finished)
        else:
            worker.progress_signal.connect(self._on_ffmpeg_progress)
            worker.finished_signal.connect(self._on_ffmpeg_update_finished)
        worker.finished.connect(self._on_worker_thread_finished)
        worker.start()

    def _on_check_worker_thread_finished(self):
        worker = self.sender()
        if worker is None:
            return
        for tool_name, active_worker in tuple(self._check_workers.items()):
            if active_worker is worker:
                if self._check_workers.get(tool_name) is worker:
                    self._check_workers.pop(tool_name, None)
                worker.deleteLater()
                break

    def _update_progress(self, tool_name, percent, status):
        self._tool_widgets[tool_name]["status"].setText(f"{status} ({percent}%)")

    def _on_ytdlp_progress(self, percent, status):
        self._update_progress("yt-dlp", percent, status)

    def _on_ffmpeg_progress(self, percent, status):
        self._update_progress("ffmpeg", percent, status)

    def _on_ytdlp_update_finished(self, success, result):
        self._on_update_finished("yt-dlp", success, result)

    def _on_ffmpeg_update_finished(self, success, result):
        self._on_update_finished("ffmpeg", success, result)

    def _on_update_finished(self, tool_name, success, result):
        widgets = self._tool_widgets[tool_name]
        if success:
            version = self._get_local_version(tool_name)
            path = BinaryManager.get_binary_path(tool_name) or "bin"
            widgets["version"].setText(tr("tools_current_version").format(version))
            widgets["path"].setText(f"({path})")
            widgets["status"].setText(tr("engine_update_success").format(version))
            widgets["status"].setStyleSheet("color: #10b981; font-weight: bold;")
        else:
            widgets["status"].setText(tr("engine_update_fail").format(result[:50]))
            widgets["status"].setStyleSheet("color: #ef4444;")

    def _on_worker_thread_finished(self):
        worker = self.sender()
        if worker is None:
            return
        for tool_name, active_worker in tuple(self._workers.items()):
            if active_worker is worker:
                self._release_worker(tool_name, worker)
                break

    def _release_worker(self, tool_name, worker):
        if self._workers.get(tool_name) is worker:
            self._workers.pop(tool_name, None)
        self._tool_widgets[tool_name]["button"].setEnabled(True)
        worker.deleteLater()

    def retranslate_ui(self):
        self.title_label.setText(tr("set_engine_title"))
        for tool_name, widgets in self._tool_widgets.items():
            config = self._TOOL_CONFIG[tool_name]
            widgets["title"].setText(tr(config["title_key"]))
            widgets["button"].setText(tr("tools_btn_check_update"))
            current_status = widgets["status"].text()
            if current_status in ("", tr("engine_checking")):
                widgets["status"].setText(tr("engine_checking") if current_status else "")

    def update_accent_colors(self):
        accent = self.theme_manager.get_accent_hex()
        self.title_label.setStyleSheet(
            "font-size: 13px; font-weight: bold; "
            f"color: {accent}; margin-bottom: 5px; background: transparent; border: none;"
        )
