"""Qt model/view widgets used by the playlist preview panel."""

from PyQt6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    QRect,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListView,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
)


class PlaylistItemSkeleton(QFrame):
    """
    كارت فيديو هيكلي نابض (Pulse Shimmer) يظهر داخل قائمة التشغيل أثناء جلب العناصر.
    يحاكي تصميم كارت الفيديو الحقيقي (مؤشر التحديد، رقم الترتيب، الصورة المصغرة، سطر العنوان والمدة).
    """

    def __init__(self, parent=None, theme_manager=None):
        super().__init__(parent)
        if theme_manager is None:
            raise ValueError("PlaylistItemSkeleton requires a theme manager")
        self.theme_manager = theme_manager
        self.setObjectName("PlaylistItemSkeleton")
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._alpha = 90
        self._direction = 1

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._pulse_tick)

        self._initUI()
        self._apply_style()

    def _initUI(self):
        row_layout = QHBoxLayout(self)
        row_layout.setContentsMargins(14, 8, 16, 8)
        row_layout.setSpacing(14)
        row_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 1. Circular check indicator placeholder
        self.check_box = QFrame(self)
        self.check_box.setFixedSize(18, 18)
        row_layout.addWidget(self.check_box)

        # 2. Number placeholder
        self.num_box = QFrame(self)
        self.num_box.setFixedSize(18, 14)
        row_layout.addWidget(self.num_box)

        # 3. Video thumbnail placeholder (80x45)
        self.thumb_box = QFrame(self)
        self.thumb_box.setFixedSize(80, 45)
        row_layout.addWidget(self.thumb_box)

        # 4. Details lines placeholder
        details_layout = QVBoxLayout()
        details_layout.setSpacing(6)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.title_bar = QFrame(self)
        self.title_bar.setFixedHeight(14)
        self.title_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.title_bar.setMaximumWidth(280)
        details_layout.addWidget(self.title_bar)

        self.meta_bar = QFrame(self)
        self.meta_bar.setFixedHeight(10)
        self.meta_bar.setFixedWidth(130)
        details_layout.addWidget(self.meta_bar)

        row_layout.addLayout(details_layout, stretch=1)

    def _pulse_tick(self):
        self._alpha += 4 * self._direction
        if self._alpha >= 170:
            self._direction = -1
        elif self._alpha <= 70:
            self._direction = 1
        self._apply_style()

    def _get_is_dark(self):
        return self.theme_manager.is_dark()

    def _apply_style(self):
        is_dark = self._get_is_dark()
        a_frac = self._alpha / 255.0

        if is_dark:
            bg_row = f"rgba(13, 21, 39, {0.6 + a_frac * 0.3:.2f})"
            border_row = f"rgba(51, 65, 85, {0.4 + a_frac * 0.4:.2f})"
            inner_fill = f"rgba(71, 85, 105, {a_frac:.2f})"
        else:
            bg_row = f"rgba(241, 245, 249, {0.6 + a_frac * 0.3:.2f})"
            border_row = f"rgba(203, 213, 225, {0.5 + a_frac * 0.4:.2f})"
            inner_fill = f"rgba(148, 163, 184, {a_frac * 0.8:.2f})"

        self.setStyleSheet(f"""
            QFrame#PlaylistItemSkeleton {{
                background-color: {bg_row};
                border: 1.5px solid {border_row};
                border-radius: 10px;
            }}
        """)
        self.check_box.setStyleSheet(
            f"background-color: {inner_fill}; border: none; border-radius: 9px;"
        )
        self.num_box.setStyleSheet(
            f"background-color: {inner_fill}; border: none; border-radius: 3px;"
        )
        self.thumb_box.setStyleSheet(
            f"background-color: {inner_fill}; border: none; border-radius: 6px;"
        )
        self.title_bar.setStyleSheet(
            f"background-color: {inner_fill}; border: none; border-radius: 4px;"
        )
        self.meta_bar.setStyleSheet(
            f"background-color: {inner_fill}; border: none; border-radius: 3px;"
        )

    def showEvent(self, event):
        self._alpha = 90
        self._direction = 1
        self._apply_style()
        self.timer.start(35)
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)


