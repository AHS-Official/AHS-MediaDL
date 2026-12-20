"""Download paths, concurrency, bandwidth and cookie preferences."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from gui.components.buttons import ToggleSwitch
from gui.components.settings.sections.base import SettingsSectionBase
from gui.icons import get_colored_icon
from utils.locales import tr


class DownloadsSettingsSection(SettingsSectionBase):
    settings_changed = Signal()
    browse_path_requested = Signal()
    browse_audio_path_requested = Signal()
    speed_unit_toggle_requested = Signal()
    browse_cookies_requested = Signal()

    def __init__(self, theme_manager, parent=None):
        super().__init__(theme_manager, parent)
        self._build_ui()

    def _build_ui(self):
        downloads_layout = QVBoxLayout(self)
        downloads_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        downloads_layout.setSpacing(18)
        downloads_layout.setContentsMargins(0, 0, 0, 0)
        box_dl_path, box_dl_path_layout = self.create_group_box(tr("set_downloads"))
        path_layout = QHBoxLayout()
        self.path_label = QLabel(tr("path_label"))
        self.path_combo = QComboBox()
        self.path_combo.addItem(tr("path_downloads"), "downloads")
        self.path_combo.addItem(tr("path_always_ask"), "always_ask")
        self.path_combo.addItem(tr("path_custom"), "custom")
        self.btn_browse_path = QPushButton(tr("btn_browse"))
        self.btn_browse_path.setIconSize(QSize(16, 16))
        self.btn_browse_path.setFixedWidth(150)
        self.btn_browse_path.hide()
        self.btn_browse_path.clicked.connect(self.browse_path_requested.emit)
        path_layout.addWidget(self.path_label)
        path_layout.addWidget(self.path_combo)
        path_layout.addWidget(self.btn_browse_path)
        path_layout.addStretch()
        box_dl_path_layout.addLayout(path_layout)
        concurrent_layout = QHBoxLayout()
        self.concurrent_label = QLabel(tr("concurrent_label"))
        self.concurrent_combo = QComboBox()
        self.concurrent_combo.addItem("1", "1")
        self.concurrent_combo.addItem("3", "3")
        self.concurrent_combo.addItem("5", "5")
        self.concurrent_combo.addItem(tr("concurrent_custom"), "custom")
        self.concurrent_spin = QSpinBox()
        self.concurrent_spin.setRange(1, 20)
        self.concurrent_spin.setValue(3)
        self.concurrent_spin.setFixedWidth(70)
        self.concurrent_spin.hide()
        concurrent_layout.addWidget(self.concurrent_label)
        concurrent_layout.addWidget(self.concurrent_combo)
        concurrent_layout.addWidget(self.concurrent_spin)
        concurrent_layout.addStretch()
        box_dl_path_layout.addLayout(concurrent_layout)
        downloads_layout.addWidget(box_dl_path)

        box_defaults, box_defaults_layout = self.create_group_box(tr("download_defaults"))
        self.separate_audio_dir_cb = QCheckBox(tr("separate_audio_dir_label"))
        box_defaults_layout.addWidget(self.separate_audio_dir_cb)

        audio_dir_layout = QHBoxLayout()
        self.audio_output_dir_label = QLabel(tr("audio_output_dir_label"))
        self.audio_output_dir_input = QLineEdit()
        self.audio_output_dir_input.setReadOnly(True)
        self.btn_browse_audio_dir = QPushButton(tr("btn_browse"))
        self.btn_browse_audio_dir.setIconSize(QSize(16, 16))
        self.btn_browse_audio_dir.setFixedWidth(150)
        self.btn_browse_audio_dir.clicked.connect(self.browse_audio_path_requested.emit)
        audio_dir_layout.addWidget(self.audio_output_dir_label)
        audio_dir_layout.addWidget(self.audio_output_dir_input, 1)
        audio_dir_layout.addWidget(self.btn_browse_audio_dir)
        box_defaults_layout.addLayout(audio_dir_layout)

        template_layout = QHBoxLayout()
        self.filename_template_label = QLabel(tr("filename_template_label"))
        self.filename_template_input = QLineEdit()
        self.filename_template_input.setClearButtonEnabled(True)
        self.filename_template_input.setPlaceholderText(tr("filename_template_placeholder"))
        self.filename_template_input.setToolTip(tr("filename_template_tooltip"))
        template_layout.addWidget(self.filename_template_label)
        template_layout.addWidget(self.filename_template_input, 1)
        box_defaults_layout.addLayout(template_layout)

        self.create_playlist_folder_cb = QCheckBox(tr("default_create_playlist_folder"))
        self.number_playlist_items_cb = QCheckBox(tr("default_number_playlist_items"))
        box_defaults_layout.addWidget(self.create_playlist_folder_cb)
        box_defaults_layout.addWidget(self.number_playlist_items_cb)

        preset_layout = QHBoxLayout()
        self.default_preset_label = QLabel(tr("default_preset_label"))
        self.default_preset_combo = QComboBox()
        self.default_preset_combo.addItem(tr("adv_best_video"), "best_video")
        for height in (1080, 720, 480, 360):
            self.default_preset_combo.addItem(f"{height}p", f"{height}p")
        self.default_preset_combo.addItem(tr("adv_best_audio"), "best_audio")
        preset_layout.addWidget(self.default_preset_label)
        preset_layout.addWidget(self.default_preset_combo)
        preset_layout.addStretch()
        box_defaults_layout.addLayout(preset_layout)

        fragments_layout = QHBoxLayout()
        self.concurrent_fragments_label = QLabel(tr("concurrent_fragments_label"))
        self.concurrent_fragments_spin = QSpinBox()
        self.concurrent_fragments_spin.setRange(1, 16)
        self.concurrent_fragments_spin.setFixedWidth(90)
        fragments_layout.addWidget(self.concurrent_fragments_label)
        fragments_layout.addWidget(self.concurrent_fragments_spin)
        fragments_layout.addStretch()
        box_defaults_layout.addLayout(fragments_layout)
        downloads_layout.addWidget(box_defaults)

        self.separate_audio_dir_cb.toggled.connect(self.settings_changed.emit)
        self.create_playlist_folder_cb.toggled.connect(self.settings_changed.emit)
        self.number_playlist_items_cb.toggled.connect(self.settings_changed.emit)
        self.default_preset_combo.currentIndexChanged.connect(self.settings_changed.emit)
        self.concurrent_fragments_spin.valueChanged.connect(self.settings_changed.emit)

        box_speed, box_speed_layout = self.create_group_box(tr("bandwidth_and_quality"))
        speed_layout = QHBoxLayout()
        self.speed_label = QLabel(tr("speed_label"))
        self.speed_combo = QComboBox()
        self.speed_combo.addItem(tr("speed_unlimited"), "unlimited")
        self.speed_combo.addItem("2 MB/s", "2M")
        self.speed_combo.addItem("1 MB/s", "1M")
        self.speed_combo.addItem("500 KB/s", "500K")
        self.speed_combo.addItem(tr("speed_custom"), "custom")
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(1, 99999)
        self.speed_spin.setValue(100)
        self.speed_spin.setFixedWidth(100)
        self.speed_spin.hide()
        self.btn_speed_unit = QPushButton("KB")
        self.btn_speed_unit.setObjectName("btn_speed_unit")
        self.btn_speed_unit.setFixedWidth(50)
        self.btn_speed_unit.hide()
        self.btn_speed_unit.clicked.connect(self.speed_unit_toggle_requested.emit)
        speed_layout.addWidget(self.speed_label)
        speed_layout.addWidget(self.speed_combo)
        speed_layout.addWidget(self.speed_spin)
        speed_layout.addWidget(self.btn_speed_unit)
        speed_layout.addStretch()
        box_speed_layout.addLayout(speed_layout)
        fallback_quality_layout = QHBoxLayout()
        self.quality_fallback_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.quality_fallback_lbl = QLabel(tr("quality_fallback_label"))
        self.quality_fallback_lbl.setStyleSheet("background: transparent;")
        self.quality_fallback_info_icon = QLabel()
        self.quality_fallback_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                16, 16
            )
        )
        self.quality_fallback_info_icon.setToolTip(tr("quality_fallback_tooltip"))
        fallback_quality_layout.addWidget(self.quality_fallback_cb)
        fallback_quality_layout.addWidget(self.quality_fallback_lbl)
        fallback_quality_layout.addWidget(self.quality_fallback_info_icon)
        fallback_quality_layout.addStretch()
        box_speed_layout.addLayout(fallback_quality_layout)

        mix_limit_layout = QHBoxLayout()
        self.mix_label = QLabel(tr("mix_limit_lbl"))
        self.mix_combo = QComboBox()
        self.mix_combo.addItem("25", 25)
        self.mix_combo.addItem("50", 50)
        self.mix_combo.addItem("100", 100)
        self.mix_combo.addItem("200", 200)
        self.mix_combo.addItem("400", 400)
        self.mix_combo.addItem(tr("mix_custom"), -1)
        self.mix_combo.setFixedWidth(110)
        self.mix_custom_spin = QSpinBox()
        self.mix_custom_spin.setRange(1, 500)
        self.mix_custom_spin.setFixedWidth(80)
        self.mix_custom_spin.hide()

        def on_mix_combo_changed():
            if self.mix_combo.currentData() == -1:
                self.mix_custom_spin.show()
            else:
                self.mix_custom_spin.hide()
            self.settings_changed.emit()

        self.mix_combo.currentIndexChanged.connect(on_mix_combo_changed)
        self.mix_custom_spin.valueChanged.connect(self.settings_changed.emit)

        mix_limit_layout.addWidget(self.mix_label)
        mix_limit_layout.addWidget(self.mix_combo)
        mix_limit_layout.addWidget(self.mix_custom_spin)
        mix_limit_layout.addStretch()
        box_speed_layout.addLayout(mix_limit_layout)
        downloads_layout.addWidget(box_speed)

        box_cookies, box_cookies_layout = self.create_group_box(tr("set_cookies"))
        cookies_src_layout = QHBoxLayout()
        self.cookies_src_label = QLabel(tr("cookies_source_label"))
        self.cookies_src_combo = QComboBox()
        self.cookies_src_combo.addItem(tr("cookies_none"), "none")
        self.cookies_src_combo.addItem("Chrome", "chrome")
        self.cookies_src_combo.addItem("Firefox", "firefox")
        self.cookies_src_combo.addItem("Edge", "edge")
        self.cookies_src_combo.addItem("Brave", "brave")
        self.cookies_src_combo.addItem("Opera", "opera")
        self.cookies_src_combo.addItem("Safari", "safari")
        self.cookies_src_combo.addItem("Vivaldi", "vivaldi")
        self.cookies_src_combo.addItem(tr("cookies_custom"), "custom")
        self.cookies_src_combo.setFixedWidth(180)

        cookies_src_layout.addWidget(self.cookies_src_label)
        cookies_src_layout.addWidget(self.cookies_src_combo)
        cookies_src_layout.addStretch()
        box_cookies_layout.addLayout(cookies_src_layout)

        self.cookies_path_layout = QHBoxLayout()
        self.cookies_path_label = QLabel(tr("cookies_file_label"))
        self.btn_browse_cookies = QPushButton(tr("btn_browse_cookies"))
        self.btn_browse_cookies.setIconSize(QSize(16, 16))
        self.btn_browse_cookies.setFixedWidth(150)
        self.btn_browse_cookies.clicked.connect(self.browse_cookies_requested.emit)

        self.cookies_path_layout.addWidget(self.cookies_path_label)
        self.cookies_path_layout.addWidget(self.btn_browse_cookies)
        self.cookies_path_layout.addStretch()
        box_cookies_layout.addLayout(self.cookies_path_layout)

        downloads_layout.addWidget(box_cookies)

        box_network, box_network_layout = self.create_group_box(tr("advanced_network_options"))
        proxy_layout = QHBoxLayout()
        self.proxy_label = QLabel(tr("proxy_label"))
        self.proxy_input = QLineEdit()
        self.proxy_input.setClearButtonEnabled(True)
        self.proxy_input.setPlaceholderText(tr("proxy_placeholder"))
        proxy_layout.addWidget(self.proxy_label)
        proxy_layout.addWidget(self.proxy_input, 1)
        box_network_layout.addLayout(proxy_layout)

        args_layout = QHBoxLayout()
        self.custom_ytdlp_args_label = QLabel(tr("custom_ytdlp_args_label"))
        self.custom_ytdlp_args_input = QLineEdit()
        self.custom_ytdlp_args_input.setClearButtonEnabled(True)
        self.custom_ytdlp_args_input.setPlaceholderText(tr("custom_ytdlp_args_placeholder"))
        args_layout.addWidget(self.custom_ytdlp_args_label)
        args_layout.addWidget(self.custom_ytdlp_args_input, 1)
        box_network_layout.addLayout(args_layout)
        downloads_layout.addWidget(box_network)

