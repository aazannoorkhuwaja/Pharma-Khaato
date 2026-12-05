"""Money owed never looks like a success, and blank shop details look blank.

Field test (v2.5.1): a short cash payment showed "Short: Rs. ..." in red text on
the green "change due" box, and a part payment added to the customer's dues was
shown in success green. Settings showed the internal "NOT_CONFIGURED" marker in
the NTN and licence boxes instead of leaving them empty with their hints.
"""
import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QColor


_ITEM = {"prod_id": 1, "name": "TestMed", "price": 100.0, "batch_id": 1, "expiry_date": "2099-01-01",
         "stock": 5, "lot_number": "A", "unit_code": "base"}


def _background(label):
    image = label.grab().toImage()
    return QColor(image.pixel(3, image.height() // 2)).name()


@pytest.mark.parametrize('mode', ['light', 'dark'])
def test_short_payment_is_not_shown_on_success_green(owner, qtbot, qapp, styled, mode):
    from ui.screens.pos_screen import POSScreen
    from ui.theme.tokens import ThemeTokens
    styled.set_theme(mode, save=False)
    qapp.setStyleSheet(styled.build_qss(mode, 1.0))
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    pos.resize(1400, 900)
    pos.show()
    pos.session.add_to_cart(_ITEM)
    pos._select_payment_method(0)
    pos.chk_exact_cash.setChecked(False)
    pos.spn_cash_received.setValue(150)
    pos.refresh_payment_totals()
    qapp.processEvents()
    assert pos.lbl_change.text().startswith("Change:")
    assert pos.lbl_change.property("uiTone") == "success"
    green = _background(pos.lbl_change)
    assert green == QColor(ThemeTokens.ACCENT_LIGHT).name()

    pos.spn_cash_received.setValue(40)
    pos.refresh_payment_totals()
    qapp.processEvents()
    assert pos.lbl_change.text().startswith("Short:")
    assert pos.lbl_change.property("uiTone") == "danger"
    assert _background(pos.lbl_change) != green
    pos.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


def test_dues_added_after_part_payment_use_warning_tone(owner, qtbot, qapp, styled):
    from ui.screens.pos_screen import POSScreen
    qapp.setStyleSheet(styled.build_qss('light', 1.0))
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    pos.session.add_to_cart(_ITEM)
    pos._select_payment_method(0)
    pos.chk_exact_cash.setChecked(False)
    pos.is_customer_verified = True
    pos.selected_customer_cnic = "3520212345671"
    pos.spn_cash_received.setValue(40)
    pos.refresh_payment_totals()
    assert pos.lbl_change.text().startswith("Add to customer dues:")
    assert pos.lbl_change.property("uiTone") == "warning"
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


def test_short_cash_notice_clears_once_the_payment_changes(owner, qtbot, qapp):
    """Running the app: after a refused short payment, "Cash is short by Rs. 4.00"
    stayed on screen after the customer was chosen and the bill changed, next to
    a live amount that said something else."""
    from ui.screens.pos_screen import POSScreen
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    qtbot.waitUntil(lambda: pos._tax_ready, timeout=10000)
    pos._cash_shift_open = True
    pos.session.add_to_cart(_ITEM)
    pos.refresh_cart_display()
    pos._select_payment_method(0)
    pos.chk_exact_cash.setChecked(False)
    pos.spn_cash_received.setValue(40)
    pos.on_checkout()
    assert pos.lbl_checkout_state.text().startswith("Cash is short by Rs. 60.00")
    pos.refresh_payment_totals()  # nothing changed: the notice stays
    assert not pos.lbl_checkout_state.isHidden()
    pos.spn_cash_received.setValue(70)
    assert pos.lbl_checkout_state.isHidden()
    pos.on_checkout()
    assert pos.lbl_checkout_state.text().startswith("Cash is short by Rs. 30.00")
    pos.is_customer_verified = True
    pos.selected_customer_cnic = "3520212345671"
    pos.refresh_payment_totals()  # now a part payment added to dues
    assert pos.lbl_checkout_state.isHidden()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


def test_settings_hide_unset_markers(owner, qtbot):
    from ui.screens.settings_screen import SettingsScreen
    screen = SettingsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
    screen._apply_settings({
        "pharmacy_name": "City Pharmacy", "slogan": "NOT_CONFIGURED", "address": "n/a",
        "phone": "0300 1234567", "license_number": "NOT_CONFIGURED", "ntn_number": " NOT_CONFIGURED ",
        "receipt_footer": "NOT_CONFIGURED",
    })
    assert screen.txt_pharmacy_name.text() == "City Pharmacy"
    assert screen.txt_phone.text() == "0300 1234567"
    for box in (screen.txt_slogan, screen.txt_address, screen.txt_license, screen.txt_ntn, screen.txt_receipt_footer):
        assert box.text() == "", box.objectName()