class PlaylistListModel(QAbstractListModel):
    """Keeps the complete playlist data without creating one QWidget per entry."""

    selection_changed = pyqtSignal()

    EntryRole = int(Qt.ItemDataRole.UserRole) + 1
    ThumbnailRole = int(Qt.ItemDataRole.UserRole) + 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries = []
        self._selected = []
        self._selected_count = 0

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._entries)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._entries):
            return None

        row = index.row()
        entry = self._entries[row]
        if role == Qt.ItemDataRole.DisplayRole:
            return entry.get("title", "")
        if role == self.EntryRole:
            return entry
        if role == self.ThumbnailRole:
            return entry.get("thumb_pixmap")
        if role == Qt.ItemDataRole.CheckStateRole:
            return Qt.CheckState.Checked if self._selected[row] else Qt.CheckState.Unchecked
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsUserCheckable
        )

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if (
            role != Qt.ItemDataRole.CheckStateRole
            or not index.isValid()
            or not 0 <= index.row() < len(self._selected)
        ):
            return False

        selected = getattr(value, "value", value) == Qt.CheckState.Checked.value
        row = index.row()
        if self._selected[row] == selected:
            return True

        self._selected_count += 1 if selected else -1
        self._selected[row] = selected
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
        self.selection_changed.emit()
        return True

    def set_entries(self, entries):
        self.beginResetModel()
        self._entries = list(entries or [])
        self._selected = [True] * len(self._entries)
        self._selected_count = len(self._selected)
        self.endResetModel()

    def entry_at(self, row):
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def toggle(self, row):
        if 0 <= row < len(self._selected):
            index = self.index(row, 0)
            state = Qt.CheckState.Unchecked if self._selected[row] else Qt.CheckState.Checked
            self.setData(index, state, Qt.ItemDataRole.CheckStateRole)

    def set_all_selected(self, selected):
        if not self._selected:
            return
        selected = bool(selected)
        if all(value == selected for value in self._selected):
            return
        self._selected = [selected] * len(self._selected)
        self._selected_count = len(self._selected) if selected else 0
        first = self.index(0, 0)
        last = self.index(len(self._selected) - 1, 0)
        self.dataChanged.emit(first, last, [Qt.ItemDataRole.CheckStateRole])
        self.selection_changed.emit()

    def selected_entries(self):
        return [
            entry for entry, selected in zip(self._entries, self._selected, strict=True) if selected
        ]

    def selection_count(self):
        return self._selected_count

    def set_thumbnail(self, row, pixmap):
        entry = self.entry_at(row)
        if entry is None:
            return False
        entry["thumb_pixmap"] = pixmap
        index = self.index(row, 0)
        self.dataChanged.emit(index, index, [self.ThumbnailRole])
        return True


