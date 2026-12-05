"""Barcode labels: label facts, internal barcode assignment and label rendering."""
import pytest


def _add_product_without_barcode(db, name="NoCodeMed", price=9.5):
    conn = db.get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO Products (product_name, company_name, category, barcode, stock_quantity, price) "
        "VALUES (%s, 'Co', 'Cat', NULL, 0, %s)", (name, price))
    conn.commit()
    cur.execute("SELECT id FROM Products WHERE product_name=%s", (name,))
    return cur.fetchone()[0]


def _audit_rows(db, action):
    cur = db.get_conn().cursor()
    cur.execute("SELECT user_id, details FROM Audit_Log WHERE action=%s", (action,))
    return cur.fetchall()


def _barcode(db, product_id):
    cur = db.get_conn().cursor()
    cur.execute("SELECT barcode FROM Products WHERE id=%s", (product_id,))
    return cur.fetchone()[0]


def test_label_data_uses_batch_expiry_and_price(seeded_shop):
    from core.label_service import label_data
    conn = seeded_shop.get_conn()
    conn.cursor().execute("UPDATE Batch SET sale_price=1234.5, expiry_date='2099-07-31' WHERE id=1")
    conn.commit()

    assert label_data(1, 1) == {"name": "TestMed", "price": "Rs. 1,234.50", "barcode": "BC1", "expiry": "07/2099"}
    # Without a batch the product's own price is used and no expiry is printed.
    assert label_data(1, None) == {"name": "TestMed", "price": "Rs. 15.00", "barcode": "BC1", "expiry": ""}

    other = _add_product_without_barcode(seeded_shop)
    assert label_data(other, None)["barcode"] is None
    with pytest.raises(ValueError):
        label_data(other, 1)  # batch 1 belongs to TestMed, not this product


def test_assign_barcode_only_when_empty_and_audited(seeded_shop, admin_emp_id):
    from core.label_service import assign_internal_barcode
    product_id = _add_product_without_barcode(seeded_shop)

    code = assign_internal_barcode(product_id, admin_emp_id)

    assert code == f"PK{product_id:08d}"
    assert _barcode(seeded_shop, product_id) == code
    rows = _audit_rows(seeded_shop, "BARCODE_ASSIGNED")
    assert len(rows) == 1 and rows[0][0] == str(admin_emp_id) and code in rows[0][1]
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT timestamp FROM Audit_Log WHERE action='BARCODE_ASSIGNED'")
    import re
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", cur.fetchone()[0])  # same format as the rest of the log

    with pytest.raises(ValueError, match="already has a barcode"):
        assign_internal_barcode(product_id, admin_emp_id)
    with pytest.raises(ValueError, match="already has a barcode"):
        assign_internal_barcode(1, admin_emp_id)  # TestMed keeps its supplier barcode
    assert _barcode(seeded_shop, 1) == "BC1"
    assert len(_audit_rows(seeded_shop, "BARCODE_ASSIGNED")) == 1


def test_assign_rejects_used_code(seeded_shop, admin_emp_id):
    from core.label_service import assign_internal_barcode
    product_id = _add_product_without_barcode(seeded_shop)
    conn = seeded_shop.get_conn()
    conn.cursor().execute("UPDATE Products SET sku=%s WHERE id=1", (f"PK{product_id:08d}",))
    conn.commit()

    with pytest.raises(ValueError, match="already belongs to another product"):
        assign_internal_barcode(product_id, admin_emp_id)

    assert _barcode(seeded_shop, product_id) is None
    assert _audit_rows(seeded_shop, "BARCODE_ASSIGNED") == []


def test_controller_assign_requires_sign_in_and_returns_outcome(qapp, seeded_shop, admin_emp_id):
    from controllers.inventory_controller import InventoryController
    from ui.app.state.session_state import SessionState
    product_id = _add_product_without_barcode(seeded_shop)
    state = SessionState.get_instance()
    state.clear_user()

    ok, message = InventoryController().assign_internal_barcode(product_id)
    assert not ok and "Sign in" in message
    assert _barcode(seeded_shop, product_id) is None

    state.set_user({"id": admin_emp_id, "username": "admin", "occupation": "Admin"})
    try:
        assert InventoryController().assign_internal_barcode(product_id) == (True, f"PK{product_id:08d}")
        ok, message = InventoryController().assign_internal_barcode(product_id)
        assert not ok and "already has a barcode" in message
        assert InventoryController().label_data(product_id, None)["barcode"] == f"PK{product_id:08d}"
    finally:
        state.clear_user()


def _render_at_203_dpi(data, size_mm=(38, 25)):
    from PySide6.QtGui import QImage, QPainter, Qt
    from ui.widgets.label_print_dialog import render_labels
    dots_per_metre = round(203 / 0.0254)
    width = round(size_mm[0] / 25.4 * 203)
    height = round(size_mm[1] / 25.4 * 203)
    image = QImage(width, height, QImage.Format_RGB32)
    image.setDotsPerMeterX(dots_per_metre)
    image.setDotsPerMeterY(dots_per_metre)
    image.fill(Qt.white)
    painter = QPainter(image)
    render_labels(painter, size_mm, data, 1)
    painter.end()
    return image


def _dark(image, x, y):
    return image.pixelColor(x, y).lightness() < 128


