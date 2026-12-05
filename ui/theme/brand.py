"""Pharma Khaato brand mark: the khata capsule.

A medicine capsule whose white half is a ruled khata (ledger) page. The small
variant drops the ledger lines, which blur below 32 px.
"""

import os
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap

_ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_BRAND_DIR = os.path.join(_ROOT, "ui", "theme", "brand")
MARK = os.path.join(_BRAND_DIR, "pharma-khaato.svg")
MARK_SMALL = os.path.join(_BRAND_DIR, "pharma-khaato-small.svg")
SMALL_LIMIT = 24


def _render(path, size, device_pixel_ratio=1.0):
    from PySide6.QtSvg import QSvgRenderer

    pixels = max(1, round(size * device_pixel_ratio))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(path).render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    return pixmap


def brand_pixmap(size, device_pixel_ratio=1.0):
    """The mark at ``size`` logical pixels, using the small drawing when tiny."""
    return _render(MARK_SMALL if size <= SMALL_LIMIT else MARK, size, device_pixel_ratio)


def brand_icon():
    """Window, taskbar and dialog icon with a crisp drawing at every size."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(brand_pixmap(size))
    return icon
