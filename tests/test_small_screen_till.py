"""The till fits common small laptop screens without scrolling to pay.

Field test (v2.5.1) at 1280x720 (a 1080p laptop at 150%), 1366x768 at 125%
text and 1024x768: Sign Out was hidden below the sidebar, payment buttons were
cut in half, and the cash-received box sat below the fold of a small scrolling
panel, so a cashier had to scroll to type the cash handed over.
"""
import pytest
from PySide6.QtCore import QPoint, QRect, Qt, QThreadPool
from PySide6.QtWidgets import QScrollArea


def _inside(widget, container):
    top_left = widget.mapTo(container, QPoint(0, 0))
    return container.rect().contains(QRect(top_left, widget.size()))


def _cash_row_report(pos):
    """Measurements that explain a cash-row failure on a platform we cannot run locally."""
    from PySide6.QtGui import QFontInfo
    from PySide6.QtWidgets import QApplication
    box, label, check = pos.spn_cash_received, pos.lbl_cash_received, pos.chk_exact_cash
    font = QFontInfo(box.font())
    widest = box.prefix() + box.textFromValue(box.maximum())
    return (f"style={QApplication.style().name()} dpi={QApplication.primaryScreen().logicalDotsPerInch()} "
            f"font={font.family()} {font.pixelSize()}px '{widest}'={box.fontMetrics().horizontalAdvance(widest)}px "
            f"row={pos.cash_entry_layout.direction().name} in {pos.cash_entry.width()}px: "
            f"check {check.sizeHint().width()}, label '{label.text()}' {label.sizeHint().width()}, "
            f"box {box.width()} of {box.minimumSizeHint().width()}")


@pytest.mark.parametrize('width,height,scale', [(1280, 720, 1.0), (1366, 768, 1.25), (1024, 768, 1.0)])
def test_checkout_controls_and_sign_out_stay_on_screen(owner, admin_emp_id, qtbot, qapp, styled, width, height, scale):
    from core.cash_session_service import open_session
    from ui.app.main_window import MainWindow
    from ui.screens.pos_screen import POSScreen
    assert open_session(admin_emp_id, 0)[0]  # a selling counter has an open shift
    styled.set_font_scale(scale, save=False)
    qapp.setStyleSheet(styled.build_qss('light', scale))
    window = MainWindow()
    qtbot.addWidget(window)
    pos = POSScreen(show_message_box=False)
    window.router.register_screen("pos", pos, domains=("cash",), data_is_current=True)
    window.resize(width, height)
    window.show()
    window.on_nav_clicked("pos")
    pos._select_payment_method(0)
    pos.chk_exact_cash.setChecked(False)
    qtbot.waitUntil(lambda: not pos.shift_banner.isVisible(), timeout=10000)
    for _ in range(3):
        qapp.processEvents()

    # Sign Out and Shop Tools are pinned below the scrolling navigation.
    for button in (window.btn_logout, window.btn_tools):
        assert button.isVisible() and _inside(button, window)
        assert not window.sidebar_scroll.isAncestorOf(button)

    # Cash received, Total and Complete Sale never live in the scrolling panel.
    summary = pos.findChild(QScrollArea, "paymentSummaryScroll")
    for control in (pos.spn_cash_received, pos.lbl_total, pos.btn_checkout, pos.btn_clear):
        assert control.isVisible() and _inside(control, pos), _cash_row_report(pos)
        assert not summary.isAncestorOf(control)

    # Every tender button is fully visible without scrolling the summary.
    for tile in pos.payment_choice_buttons:
        assert tile.is_compact()
        assert _inside(tile, summary.viewport()), (tile.text(), _cash_row_report(pos))

    # An empty results card does not take rows from the cart.
    assert not pos.results_card.isVisible()

    # The row squeezed the cash box to 129 px at 125% text, cutting off typed
    # amounts, and clipped "Exact cash: Rs. ..." on large bills. With a large
    # bill the cash label and amount box keep their full size, with or without
    # Exact Cash.
    pos.session.add_to_cart({"prod_id": 1, "name": "TestMed", "price": 123456.78, "batch_id": 1,
                             "expiry_date": "2099-01-01", "stock": 5, "lot_number": "A", "unit_code": "base"})
    for exact in (False, True):
        pos.chk_exact_cash.setChecked(exact)
        pos.refresh_payment_totals()
        for _ in range(3):
            qapp.processEvents()
        label, box = pos.lbl_cash_received, pos.spn_cash_received
        report = (exact, _cash_row_report(pos))
        if exact:  # the amount being taken stays readable
            assert label.isVisible() and "123,456.78" in label.text(), report
        else:
            assert box.isVisible() and box.width() >= box.minimumSizeHint().width() and _inside(box, pos), report
        if label.isVisible():
            assert label.width() >= label.sizeHint().width() and _inside(label, pos), report
        # ...without taking the tender buttons' room.
        for tile in pos.payment_choice_buttons:
            assert _inside(tile, summary.viewport()), (tile.text(), report)
    window.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


def test_large_screen_keeps_full_size_layout(owner, qtbot, qapp, styled):
    from ui.screens.pos_screen import POSScreen
    qapp.setStyleSheet(styled.build_qss('light', 1.0))
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    pos.resize(1690, 1000)
    pos.show()
    for _ in range(3):
        qapp.processEvents()
    assert not any(tile.is_compact() for tile in pos.payment_choice_buttons)
    assert pos.results_card.isVisible() and pos.lbl_summary_title.isVisible()
    assert pos.btn_clear.text() == "Clear Sale"
    assert not pos.cart_table.isColumnHidden(2)
    pos.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


