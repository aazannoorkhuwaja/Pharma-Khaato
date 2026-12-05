"""Accessible native tender button with its icon above, or beside, the label."""
from PySide6.QtCore import Qt, QRect, QSize
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QPushButton, QStylePainter, QStyleOptionButton, QStyle

TALL_HEIGHT = 58
COMPACT_HEIGHT = 40
ICON = 18  # compact icon size
GAP = 6  # between a compact icon and its label


class PaymentTile(QPushButton):
    """Tender choice. Compact tiles are short enough for 720-768 px screens."""

    _compact = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMinimumHeight(TALL_HEIGHT)

    def set_compact(self, compact: bool):
        compact = bool(compact)
        if compact != self._compact:
            self._compact = compact
            self.setMinimumHeight(COMPACT_HEIGHT if compact else TALL_HEIGHT)
            self.updateGeometry()
            self.update()

    def is_compact(self) -> bool:
        return self._compact

    def sizeHint(self):
        size = super().sizeHint()
        height = COMPACT_HEIGHT if self._compact else max(TALL_HEIGHT, size.height())
        return QSize(max(66, self.fontMetrics().horizontalAdvance(self.text()) + 14), height)

    def paintEvent(self, event):
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ''
        option.icon = type(self.icon())()
        painter.drawControl(QStyle.CE_PushButton, option)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(QPalette.ButtonText if self.isEnabled() else QPalette.PlaceholderText))
        metrics = self.fontMetrics()
        if self._compact:
            # Icon beside the label when both fit; otherwise the label alone,
            # because the tender name matters more than its picture.
            text_width = metrics.horizontalAdvance(self.text())
            if self.width() >= text_width + ICON + GAP + 12:
                left = (self.width() - (ICON + GAP + text_width)) // 2
                self.icon().paint(painter, QRect(left, (self.height() - ICON) // 2, ICON, ICON))
                painter.drawText(QRect(left + ICON + GAP, 0, text_width + 2, self.height()),
                                 Qt.AlignVCenter | Qt.AlignLeft, self.text())
                return
            text_rect = QRect(3, 0, self.width() - 6, self.height())
        else:
            self.icon().paint(painter, QRect((self.width() - 20) // 2, 7, 20, 20))
            text_rect = QRect(3, 28, self.width() - 6, self.height() - 30)
        painter.drawText(text_rect, Qt.AlignCenter, metrics.elidedText(self.text(), Qt.ElideRight, self.width() - 6))