def _runs(image, y):
    """Alternating dark/light run widths between the first and last dark pixel."""
    row = [_dark(image, x, y) for x in range(image.width())]
    if True not in row:
        return []
    first = row.index(True)
    last = len(row) - 1 - row[::-1].index(True)
    runs, current, width = [], row[first], 0
    for value in row[first:last + 1]:
        if value == current:
            width += 1
        else:
            runs.append(width)
            current, width = value, 1
    runs.append(width)
    return runs


def test_render_draws_into_image(qapp):
    from core.code128 import encode
    data = {"name": "Panadol 500mg Tablets", "price": "Rs. 15.00", "barcode": "PK00000001", "expiry": "07/2099"}
    image = _render_at_203_dpi(data)
    assert (image.width(), image.height()) == (304, 200)  # 38 mm and 25 mm at 203 dpi

    widths = encode(data["barcode"])
    rows = [y for y in range(image.height()) if len(_runs(image, y)) == len(widths)]
    assert len(rows) > 40, "expected a tall barcode band"
    runs = _runs(image, rows[len(rows) // 2])
    module = sum(runs) / sum(widths)
    assert module >= 1
    for measured, modules in zip(runs, widths):
        assert abs(measured - modules * module) <= 1

    # Name, price and expiry are drawn above and below the bars.
    top, bottom = min(rows), max(rows)
    assert any(_dark(image, x, y) for y in range(0, top) for x in range(image.width()))
    assert any(_dark(image, x, y) for y in range(bottom + 1, image.height()) for x in range(image.width()))


def test_render_refuses_unprintable_barcode(qapp):
    image = _render_at_203_dpi({"name": "Dawa", "price": "Rs. 5.00", "barcode": "دوا", "expiry": ""})
    # Bars form a tall band of identical busy rows; a line of message text is short.
    busy = [len(_runs(image, y)) > 40 for y in range(image.height())]
    longest, streak = 0, 0
    for flag in busy:
        streak = streak + 1 if flag else 0
        longest = max(longest, streak)
    assert longest < 30, "an unscannable value must never be drawn as bars"


def test_dialog_cancel_prints_nothing(owner, qtbot, monkeypatch):
    from PySide6.QtGui import QPainter
    from PySide6.QtPrintSupport import QPrinter
    from ui.widgets import label_print_dialog as module

    begun = []
    original_begin = QPainter.begin

    def spy_begin(painter, device):
        begun.append(type(device).__name__)
        return original_begin(painter, device)

    monkeypatch.setattr(QPainter, "begin", spy_begin)
    monkeypatch.setattr(module.QPrintDialog, "exec", lambda self: module.QPrintDialog.Rejected)

    dialog = module.LabelPrintDialog(1)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.btn_print.isEnabled(), timeout=5000)
    assert dialog.label_data()["barcode"] == "BC1"
    assert dialog.preview.pixmap() is not None and not dialog.preview.pixmap().isNull()
    assert dialog.spin_count.minimum() == 1 and dialog.spin_count.maximum() == 500
    assert (dialog.spin_width.value(), dialog.spin_height.value()) == (38, 25)

    dialog.print_labels()

    assert not any(name == QPrinter.__name__ for name in begun)
    assert dialog.result() != module.QDialog.Accepted


def test_dialog_offers_create_barcode_when_missing(owner, seeded_shop, qtbot):
    from ui.widgets.label_print_dialog import LabelPrintDialog
    product_id = _add_product_without_barcode(seeded_shop)
    dialog = LabelPrintDialog(product_id)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.label_data() is not None, timeout=5000)
    assert not dialog.btn_print.isEnabled()
    assert not dialog.btn_create_barcode.isHidden()

    dialog.btn_create_barcode.click()
    qtbot.waitUntil(lambda: (dialog.label_data() or {}).get("barcode") == f"PK{product_id:08d}", timeout=5000)
    assert dialog.btn_print.isEnabled()
    assert dialog.btn_create_barcode.isHidden()
    assert _barcode(seeded_shop, product_id) == f"PK{product_id:08d}"


def test_stock_screen_print_labels_follows_selection(owner, qtbot, monkeypatch):
    from PySide6.QtCore import QThreadPool
    from ui.screens import inventory_screen as inventory
    from ui.widgets import label_print_dialog

    opened = []
    monkeypatch.setattr(label_print_dialog.LabelPrintDialog, "exec",
                        lambda dialog: opened.append(dialog._product_id) or 0)
    screen = inventory.InventoryScreen(show_message_box=False)
    qtbot.addWidget(screen)
    screen.show()
    qtbot.waitUntil(lambda: screen.tbl_products.rowCount() > 0, timeout=5000)
    assert not screen.btn_print_labels.isEnabled()

    screen.tbl_products.selectRow(0)
    assert screen.btn_print_labels.isEnabled()
    screen.btn_print_labels.click()

    assert opened == [1]
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=5000)


def test_dialog_status_recovers_when_label_widened(owner, qtbot, seeded_shop):
    from ui.widgets.label_print_dialog import LabelPrintDialog
    conn = seeded_shop.get_conn()
    conn.cursor().execute("UPDATE Products SET barcode='ABCDEFGHIJKLMNOPQRSTUVWXY' WHERE id=1")
    conn.commit()
    dialog = LabelPrintDialog(1)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.label_data() is not None, timeout=5000)
    dialog.spin_width.setValue(38)
    assert not dialog.btn_print.isEnabled() and "too long" in dialog.lbl_status.text()
    dialog.spin_width.setValue(80)
    assert dialog.btn_print.isEnabled() and "too long" not in dialog.lbl_status.text()
