from PyQt6.QtCore import (
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
)
from PyQt6.QtGui import QBrush, QColor, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
)

from utils.settings_protocol import SettingsProvider


class SidebarNavButton(QPushButton):
    """Sidebar page button with deterministic RTL/LTR content placement.

    QPushButton's built-in icon/text layout can vary by platform style.  The
    sidebar needs a stable layout: icon at the language edge, with the label
    immediately beside it and aligned toward that same edge.  Only the button
    content is custom-painted; normal QPushButton interaction, checked state,
    signals, tooltips, and stylesheet backgrounds remain intact.
    """

    CONTENT_PADDING = 12
    CONTENT_GAP = 9

    def _contents_rect(self):
        """Use the full button width, inset only by our explicit horizontal padding."""
        contents = self.rect().adjusted(self.CONTENT_PADDING, 0, -self.CONTENT_PADDING, 0)
        return contents if not contents.isEmpty() else self.rect()

    def _content_geometry(self, contents_rect: QRect):
        """Return icon and text rectangles anchored to the current language edge."""
        if contents_rect.isEmpty():
            return QRect(), QRect()

        has_icon = not self.icon().isNull()
        has_text = bool(self.text())

        if not has_icon:
            return QRect(), QRect(contents_rect)

        icon_size = self.iconSize()
        icon_width = min(icon_size.width(), contents_rect.width())
        icon_height = min(icon_size.height(), contents_rect.height())
        icon_y = contents_rect.top() + (contents_rect.height() - icon_height) // 2

        if not has_text:
            icon_x = contents_rect.left() + (contents_rect.width() - icon_width) // 2
            return QRect(icon_x, icon_y, icon_width, icon_height), QRect()

        is_rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        if is_rtl:
            icon_x = contents_rect.right() - icon_width + 1
            text_left = contents_rect.left()
            text_right = icon_x - self.CONTENT_GAP - 1
            text_rect = QRect(
                text_left,
                contents_rect.top(),
                max(0, text_right - text_left + 1),
                contents_rect.height(),
            )
        else:
            icon_x = contents_rect.left()
            text_left = icon_x + icon_width + self.CONTENT_GAP
            text_right = contents_rect.right()
            text_rect = QRect(
                text_left,
                contents_rect.top(),
                max(0, text_right - text_left + 1),
                contents_rect.height(),
            )

        return QRect(icon_x, icon_y, icon_width, icon_height), text_rect

    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # Keep the native/QSS button surface, hover, pressed, and checked states.
        self.style().drawControl(QStyle.ControlElement.CE_PushButtonBevel, option, painter, self)

        # Do not use SE_PushButtonContents here: some platform styles return a
        # content rect sized around the default icon/text group rather than the
        # full button width, which anchors Arabic labels toward the left.
        contents = self._contents_rect()
        icon_rect, text_rect = self._content_geometry(contents)

        icon = self.icon()
        if not icon.isNull() and icon_rect.isValid() and not icon_rect.isEmpty():
            mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
            state = QIcon.State.On if self.isChecked() else QIcon.State.Off
            icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter, mode, state)

        text = self.text()
        if text and text_rect.isValid() and not text_rect.isEmpty():
            is_rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
            painter.setFont(self.font())
            painter.setPen(self.palette().color(self.foregroundRole()))
            painter.setLayoutDirection(
                Qt.LayoutDirection.RightToLeft if is_rtl else Qt.LayoutDirection.LeftToRight
            )

            # Avoid AlignRight/AlignLeft flags here. Some Qt platform styles
            # mirror text alignment under RTL, which can leave the label at
            # the far left while the icon is correctly anchored on the right.
            # Position the text baseline explicitly so the label stays next
            # to the icon on the language edge on every platform.
            text_x, text_baseline, display_text = self._text_draw_position(
                text_rect, text, painter.fontMetrics(), is_rtl
            )
            if display_text:
                painter.drawText(text_x, text_baseline, display_text)

    @staticmethod
    def _text_draw_position(text_rect, text, font_metrics, is_rtl):
        """Return an explicit baseline position for edge-aligned sidebar text."""
        available_width = max(0, text_rect.width())
        if available_width <= 0:
            return text_rect.left(), text_rect.top(), ""

        elide_mode = Qt.TextElideMode.ElideLeft if is_rtl else Qt.TextElideMode.ElideRight
        display_text = font_metrics.elidedText(text, elide_mode, available_width)
        text_width = min(font_metrics.horizontalAdvance(display_text), available_width)

        text_x = text_rect.right() - text_width + 1 if is_rtl else text_rect.left()
        text_baseline = (
            text_rect.top()
            + (text_rect.height() - font_metrics.height()) // 2
            + font_metrics.ascent()
        )
        return text_x, text_baseline, display_text