class PlaylistThumbnailCallback(QObject):
    """Moves thumbnail worker callbacks back onto the GUI thread."""

    def __init__(self, panel, generation, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.generation = generation

    @pyqtSlot(int, bytes)
    def on_loaded(self, index, data):
        self.panel._on_playlist_thumb_loaded(index, data, self.generation)

    @pyqtSlot(int)
    def on_finished(self, index):
        self.panel._on_playlist_thumb_finished(index, self.generation)


class PlaylistItemDelegate(QStyledItemDelegate):
    """Paints playlist rows on demand; off-screen rows have no QWidget instances."""

    def __init__(self, panel, parent=None):
        super().__init__(parent)
        self.panel = panel

    @staticmethod
    def _duration_text(raw_duration):
        if raw_duration in (None, ""):
            return ""
        if isinstance(raw_duration, str) and ":" in raw_duration:
            return raw_duration
        try:
            seconds = int(float(raw_duration))
        except (TypeError, ValueError, OverflowError):
            return str(raw_duration)
        minutes, seconds = divmod(max(0, seconds), 60)
        hours, minutes = divmod(minutes, 60)
        return (
            f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"
        )

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 64)

    def paint(self, painter, option, index):
        """Draw a simple playlist row without custom paths or widget creation."""
        entry = index.data(PlaylistListModel.EntryRole) or {}
        selected = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
        is_dark = self.panel.main_app.theme_manager.get_actual_theme() == "dark"
        accent = QColor(self.panel.main_app.theme_manager.get_accent_hex())
        bg_color = QColor("#0b1424" if is_dark else "#f8fafc")
        border_color = accent if selected else QColor("#1e293b" if is_dark else "#e2e8f0")
        primary = QColor("#f1f5f9" if is_dark else "#0f172a")
        secondary = QColor("#94a3b8" if is_dark else "#64748b")

        painter.save()
        try:
            # Use ordinary rectangles rather than QPainterPath. This keeps the
            # delegate compatible with the QRect supplied by Qt on PyQt6.
            row_rect = option.rect.adjusted(2, 1, -2, -1)
            painter.fillRect(row_rect, bg_color)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(border_color, 1.0))
            painter.drawRect(row_rect.adjusted(0, 0, -1, -1))

            rtl = option.direction == Qt.LayoutDirection.RightToLeft
            show_thumbnail = self.panel._show_playlist_thumbnails
            center_y = row_rect.center().y()
            check_size = 20
            margin = 14
            gap = 14

            if rtl:
                check_x = row_rect.right() - margin - check_size
                number_rect = QRect(check_x - gap - 24, row_rect.top(), 24, row_rect.height())
                if show_thumbnail:
                    thumb_rect = QRect(number_rect.left() - gap - 80, center_y - 22, 80, 45)
                    details_right = thumb_rect.left() - gap
                else:
                    details_right = number_rect.left() - gap
                details_rect = QRect(
                    row_rect.left() + margin,
                    row_rect.top(),
                    max(0, details_right - (row_rect.left() + margin)),
                    row_rect.height(),
                )
            else:
                check_x = row_rect.left() + margin
                number_rect = QRect(
                    check_x + check_size + gap, row_rect.top(), 24, row_rect.height()
                )
                if show_thumbnail:
                    thumb_rect = QRect(number_rect.right() + gap, center_y - 22, 80, 45)
                    details_left = thumb_rect.right() + gap
                else:
                    details_left = number_rect.right() + gap
                details_rect = QRect(
                    details_left,
                    row_rect.top(),
                    max(0, row_rect.right() - margin - details_left),
                    row_rect.height(),
                )

            # Plain circular checkbox indicator.
            check_rect = QRect(check_x, center_y - check_size // 2, check_size, check_size)
            painter.setPen(
                QPen(accent if selected else QColor("#475569" if is_dark else "#94a3b8"), 1.5)
            )
            painter.setBrush(accent if selected else QColor("#152238" if is_dark else "#e2e8f0"))
            painter.drawEllipse(check_rect)
            if selected:
                painter.setPen(
                    QPen(
                        QColor("#ffffff"),
                        2.0,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawLine(
                    check_rect.left() + 5, center_y, check_rect.left() + 8, center_y + 3
                )
                painter.drawLine(
                    check_rect.left() + 8, center_y + 3, check_rect.left() + 15, center_y - 5
                )

            painter.setPen(secondary)
            number_font = QFont(option.font)
            number_font.setPointSize(10)
            number_font.setBold(True)
            painter.setFont(number_font)
            painter.drawText(number_rect, Qt.AlignmentFlag.AlignCenter, f"{index.row() + 1}.")

            if show_thumbnail:
                thumb_rect = thumb_rect.intersected(row_rect)
                pixmap = index.data(PlaylistListModel.ThumbnailRole)
                painter.fillRect(thumb_rect, QColor("#172338" if is_dark else "#e2e8f0"))
                if isinstance(pixmap, QPixmap) and not pixmap.isNull():
                    painter.drawPixmap(thumb_rect, pixmap)

            title_font = QFont(option.font)
            title_font.setPointSize(10)
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.setPen(primary)
            title_metrics = QFontMetrics(title_font)
            title = str(entry.get("title") or "")
            title = title_metrics.elidedText(
                title, Qt.TextElideMode.ElideRight, details_rect.width()
            )
            text_alignment = Qt.AlignmentFlag.AlignVCenter | (
                Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
            )
            title_rect = QRect(details_rect.left(), row_rect.top() + 5, details_rect.width(), 24)
            painter.drawText(title_rect, text_alignment, title)

            uploader = entry.get("uploader") or entry.get("channel") or ""
            duration = self._duration_text(entry.get("duration"))
            meta_parts = [part for part in (duration, uploader) if part]
            if meta_parts:
                meta_font = QFont(option.font)
                meta_font.setPointSize(9)
                painter.setFont(meta_font)
                painter.setPen(secondary)
                meta_metrics = QFontMetrics(meta_font)
                meta_text = meta_metrics.elidedText(
                    "  •  ".join(meta_parts), Qt.TextElideMode.ElideRight, details_rect.width()
                )
                meta_rect = QRect(
                    details_rect.left(), row_rect.top() + 31, details_rect.width(), 20
                )
                painter.drawText(meta_rect, text_alignment, meta_text)
        finally:
            painter.restore()


class PlaylistListView(QListView):
    """A model/view playlist viewport that reports scroll and resize changes."""

    viewport_changed = pyqtSignal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.viewport_changed.emit()

    def showEvent(self, event):
        super().showEvent(event)
        self.viewport_changed.emit()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.viewport_changed.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self.indexAt(event.position().toPoint())
            if index.isValid():
                self.setCurrentIndex(index)
                self.model().toggle(index.row())
                event.accept()
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            index = self.currentIndex()
            if index.isValid():
                self.model().toggle(index.row())
                event.accept()
                return
        super().keyPressEvent(event)
