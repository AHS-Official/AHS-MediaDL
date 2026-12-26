"""Settings section for checking and updating external media tools."""

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from gui.workers.binary_downloader import BinaryDownloaderWorker, BinaryUpdateCheckWorker
from services.binary_manager import BinaryManager
from utils.locales import tr


class _ProbeSignals(QObject):
    result = Signal(object)


class _ProbeRunnable(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn
        self.signals = _ProbeSignals()

    def run(self):
        try:
            payload = self._fn()
        except Exception:
            payload = None
        try:
            self.signals.result.emit(payload)
        except RuntimeError:
            pass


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

    def __init__(self, download_manager, theme_manager, parent=None, settings_manager=None):
        super().__init__(parent)
        self.download_manager = download_manager
        self.theme_manager = theme_manager
        self.settings_manager = settings_manager
        if settings_manager is not None:
            BinaryManager.set_preferences(
                yt_dlp=settings_manager.get("yt_dlp_preference", "auto"),
                ffmpeg=settings_manager.get("ffmpeg_preference", "auto"),
            )
        self._workers = {}
        self._check_workers = {}
        self._tool_widgets = {}
        self._version_requests = {}
        self._runtime_request_id = 0
        self._active_probes = set()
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

        self._build_runtime_section(layout)
        self.update_accent_colors()
        if self.settings_manager is not None:
            self.settings_manager.setting_changed.connect(self._on_setting_changed)

    def _create_tool_section(self, tool_name):
        config = self._TOOL_CONFIG[tool_name]
        section = QFrame(self)
        section.setObjectName("EngineToolSection")
        section.setStyleSheet(
            "QFrame#EngineToolSection { background: transparent; border: none; }"
            "QFrame#EngineToolSection QLabel { background: transparent; border: none; }"
        )
        section_layout = QVBoxLayout(section)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(6)

        title = QLabel(tr(config["title_key"]), section)
        title.setStyleSheet("font-weight: bold; font-size: 13px;")
        section_layout.addWidget(title)

        version = tr("engine_checking")
        path = BinaryManager.get_binary_path(tool_name) or tr("tools_status_missing")

        info_layout = QHBoxLayout()
        version_label = QLabel(tr("tools_current_version").format(version), section)
        version_label.setStyleSheet("color: gray; font-size: 11px;")
        path_label = QLabel(f"({path})", section)
        path_label.setStyleSheet("color: #64748b; font-size: 11px;")
        path_label.setWordWrap(True)
        info_layout.addWidget(version_label)
        info_layout.addWidget(path_label, 1)
        section_layout.addLayout(info_layout)

        source_layout = QHBoxLayout()
        source_label = QLabel(tr("tools_source_label"), section)
        source_combo = QComboBox(section)
        self._populate_source_combo(source_combo)
        preference_key = "yt_dlp_preference" if tool_name == "yt-dlp" else "ffmpeg_preference"
        current_preference = (
            self.settings_manager.get(preference_key, "auto")
            if self.settings_manager is not None
            else BinaryManager.get_preference(tool_name)
        )
        source_combo.setCurrentIndex(max(0, source_combo.findData(current_preference)))
        source_combo.currentIndexChanged.connect(
            lambda _index, name=tool_name: self._on_source_changed(name)
        )
        source_layout.addWidget(source_label)
        source_layout.addWidget(source_combo)
        source_layout.addStretch()
        section_layout.addLayout(source_layout)

        action_layout = QHBoxLayout()
        update_button = QPushButton(tr("tools_btn_check_update").replace("&", "&&"), section)
        update_button.setMinimumWidth(140)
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
            "source_label": source_label,
            "source_combo": source_combo,
            "button": update_button,
            "status": status_label,
        }
        self._refresh_tool_section(tool_name)
        return section

    @staticmethod
    def _populate_source_combo(combo):
        combo.clear()
        for value, key in (
            ("auto", "tools_source_auto"),
            ("system", "tools_source_system"),
            ("managed", "tools_source_managed"),
        ):
            combo.addItem(tr(key), value)

    def _start_probe(self, fn, on_result):
        thread_pool = QThreadPool.globalInstance()
        if thread_pool is None:
            on_result(fn())
            return
        runnable = _ProbeRunnable(fn)
        self._active_probes.add(runnable)

        def _handle(payload):
            self._active_probes.discard(runnable)
            on_result(payload)

        runnable.signals.result.connect(_handle)
        thread_pool.start(runnable)

    def _refresh_tool_section(self, tool_name):
        widgets = self._tool_widgets.get(tool_name)
        if not widgets:
            return
        path = BinaryManager.get_binary_path(tool_name)
        source = BinaryManager.get_binary_source(tool_name)
        source_text = {
            "managed": tr("tools_source_managed"),
            "system": tr("tools_source_system"),
            "missing": tr("tools_status_missing"),
        }.get(source, tr("tools_status_missing"))
        widgets["version"].setText(tr("tools_current_version").format(tr("engine_checking")))
        widgets["path"].setText(
            tr("tools_path_details").format(path or tr("tools_status_missing"), source_text)
        )
        req_id = self._version_requests.get(tool_name, 0) + 1
        self._version_requests[tool_name] = req_id
        self._start_probe(
            lambda name=tool_name: self._get_local_version(name),
            lambda version, name=tool_name, rid=req_id: self._on_tool_version_loaded(
                name, rid, version
            ),
        )

    def _on_tool_version_loaded(self, tool_name, req_id, version):
        if req_id != self._version_requests.get(tool_name):
            return
        widgets = self._tool_widgets.get(tool_name)
        if not widgets:
            return
        display_version = version if version is not None else tr("tools_version_unknown")
        widgets["version"].setText(tr("tools_current_version").format(display_version))

    def _on_source_changed(self, tool_name):
        widgets = self._tool_widgets.get(tool_name)
        if not widgets:
            return
        preference = widgets["source_combo"].currentData()
        if preference not in {"auto", "system", "managed"}:
            return
        setting_key = "yt_dlp_preference" if tool_name == "yt-dlp" else "ffmpeg_preference"
        if self.settings_manager is not None:
            self.settings_manager.set(setting_key, preference)
        BinaryManager.set_preferences(
            yt_dlp=preference if tool_name == "yt-dlp" else None,
            ffmpeg=preference if tool_name == "ffmpeg" else None,
        )
        self._refresh_tool_section(tool_name)
        widgets["status"].setText(tr("tools_source_changed"))
        widgets["status"].setStyleSheet("color: #10b981;")

    def _on_setting_changed(self, key, value):
        mapping = {
            "yt_dlp_preference": "yt-dlp",
            "ffmpeg_preference": "ffmpeg",
        }
        tool_name = mapping.get(key)
        if tool_name is None:
            if key == "yt_dlp_remote_ejs" and hasattr(self, "remote_ejs_checkbox"):
                self.remote_ejs_checkbox.blockSignals(True)
                self.remote_ejs_checkbox.setChecked(bool(value))
                self.remote_ejs_checkbox.blockSignals(False)
            return
        BinaryManager.set_preferences(
            yt_dlp=value if tool_name == "yt-dlp" else None,
            ffmpeg=value if tool_name == "ffmpeg" else None,
        )
        widgets = self._tool_widgets.get(tool_name)
        if widgets:
            combo = widgets["source_combo"]
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(value)))
            combo.blockSignals(False)
            self._refresh_tool_section(tool_name)

    def _build_runtime_section(self, parent_layout):
        separator = QFrame(self)
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setStyleSheet(
            "background-color: rgba(128, 128, 128, 0.2); margin: 6px 0;"
        )
        parent_layout.addWidget(separator)

        self.runtime_title = QLabel(tr("tools_runtime_title"), self)
        self.runtime_title.setStyleSheet("font-weight: bold; font-size: 13px;")
        parent_layout.addWidget(self.runtime_title)

        self.runtime_summary = QLabel("", self)
        self.runtime_summary.setWordWrap(True)
        self.runtime_summary.setStyleSheet("color: #64748b; font-size: 11px;")
        parent_layout.addWidget(self.runtime_summary)

        actions = QHBoxLayout()
        self.refresh_runtime_button = QPushButton(tr("tools_refresh_runtime"), self)
        self.refresh_runtime_button.clicked.connect(self.refresh_runtime_status)
        actions.addWidget(self.refresh_runtime_button)
        actions.addStretch()
        parent_layout.addLayout(actions)

        self.remote_ejs_checkbox = QCheckBox(tr("tools_remote_ejs_toggle"), self)
        self.remote_ejs_checkbox.setChecked(
            bool(self.settings_manager.get("yt_dlp_remote_ejs", False))
            if self.settings_manager is not None else False
        )
        self.remote_ejs_checkbox.setToolTip(tr("tools_remote_ejs_tooltip"))
        self.remote_ejs_checkbox.toggled.connect(self._on_remote_ejs_toggled)
        parent_layout.addWidget(self.remote_ejs_checkbox)
        self.refresh_runtime_status()

    def refresh_runtime_status(self):
        self._runtime_request_id += 1
        req_id = self._runtime_request_id
        self.runtime_summary.setText(tr("engine_checking"))
        if hasattr(self, "refresh_runtime_button"):
            self.refresh_runtime_button.setEnabled(False)
        self._start_probe(
            lambda: (
                BinaryManager.get_javascript_runtime_status(),
                BinaryManager.get_ytdlp_ejs_status(),
            ),
            lambda payload, rid=req_id: self._apply_runtime_status(rid, payload),
        )

    def _apply_runtime_status(self, req_id, payload):
        if req_id != self._runtime_request_id:
            return
        if hasattr(self, "refresh_runtime_button"):
            self.refresh_runtime_button.setEnabled(True)
        if not payload:
            self.runtime_summary.setText(tr("tools_version_unknown"))
            return
        runtimes, ejs = payload
        lines = []
        for name in ("deno", "node", "quickjs", "bun"):
            item = runtimes.get(name, {})
            path = item.get("path")
            version = item.get("version")
            lines.append(
                f"{name}: {version or tr('tools_version_unknown')} ({path})"
                if path else f"{name}: {tr('tools_status_missing')}"
            )
        if ejs.get("installed"):
            lines.append(
                tr("tools_ejs_python_installed").format(ejs.get("version"), ejs.get("location"))
            )
        else:
            lines.append(tr("tools_ejs_python_not_found"))
        self.runtime_summary.setText("\n".join(lines))
        deno_available = bool(runtimes.get("deno", {}).get("path"))
        self.remote_ejs_checkbox.setEnabled(deno_available)
        self.remote_ejs_checkbox.setToolTip(
            tr("tools_remote_ejs_tooltip")
            if deno_available else tr("tools_remote_ejs_requires_deno")
        )

    def _on_remote_ejs_toggled(self, checked):
        if self.settings_manager is not None:
            self.settings_manager.set("yt_dlp_remote_ejs", bool(checked))

    @staticmethod
    def _get_local_version(tool_name):
        version = BinaryManager.get_local_version(tool_name)
        if version in {"Not Installed", tr("tools_version_not_installed")}:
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
            self._refresh_tool_section(tool_name)
            return

        local_path = info.get("local_path")
        in_app_bin = info.get("in_app_bin", False)
        current_source = widgets["source_combo"].currentData()
        if local_path and not in_app_bin:
            reply = QMessageBox.question(
                self,
                tr("tools_managed_install_confirm_title"),
                tr("tools_managed_install_confirm_message").format(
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

            if current_source == "system":
                self._set_source_preference(tool_name, "managed")
        elif current_source == "system":
            self._set_source_preference(tool_name, "managed")

        self._launch_download_worker(tool_name)

    def _set_source_preference(self, tool_name, preference):
        key = "yt_dlp_preference" if tool_name == "yt-dlp" else "ffmpeg_preference"
        if self.settings_manager is not None:
            self.settings_manager.set(key, preference)
        BinaryManager.set_preferences(
            yt_dlp=preference if tool_name == "yt-dlp" else None,
            ffmpeg=preference if tool_name == "ffmpeg" else None,
        )
        widgets = self._tool_widgets[tool_name]
        combo = widgets["source_combo"]
        combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findData(preference)))
        combo.blockSignals(False)
        self._refresh_tool_section(tool_name)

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
            self._refresh_tool_section(tool_name)
            version = self._get_local_version(tool_name)
            widgets["status"].setText(tr("engine_update_success").format(version))
            if tool_name == "yt-dlp":
                self.refresh_runtime_status()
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
            widgets["button"].setText(tr("tools_btn_check_update").replace("&", "&&"))
            widgets["source_label"].setText(tr("tools_source_label"))
            combo = widgets["source_combo"]
            current_source = combo.currentData()
            combo.blockSignals(True)
            self._populate_source_combo(combo)
            combo.setCurrentIndex(max(0, combo.findData(current_source)))
            combo.blockSignals(False)
            current_status = widgets["status"].text()
            if current_status in ("", tr("engine_checking")):
                widgets["status"].setText(tr("engine_checking") if current_status else "")
        if hasattr(self, "runtime_title"):
            self.runtime_title.setText(tr("tools_runtime_title"))
            self.refresh_runtime_button.setText(tr("tools_refresh_runtime"))
            self.remote_ejs_checkbox.setText(tr("tools_remote_ejs_toggle"))
            self.refresh_runtime_status()

    def update_accent_colors(self):
        accent = self.theme_manager.get_accent_hex()
        self.title_label.setStyleSheet(
            "font-size: 13px; font-weight: bold; "
            f"color: {accent}; margin-bottom: 5px; background: transparent; border: none;"
        )