class ToggleSwitch(QAbstractButton):
    def __init__(self, parent=None, theme_manager=None):
        super().__init__(parent)
        if theme_manager is None:
            raise ValueError("ToggleSwitch requires a theme manager")
        self.theme_manager = theme_manager
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.setFixedSize(46, 22)
        self._thumb_position = 3.0
        self._animation = QPropertyAnimation(self, b"thumb_position", self)
        self._animation.setDuration(120)
        self.toggled.connect(self.start_animation)

    def setChecked(self, checked):
        super().setChecked(checked)
        if self.signalsBlocked():
            self._thumb_position = 25.0 if checked else 3.0
            self.update()

    @pyqtProperty(float)
    def thumb_position(self):
        return self._thumb_position

    @thumb_position.setter
    def thumb_position(self, pos):
        self._thumb_position = pos
        self.update()

    def start_animation(self, checked):
        start = 3.0 if not checked else 25.0
        end = 25.0 if checked else 3.0
        self._animation.setStartValue(start)
        self._animation.setEndValue(end)
        self._animation.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _off_color = "#475569" if self.theme_manager.is_dark() else "#cbd5e1"
        track_color = (
            QColor(self.theme_manager.get_accent_hex()) if self.isChecked() else QColor(_off_color)
        )
        if not self.isEnabled():
            track_color = QColor(128, 128, 128, 60)
        painter.setBrush(QBrush(track_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, 46, 22, 11, 11)
        thumb_color = QColor(255, 255, 255)
        if not self.isEnabled():
            thumb_color = QColor(180, 180, 180)
        painter.setBrush(QBrush(thumb_color))
        painter.drawEllipse(int(self._thumb_position), 3, 16, 16)


class NotificationBellButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(32, 32)
        self.setFlat(True)
        self.setObjectName("BellBtn")
        self.setStyleSheet("""
            QPushButton#BellBtn { border-radius: 16px; border: none; background: transparent; }
            QPushButton#BellBtn:hover { background-color: rgba(128, 128, 128, 0.2); }
        """)
        self.has_notifications = False
        self.pulse_radius = 3.5
        self.pulse_timer = QTimer(self)
        self.pulse_timer.timeout.connect(self.animate_pulse)
        self.pulse_grow = True

    def set_has_notifications(self, has_notif):
        if self.has_notifications != has_notif:
            self.has_notifications = has_notif
            if has_notif:
                self.pulse_timer.start(150)
            else:
                self.pulse_timer.stop()
            self.update()

    def animate_pulse(self):
        if not self.has_notifications:
            return
        if self.pulse_grow:
            self.pulse_radius += 0.4
            if self.pulse_radius >= 6.5:
                self.pulse_grow = False
        else:
            self.pulse_radius -= 0.4
            if self.pulse_radius <= 3.5:
                self.pulse_grow = True
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.has_notifications:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pulse_color = QColor(239, 68, 68, 80)
            painter.setBrush(QBrush(pulse_color))
            painter.setPen(Qt.PenStyle.NoPen)
            center_x = self.width() - 6.5
            center_y = 5.5
            painter.drawEllipse(
                QRectF(
                    center_x - self.pulse_radius,
                    center_y - self.pulse_radius,
                    self.pulse_radius * 2,
                    self.pulse_radius * 2,
                )
            )
            dot_color = QColor("#ef4444")
            painter.setBrush(QBrush(dot_color))
            painter.drawEllipse(QRectF(center_x - 3.0, center_y - 3.0, 6.0, 6.0))

    def showEvent(self, event):
        super().showEvent(event)
        if self.has_notifications and not self.pulse_timer.isActive():
            self.pulse_timer.start(150)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.pulse_timer.stop()


class DownloadProgressButton(QPushButton):
    def __init__(self, parent=None, theme_manager=None):
        super().__init__(parent)
        if theme_manager is None:
            raise ValueError("DownloadProgressButton requires a theme manager")
        self.theme_manager = theme_manager
        self.setFixedSize(32, 32)
        self.setFlat(True)
        self.setObjectName("DlProgressBtn")
        self.setStyleSheet("""
            QPushButton#DlProgressBtn { border-radius: 16px; border: none; background: transparent; }
            QPushButton#DlProgressBtn:hover { background-color: rgba(128, 128, 128, 0.2); }
        """)
        self.percentage = 0.0
        self.is_active = False

    def set_progress(self, percentage, is_active=True):
        self.percentage = percentage
        self.is_active = is_active
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.is_active and self.percentage > 0:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen_track = QPen(QColor(128, 128, 128, 40), 2)
            painter.setPen(pen_track)
            painter.drawEllipse(2, 2, 28, 28)
            pen_arc = QPen(QColor(self.theme_manager.get_accent_hex()), 2)
            pen_arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen_arc)
            span_angle = -int(self.percentage * 3.6 * 16)
            painter.drawArc(2, 2, 28, 28, 90 * 16, span_angle)


