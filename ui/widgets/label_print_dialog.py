"""Print Code 128 shelf/pack labels for one product.

``render_labels`` draws onto any ``QPaintDevice`` at that device's resolution,
so the on-screen preview, a test image and the label printer share one drawing.
Bars snap to whole device dots: a bar that is a fraction of a dot wide prints
unevenly on thermal printers and scans badly.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPageLayout, QPageSize, QPagedPaintDevice, QPainter, QPixmap
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout,
)

from controllers.inventory_controller import InventoryController
from controllers.settings_controller import SettingsController
from ui.app.async_tasks import AsyncTaskRunner
from ui.widgets.responsive import configure_dialog

DEFAULT_SIZE_MM = (38.0, 25.0)
PREVIEW_DPI = 203  # the common thermal label printer resolution
QUIET_ZONE_MODULES = 10


def _barcode_modules(value):
    try:
        return InventoryController.barcode_modules(value), ""
    except ValueError as exc:
        return None, str(exc)


def _fit_text(painter, text, rect, pixel_size, bold=False, align=Qt.AlignLeft):
    font = QFont(painter.font())
    font.setPixelSize(max(1, int(pixel_size)))
    font.setBold(bold)
    painter.setFont(font)
    elided = QFontMetricsF(font).elidedText(str(text or ""), Qt.ElideRight, rect.width())
    painter.drawText(rect, int(align | Qt.AlignVCenter), elided)


def _draw_bars(painter, rect, modules):
    """Draw module widths centred in ``rect``; returns False when they cannot fit."""
    total = sum(modules) + 2 * QUIET_ZONE_MODULES
    module = math.floor(rect.width() / total)
    if module < 1:
        return False
    x = rect.left() + round((rect.width() - (total - 2 * QUIET_ZONE_MODULES) * module) / 2)
    top = round(rect.top())
    height = round(rect.height())
    for index, width in enumerate(modules):
        span = width * module
        if index % 2 == 0:  # even elements are bars
            painter.fillRect(int(x), top, int(span), height, Qt.black)
        x += span
    return True


def _margin(height):
    return height * 0.04


def bars_fit(rect_mm, modules, dpi=PREVIEW_DPI):
    """True when ``modules`` fit the label at whole dots of a ``dpi`` printer, quiet zones included."""
    width = rect_mm[0] / 25.4 * dpi
    height = rect_mm[1] / 25.4 * dpi
    return math.floor((width - 2 * _margin(height)) / (sum(modules) + 2 * QUIET_ZONE_MODULES)) >= 1


def _render_one(painter, width, height, data):
    margin = _margin(height)
    name_h = height * 0.17
    code_text_h = height * 0.11
    footer_h = height * 0.17
    painter.fillRect(QRectF(0, 0, width, height), Qt.white)
    painter.setPen(QColor(Qt.black))

    inner_w = width - 2 * margin
    _fit_text(painter, data.get("name"), QRectF(margin, margin, inner_w, name_h), name_h * 0.82, bold=True)

    bars_top = margin + name_h + margin * 0.5
    bars_bottom = height - margin - footer_h - code_text_h
    bars = QRectF(margin, bars_top, inner_w, max(1.0, bars_bottom - bars_top))
    barcode = data.get("barcode")
    modules, problem = _barcode_modules(barcode) if barcode else (None, "No barcode yet")
    if modules and _draw_bars(painter, bars, modules):
        _fit_text(painter, barcode, QRectF(margin, bars_bottom, inner_w, code_text_h), code_text_h * 0.85,
                  align=Qt.AlignHCenter)
    else:
        problem = problem or "Barcode is too long for this label size."
        _fit_text(painter, problem, bars, code_text_h * 0.85, align=Qt.AlignHCenter)

    footer = QRectF(margin, height - margin - footer_h, inner_w, footer_h)
    split = footer.width() * (0.54 if data.get("expiry") else 1.0)
    _fit_text(painter, data.get("price"), QRectF(footer.left(), footer.top(), split, footer_h),
              footer_h * 0.75, bold=True)
    if data.get("expiry"):
        gap = footer.width() * 0.03
        _fit_text(painter, "Exp " + data["expiry"],
                  QRectF(footer.left() + split + gap, footer.top(), footer.width() - split - gap, footer_h),
                  footer_h * 0.62, align=Qt.AlignRight)


def render_labels(painter: QPainter, rect_mm: tuple[float, float], data: dict, count: int) -> None:
    """Draw ``count`` labels of ``rect_mm`` (width, height) millimetres.

    On a paged device (a printer) each label goes on its own page; on an image
    or pixmap the labels are stacked downwards.
    """
    device = painter.device()
    dots_per_mm = device.logicalDpiX() / 25.4
    width = rect_mm[0] * dots_per_mm
    height = rect_mm[1] * device.logicalDpiY() / 25.4
    paged = isinstance(device, QPagedPaintDevice)
    for index in range(max(0, int(count))):
        if index and paged:
            device.newPage()
        painter.save()
        if not paged:
            painter.translate(0, index * height)
        _render_one(painter, width, height, data or {})
        painter.restore()


def label_image(rect_mm, data, dpi=PREVIEW_DPI) -> QImage:
    """One label rendered as a printer would at ``dpi`` (used for the preview)."""
    dots_per_metre = round(dpi / 0.0254)
    image = QImage(max(1, round(rect_mm[0] / 25.4 * dpi)), max(1, round(rect_mm[1] / 25.4 * dpi)),
                   QImage.Format_RGB32)
    image.setDotsPerMeterX(dots_per_metre)
    image.setDotsPerMeterY(dots_per_metre)
    image.fill(Qt.white)
    painter = QPainter(image)
    render_labels(painter, rect_mm, data, 1)
    painter.end()
    return image


class LabelPrintDialog(QDialog):
    """Choose a batch, label size and count, preview, then print through the system dialog."""

    def __init__(self, product_id, parent=None, controller=None, settings=None):
        super().__init__(parent)
        self.setWindowTitle("Print Labels")
        configure_dialog(self, 420, 520)
        self._product_id = product_id
        self._controller = controller or InventoryController()
        self._settings = settings or SettingsController()
        self._tasks = AsyncTaskRunner(self)
        self._data = None
        self._saved_size = DEFAULT_SIZE_MM

        layout = QVBoxLayout(self)
        self.lbl_status = QLabel("Loading label…")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        form = QFormLayout()
        self.cmb_batch = QComboBox()
        self.cmb_batch.addItem("No batch (no expiry on label)", None)
        self.cmb_batch.setAccessibleName("Stock batch for the label")
        form.addRow("Batch", self.cmb_batch)
        self.spin_count = QSpinBox()
        self.spin_count.setRange(1, 500)
        self.spin_count.setAccessibleName("Number of labels")
        form.addRow("Labels to print", self.spin_count)
        self.spin_width = QDoubleSpinBox()
        self.spin_height = QDoubleSpinBox()
        for spin, (low, high), value, name in ((self.spin_width, (20, 110), DEFAULT_SIZE_MM[0], "Label width"),
                                               (self.spin_height, (12, 80), DEFAULT_SIZE_MM[1], "Label height")):
            spin.setRange(low, high)
            spin.setDecimals(0)
            spin.setSuffix(" mm")
            spin.setValue(value)
            spin.setAccessibleName(name)
        size = QHBoxLayout()
        size.addWidget(self.spin_width)
        size.addWidget(QLabel("×"))
        size.addWidget(self.spin_height)
        form.addRow("Label size", size)
        layout.addLayout(form)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(160)
        self.preview.setAccessibleName("Label preview")
        layout.addWidget(self.preview, 1)

        buttons = QHBoxLayout()
        self.btn_create_barcode = QPushButton("Create barcode")
        self.btn_create_barcode.setToolTip("Give this product the shop's own barcode so it can be scanned")
        self.btn_create_barcode.hide()
        self.btn_create_barcode.clicked.connect(self.create_barcode)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_print = QPushButton("Print")
        self.btn_print.setObjectName("primaryButton")
        self.btn_print.setEnabled(False)
        self.btn_print.clicked.connect(self.print_labels)
        buttons.addWidget(self.btn_create_barcode)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_print)
        layout.addLayout(buttons)

        self.cmb_batch.currentIndexChanged.connect(self._load_label)
        self.spin_width.valueChanged.connect(self._refresh_preview)
        self.spin_height.valueChanged.connect(self._refresh_preview)
        self._load_setup()

    # -- data ---------------------------------------------------------------
    def label_data(self):
        return self._data

    def size_mm(self):
        return float(self.spin_width.value()), float(self.spin_height.value())

    def _load_setup(self):
        product_id = self._product_id
        controller, settings = self._controller, self._settings

        def load():
            values = settings.get_many(["label_width_mm", "label_height_mm"],
                                       {"label_width_mm": "38", "label_height_mm": "25"})
            batches = [row for row in controller.stock_batches(product_id)
                       if int(row[3] or 0) > 0 and str(row[5] or "SELLABLE") == "SELLABLE"]
            return values, batches, controller.label_data(product_id, None)

        self._tasks.run_latest("label-setup", load, self._setup_loaded, self._load_failed)

    def _setup_loaded(self, payload):
        values, batches, data = payload
        try:
            size = (float(values.get("label_width_mm") or 38), float(values.get("label_height_mm") or 25))
        except (TypeError, ValueError):
            size = DEFAULT_SIZE_MM
        self._saved_size = size
        self.spin_width.setValue(size[0])
        self.spin_height.setValue(size[1])
        self.cmb_batch.blockSignals(True)
        for row in batches:
            lot = row[2] or f"Batch {row[0]}"
            self.cmb_batch.addItem(f"{lot} · expires {row[4]} · {row[3]} {row[6] or 'unit'}", row[0])
        if batches:
            self.cmb_batch.setCurrentIndex(1)  # the first-expiring sellable batch, as FEFO sells it
        self.cmb_batch.blockSignals(False)
        if batches:
            self._load_label()
        else:
            self._apply_data(data)

    def _load_label(self, *_args):
        product_id, batch_id = self._product_id, self.cmb_batch.currentData()
        self.btn_print.setEnabled(False)
        self._tasks.run_latest("label-data", lambda: self._controller.label_data(product_id, batch_id),
                               self._apply_data, self._load_failed)

    def _load_failed(self, _details):
        self.lbl_status.setText("Could not load this product's label. Close and try again.")
        self.btn_print.setEnabled(False)

    def _apply_data(self, data):
        self._data = data
        self.btn_create_barcode.setVisible(not (data or {}).get("barcode"))
        self._refresh_preview()

    def _refresh_preview(self, *_args):
        if self._data is None:
            return
        image = label_image(self.size_mm(), self._data)
        self.preview.setPixmap(QPixmap.fromImage(image).scaled(
            max(120, self.preview.width() - 12), max(80, self.preview.height() - 12),
            Qt.KeepAspectRatio, Qt.SmoothTransformation))
        ok, message = self._printable()
        self.lbl_status.setText(message)
        self.btn_print.setEnabled(ok)

    def _printable(self):
        """(can print, status line) for the loaded label at the chosen size."""
        data = self._data or {}
        barcode = data.get("barcode")
        if not barcode:
            return False, "This product has no barcode. Create one to print scannable labels."
        modules, problem = _barcode_modules(barcode)
        if modules is None:
            return False, problem + " Change it in Edit Product to print labels."
        # The preview resolution is the lowest a label printer uses; bars that do
        # not fit at whole dots there would print unscannable.
        if not bars_fit(self.size_mm(), modules):
            return False, "This barcode is too long for the label width. Choose a wider label."
        return True, f"{data.get('name', '')} · {data.get('price', '')}"

    # -- actions ------------------------------------------------------------
    def create_barcode(self):
        self.btn_create_barcode.setEnabled(False)
        self.lbl_status.setText("Creating barcode…")
        product_id = self._product_id

        def complete(result):
            ok, value = result if isinstance(result, tuple) else (False, "Could not create a barcode.")
            self.btn_create_barcode.setEnabled(True)
            if not ok:
                self.lbl_status.setText(str(value))
                return
            self._load_label()

        self._tasks.run_latest("label-barcode", lambda: self._controller.assign_internal_barcode(product_id),
                               complete, lambda _details: complete((False, "Could not create a barcode. Try again.")))

    def _remember_size(self):
        size = self.size_mm()
        if size == self._saved_size:
            return
        self._saved_size = size
        values = {"label_width_mm": f"{size[0]:g}", "label_height_mm": f"{size[1]:g}"}
        settings = self._settings
        # Staff without settings access still print at the chosen size; only saving is skipped.
        self._tasks.run(lambda: settings.update(values), lambda _ok: None, lambda _details: None)

    def print_labels(self):
        if self._data is None or not self._printable()[0]:
            return
        size = self.size_mm()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setFullPage(True)
        printer.setPageLayout(QPageLayout(QPageSize(QSizeF(*size), QPageSize.Millimeter, "Label"),
                                          QPageLayout.Portrait,  # Landscape would swap to height × width
                                          QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
        printer.setDocName("Pharma Khaato labels")
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("Print Labels")
        if dialog.exec() != QPrintDialog.Accepted:
            return
        self._remember_size()
        painter = QPainter()
        if not painter.begin(printer):
            self.lbl_status.setText("The printer could not start. Check it is on and try again.")
            return
        try:
            render_labels(painter, size, self._data, self.spin_count.value())
        finally:
            painter.end()
        self.accept()
