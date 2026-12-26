"""Video/audio container and subtitle-output preferences section."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout

from gui.components.buttons import ToggleSwitch
from gui.components.settings.sections.base import SettingsSectionBase
from gui.icons import get_colored_icon
from utils.locales import tr


class OutputSettingsSection(SettingsSectionBase):
    def __init__(self, theme_manager, parent=None, *, settings_manager=None, main_app=None):
        super().__init__(theme_manager, parent, settings_manager=settings_manager, main_app=main_app)
        self._build_ui()

    def _build_ui(self):
        output_layout = QVBoxLayout(self)
        output_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        output_layout.setSpacing(15)
        output_layout.setContentsMargins(0, 0, 0, 0)
        box_vid_out, box_vid_out_layout = self.create_group_box(tr("video_subtitle_integration"))
        video_container_layout = QHBoxLayout()
        self.video_container_lbl = QLabel(tr("video_container_label"))
        self.video_container_combo = QComboBox()
        self.video_container_combo.setFixedWidth(180)
        self.video_container_combo.addItem("MP4", "mp4")
        self.video_container_combo.addItem("MKV", "mkv")
        self.video_container_combo.addItem("MOV", "mov")
        self.video_container_combo.addItem("WebM", "webm")
        video_container_layout.addWidget(self.video_container_lbl)
        video_container_layout.addWidget(self.video_container_combo)
        video_container_layout.addStretch()
        box_vid_out_layout.addLayout(video_container_layout)
        embed_layout = QHBoxLayout()
        self.embed_subtitles_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.embed_subtitles_lbl = QLabel(tr("embed_subtitles_label"))
        self.embed_subtitles_lbl.setStyleSheet("background: transparent;")
        self.embed_subtitles_info_icon = QLabel()
        self.embed_subtitles_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                16, 16
            )
        )
        self.embed_subtitles_info_icon.setToolTip(tr("embed_subtitles_tooltip"))

        self.autoplay_subtitles_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.autoplay_subtitles_lbl = QLabel(tr("autoplay_subtitles_label"))
        self.autoplay_subtitles_lbl.setStyleSheet("background: transparent;")
        self.autoplay_info_icon = QLabel()
        self.autoplay_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                16, 16
            )
        )
        self.autoplay_info_icon.setToolTip(tr("autoplay_subtitles_tooltip"))

        embed_layout.addWidget(self.embed_subtitles_cb)
        embed_layout.addWidget(self.embed_subtitles_lbl)
        embed_layout.addWidget(self.embed_subtitles_info_icon)
        embed_layout.addSpacing(20)
        embed_layout.addWidget(self.autoplay_subtitles_cb)
        embed_layout.addWidget(self.autoplay_subtitles_lbl)
        embed_layout.addWidget(self.autoplay_info_icon)
        embed_layout.addStretch()
        box_vid_out_layout.addLayout(embed_layout)
        external_sub_layout = QHBoxLayout()
        self.external_sub_lbl = QLabel(tr("external_sub_format_label"))
        self.external_sub_combo = QComboBox()
        self.external_sub_combo.setFixedWidth(180)
        self.external_sub_combo.addItem("SRT", "srt")
        self.external_sub_combo.addItem("ASS", "ass")
        self.external_sub_combo.addItem("VTT", "vtt")
        external_sub_layout.addWidget(self.external_sub_lbl)
        external_sub_layout.addWidget(self.external_sub_combo)
        external_sub_layout.addStretch()
        box_vid_out_layout.addLayout(external_sub_layout)
        output_layout.addWidget(box_vid_out)
        box_aud_out, box_aud_out_layout = self.create_group_box(tr("audio_subtitle_integration"))
        audio_container_layout = QHBoxLayout()
        self.audio_container_lbl = QLabel(tr("audio_container_label"))
        self.audio_container_combo = QComboBox()
        self.audio_container_combo.setFixedWidth(180)
        self.audio_container_combo.addItem("MP3", "mp3")
        self.audio_container_combo.addItem("M4A", "m4a")
        self.audio_container_combo.addItem("MP4", "mp4")
        self.audio_container_combo.addItem("MKV", "mkv")
        audio_container_layout.addWidget(self.audio_container_lbl)
        audio_container_layout.addWidget(self.audio_container_combo)
        audio_container_layout.addStretch()
        box_aud_out_layout.addLayout(audio_container_layout)
        audio_sub_layout = QHBoxLayout()
        self.audio_sub_lbl = QLabel(tr("audio_sub_format_label"))
        self.audio_sub_combo = QComboBox()
        self.audio_sub_combo.setFixedWidth(180)
        self.audio_sub_combo.addItem(tr("lrc_format_label"), "lrc")
        self.audio_sub_combo.addItem("SRT", "srt")
        self.audio_sub_combo.addItem("VTT", "vtt")
        self.audio_sub_combo.addItem("ASS", "ass")
        audio_sub_layout.addWidget(self.audio_sub_lbl)
        audio_sub_layout.addWidget(self.audio_sub_combo)
        audio_sub_layout.addStretch()
        box_aud_out_layout.addLayout(audio_sub_layout)

        lyrics_layout = QHBoxLayout()
        self.embed_audio_lyrics_cb = ToggleSwitch(theme_manager=self.theme_manager)
        self.embed_audio_lyrics_lbl = QLabel(tr("embed_audio_lyrics_label"))
        self.embed_audio_lyrics_lbl.setStyleSheet("background: transparent;")
        self.embed_audio_lyrics_info_icon = QLabel()
        self.embed_audio_lyrics_info_icon.setPixmap(
            get_colored_icon("assets/icons/info.svg", self.theme_manager.get_theme_color()).pixmap(
                16, 16
            )
        )
        self.embed_audio_lyrics_info_icon.setToolTip(tr("embed_audio_lyrics_tooltip"))
        lyrics_layout.addWidget(self.embed_audio_lyrics_cb)
        lyrics_layout.addWidget(self.embed_audio_lyrics_lbl)
        lyrics_layout.addWidget(self.embed_audio_lyrics_info_icon)
        lyrics_layout.addStretch()
        box_aud_out_layout.addLayout(lyrics_layout)
        output_layout.addWidget(box_aud_out)

        self.video_container_combo.currentIndexChanged.connect(self.save_output_settings)
        self.embed_subtitles_cb.toggled.connect(self.toggle_video_sub_widgets)
        self.embed_subtitles_cb.toggled.connect(self.save_output_settings)
        self.autoplay_subtitles_cb.toggled.connect(self.save_output_settings)
        self.external_sub_combo.currentIndexChanged.connect(self.save_output_settings)
        self.audio_sub_combo.currentIndexChanged.connect(self.save_output_settings)
        self.audio_container_combo.currentIndexChanged.connect(self.save_output_settings)
        self.embed_audio_lyrics_cb.toggled.connect(self.save_output_settings)

    def toggle_video_sub_widgets(self):
        """👁️ Hide/show external format widgets and enable/disable autoplay"""
        is_embedded = self.embed_subtitles_cb.isChecked()
        self.autoplay_subtitles_cb.setEnabled(is_embedded)
        self.autoplay_info_icon.setEnabled(is_embedded)
        self.external_sub_lbl.setVisible(not is_embedded)
        self.external_sub_combo.setVisible(not is_embedded)


    def load_output_settings(self):
        """قراءة تفضيلات صيغة الملف الخارج والترجمات المتقدمة"""
        mgr = self.main_app.settings_manager
        video_container = mgr.get("video_container", "mp4")
        embed_subtitles = mgr.get("embed_subtitles", False)
        autoplay_subtitles = mgr.get("autoplay_subtitles", False)
        external_sub_format = mgr.get("external_sub_format", "srt")
        audio_sub_format = mgr.get("audio_sub_format", "lrc")
        embed_audio_lyrics = mgr.get("embed_audio_sub", True)
        audio_container = mgr.get("audio_container", "mp3")

        self.video_container_combo.blockSignals(True)
        self.embed_subtitles_cb.blockSignals(True)
        self.autoplay_subtitles_cb.blockSignals(True)
        self.external_sub_combo.blockSignals(True)
        self.audio_sub_combo.blockSignals(True)
        self.audio_container_combo.blockSignals(True)
        self.embed_audio_lyrics_cb.blockSignals(True)
        idx = self.video_container_combo.findData(video_container)
        if idx != -1:
            self.video_container_combo.setCurrentIndex(idx)
        self.embed_subtitles_cb.setChecked(embed_subtitles)
        self.autoplay_subtitles_cb.setChecked(autoplay_subtitles)
        idx = self.external_sub_combo.findData(external_sub_format)
        if idx != -1:
            self.external_sub_combo.setCurrentIndex(idx)
        idx = self.audio_sub_combo.findData(audio_sub_format)
        if idx != -1:
            self.audio_sub_combo.setCurrentIndex(idx)
        idx = self.audio_container_combo.findData(audio_container)
        if idx != -1:
            self.audio_container_combo.setCurrentIndex(idx)
        self.embed_audio_lyrics_cb.setChecked(embed_audio_lyrics)
        self.video_container_combo.blockSignals(False)
        self.embed_subtitles_cb.blockSignals(False)
        self.autoplay_subtitles_cb.blockSignals(False)
        self.external_sub_combo.blockSignals(False)
        self.audio_sub_combo.blockSignals(False)
        self.audio_container_combo.blockSignals(False)
        self.embed_audio_lyrics_cb.blockSignals(False)
        self.toggle_video_sub_widgets()


    def save_output_settings(self):
        """حفظ تفضيلات صيغة الملف الخارج والترجمات المتقدمة دفعة واحدة"""
        mgr = self.main_app.settings_manager
        mgr.set_many(
            {
                "video_container": self.video_container_combo.currentData(),
                "embed_subtitles": self.embed_subtitles_cb.isChecked(),
                "autoplay_subtitles": self.autoplay_subtitles_cb.isChecked(),
                "external_sub_format": self.external_sub_combo.currentData(),
                "audio_sub_format": self.audio_sub_combo.currentData(),
                "audio_container": self.audio_container_combo.currentData(),
                "embed_audio_sub": self.embed_audio_lyrics_cb.isChecked(),
            }
        )


    def retranslate_ui(self):
        self.video_container_lbl.setText(tr("video_container_label"))
        self.embed_subtitles_lbl.setText(tr("embed_subtitles_label"))
        self.embed_subtitles_info_icon.setToolTip(tr("embed_subtitles_tooltip"))
        self.autoplay_subtitles_lbl.setText(tr("autoplay_subtitles_label"))
        self.autoplay_info_icon.setToolTip(tr("autoplay_subtitles_tooltip"))
        self.external_sub_lbl.setText(tr("external_sub_format_label"))
        self.audio_container_lbl.setText(tr("audio_container_label"))
        self.audio_sub_lbl.setText(tr("audio_sub_format_label"))
        self.audio_sub_combo.setItemText(0, tr("lrc_format_label"))
        self.embed_audio_lyrics_lbl.setText(tr("embed_audio_lyrics_label"))
        self.embed_audio_lyrics_info_icon.setToolTip(tr("embed_audio_lyrics_tooltip"))

    def update_icon_colors(self, icon_color):
        for label in (
            self.embed_subtitles_info_icon,
            self.autoplay_info_icon,
            self.embed_audio_lyrics_info_icon,
        ):
            label.setPixmap(
                get_colored_icon("assets/icons/info.svg", icon_color).pixmap(16, 16)
            )