class NetworkSpeedWidget(QPushButton):
    """
    مكون ذكي في الشريط العلوي يعرض حالة شبكة الإنترنت (Wi-Fi / Wi-Fi Off)
    وقراءة السرعة الحية للمستهلك الإجمالي للتطبيق (0 KB/s, 1.5 MB/s, Offline).
    """

    def __init__(
        self, parent=None, settings_provider: SettingsProvider | None = None, theme_manager=None
    ):
        super().__init__(parent)
        self.settings_provider = settings_provider or getattr(parent, "settings_manager", None)
        if theme_manager is None:
            raise ValueError("NetworkSpeedWidget requires a theme manager")
        self.theme_manager = theme_manager
        self.setObjectName("NetworkSpeedWidget")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        self.setFlat(True)
        from utils.locales import resolve_lang

        language = (
            self.settings_provider.get("language", "system") if self.settings_provider else "system"
        )
        _lang = resolve_lang(language)
        if _lang == "ar":
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.is_connected = True
        self._last_connected = True
        self.current_speed_str = ""
        self.update_style()
        self.setText("")

    def update_style(self):
        from gui.icons import get_colored_icon

        accent_hex = self.theme_manager.get_accent_hex()

        if self.is_connected:
            from utils.formatting import hex_to_rgba

            icon = get_colored_icon("assets/icons/wifi.svg", accent_hex)
            self.setStyleSheet(f"""
                QPushButton#NetworkSpeedWidget {{
                    background-color: {hex_to_rgba(accent_hex, 0.08)};
                    border: 1px solid {hex_to_rgba(accent_hex, 0.2)};
                    border-radius: 15px;
                    padding: 2px 10px;
                    color: {accent_hex};
                    font-size: 11px;
                    font-weight: bold;
                }}
                QPushButton#NetworkSpeedWidget:hover {{
                    background-color: {hex_to_rgba(accent_hex, 0.16)};
                    border-color: {accent_hex};
                }}
            """)
        else:
            icon = get_colored_icon("assets/icons/wifi-off.svg", "#ef4444")
            self.setStyleSheet("""
                QPushButton#NetworkSpeedWidget {
                    background-color: rgba(239, 68, 68, 0.1);
                    border: 1px solid rgba(239, 68, 68, 0.3);
                    border-radius: 15px;
                    padding: 2px 10px;
                    color: #ef4444;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton#NetworkSpeedWidget:hover {
                    background-color: rgba(239, 68, 68, 0.2);
                }
            """)
        self.setIcon(icon)
        self.setIconSize(QSize(15, 15))

    def update_speed(self, is_connected, speed_bytes_per_sec):
        from utils.locales import tr

        if getattr(self, "_last_connected", None) != is_connected:
            self._last_connected = is_connected
            self.is_connected = is_connected
            self.update_style()
        else:
            self.is_connected = is_connected

        if not is_connected:
            self.setText(f" {tr('network_offline')}")
            self.setToolTip(tr("network_offline_tooltip"))
            return

        if speed_bytes_per_sec <= 0:
            self.current_speed_str = ""
            self.setText("")
            self.setToolTip(tr("network_online_tooltip"))
        else:
            kb = speed_bytes_per_sec / 1024
            mb = kb / 1024
            if mb >= 1.0:
                self.current_speed_str = f"{mb:.1f} MB/s"
            else:
                self.current_speed_str = f"{kb:.0f} KB/s"
            self.setText(f"{self.current_speed_str} ")
            self.setToolTip(f"{tr('network_online_tooltip')}: {self.current_speed_str}")