@pytest.mark.parametrize('width,height,scale', [(1280, 720, 1.0), (1366, 768, 1.25), (1024, 768, 1.0)])
def test_return_buttons_stay_on_screen(owner, qtbot, qapp, styled, width, height, scale):
    """Field test (v2.5.1): Clear and Process Return were cut off at the bottom
    of the scrolling return summary on 720-768 px screens."""
    from ui.app.main_window import MainWindow
    from ui.screens.returns_screen import ReturnsScreen
    styled.set_font_scale(scale, save=False)
    qapp.setStyleSheet(styled.build_qss('light', scale))
    window = MainWindow()
    qtbot.addWidget(window)
    screen = ReturnsScreen(show_message_box=False)
    window.router.register_screen("returns", screen, domains=("returns", "sales"), data_is_current=True)
    window.resize(width, height)
    window.show()
    window.on_nav_clicked("returns")
    for _ in range(3):
        qapp.processEvents()
    for button in (screen.btn_clear, screen.btn_process):
        assert button.isVisible() and _inside(button, window), button.text()
        assert not screen.action_scroll.isAncestorOf(button)
    assert screen.lbl_refund_preview.isVisible()
    window.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


@pytest.mark.parametrize('width,height,scale', [(1280, 720, 1.0), (1366, 768, 1.25), (1024, 768, 1.0)])
def test_cart_unit_box_shows_whole_pack_name(owner, qtbot, qapp, styled, width, height, scale):
    """Code review: the unit box was capped at 12 characters, so "Strip (10
    tablets)" showed as "Strip (10 ta…" and the cashier could not read the pack.
    Running the app at 1024x768 then showed the full name taking the medicine
    name's width ("Panadol …"), so the box shows "Strip (10)"."""
    from PySide6.QtWidgets import QComboBox
    from ui.screens.pos_screen import POSScreen
    styled.set_font_scale(scale, save=False)
    qapp.setStyleSheet(styled.build_qss('light', scale))
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    pos.resize(width - 220, height - 60)
    pos.show()
    units = [{"code": "base", "label": "tablet", "multiplier": 1, "price": 5.0},
             {"code": "strip", "label": "Strip (10 tablets)", "multiplier": 10, "price": 50.0}]
    pos.session.add_to_cart({"prod_id": 1, "name": "TestMed", "price": 50.0, "batch_id": 1,
                             "expiry_date": "2099-01-01", "stock": 50, "lot_number": "A",
                             "unit_code": "strip", "unit_label": "Strip (10 tablets)", "units": units})
    pos.refresh_cart_display()
    for _ in range(3):
        qapp.processEvents()
    combo = pos.cart_table.cellWidget(0, 6)
    assert isinstance(combo, QComboBox) and combo.currentText() == "Strip (10)"
    assert combo.toolTip() == "Strip (10 tablets)"
    assert [combo.itemData(i, Qt.ItemDataRole.ToolTipRole) for i in range(combo.count())] == ["tablet", "Strip (10 tablets)"]
    # The box reserves room for every character of the chosen unit. (Offscreen
    # fonts are narrower than the shop's, so pixel widths alone pass here even
    # when the real screen cuts the pack size off.)
    assert combo.minimumContentsLength() >= len("Strip (10)")
    assert combo.minimumContentsLength() < len("Strip (10 tablets)")
    assert combo.width() >= combo.fontMetrics().horizontalAdvance("Strip (10)")
    pos.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


@pytest.mark.parametrize('panel_width', [1690, 1024])
def test_cash_label_keeps_its_wording_after_totals_change(owner, qtbot, qapp, styled, panel_width):
    """Code review: a total update reset the narrow cash label to the long one,
    and Exact Cash hid the amount being taken. The wording fitted to the panel
    (which depends on the fonts) now survives total updates."""
    from ui.screens.pos_screen import POSScreen
    qapp.setStyleSheet(styled.build_qss('light', 1.0))
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    pos.resize(panel_width, 760)
    pos.show()
    pos._select_payment_method(0)
    for _ in range(3):
        qapp.processEvents()
    pos.session.add_to_cart({"prod_id": 1, "name": "TestMed", "price": 10.0, "batch_id": 1,
                             "expiry_date": "2099-01-01", "stock": 5, "lot_number": "A", "unit_code": "base"})
    pos.chk_exact_cash.setChecked(True)
    pos.refresh_payment_totals()
    assert pos.lbl_cash_received.isVisible() and "10.00" in pos.lbl_cash_received.text()
    pos.chk_exact_cash.setChecked(False)
    for _ in range(3):
        qapp.processEvents()
    fitted = pos.lbl_cash_received.text()
    assert fitted in ("Cash received:", "Received:", "")
    assert pos.lbl_cash_received.isVisible() == bool(fitted)
    pos.spn_cash_received.setValue(20)
    pos.refresh_payment_totals()
    assert pos.lbl_cash_received.text() == fitted
    if panel_width == 1690:
        assert fitted == "Cash received:", _cash_row_report(pos)
    pos.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
