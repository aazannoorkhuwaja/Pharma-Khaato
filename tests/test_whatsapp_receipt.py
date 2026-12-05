"""Send a receipt through the shop's own WhatsApp.

The link opens only when the cashier clicks; nothing is sent automatically.
"""
from urllib.parse import unquote

import pytest


@pytest.mark.parametrize("typed, expected", [
    ("+92 300-1234567", "923001234567"),
    ("0300 1234567", "923001234567"),
    ("3001234567", "923001234567"),
    ("0092 300 1234567", "923001234567"),
    ("92-300-1234567", "923001234567"),
    ("042 35761234", None),       # Lahore landline
    ("04235761234", None),
    ("12345", None),              # short number
    ("0300 123456", None),        # one digit missing
    ("0300 12345678", None),      # one digit too many
    ("", None),
    (None, None),
    ("0300-ABC4567", None),
])
def test_mobile_formats(typed, expected):
    from core.whatsapp_link import normalise_pk_mobile
    assert normalise_pk_mobile(typed) == expected


def _sale(employee, customer="WALKIN"):
    from core.pos_service import CheckoutRequest, POSTransactionEngine
    sale = POSTransactionEngine.process_checkout(CheckoutRequest(
        customer, employee, [{"prod_id": 1, "qty": 2, "price": 15, "batch_id": 1}], payment_method="Card"))
    assert sale.success, sale.message
    return sale.purchase_id


@pytest.fixture
def customer(seeded_shop, admin_emp_id):
    from core.customer_service import create_customer
    ok, message, customer_id = create_customer("Ali Ahmed", phone="0300 1234567", employee_id=admin_emp_id)
    assert ok, message
    return customer_id


def test_link_contains_receipt_text_and_customer_phone(admin_emp_id, customer):
    from core.receipt_service import receipt_for_sale
    from core.whatsapp_link import receipt_link
    purchase_id = _sale(admin_emp_id, customer)
    link = receipt_link(purchase_id)
    assert link["phone"] == "923001234567"
    assert link["url"].startswith("https://wa.me/923001234567?text=")
    text = unquote(link["url"].split("?text=", 1)[1])
    assert text == receipt_for_sale(purchase_id)["receipt_text"]
    assert "TestMed" in text


def test_typed_number_overrides_customer_phone(admin_emp_id, customer):
    from core.whatsapp_link import receipt_link
    purchase_id = _sale(admin_emp_id, customer)
    link = receipt_link(purchase_id, phone="0321 7654321")
    assert link["url"].startswith("https://wa.me/923217654321?text=")


def test_walk_in_without_phone_asks_for_number(admin_emp_id):
    from core.whatsapp_link import receipt_link
    purchase_id = _sale(admin_emp_id)
    link = receipt_link(purchase_id)
    assert link["url"] is None
    assert link["phone"] is None
    assert link["reason"] == "Enter the customer's mobile number."
    # A landline typed by the cashier is not a WhatsApp number either.
    assert receipt_link(purchase_id, phone="042 35761234")["url"] is None


def test_long_receipt_is_truncated_with_receipt_number(admin_emp_id, monkeypatch):
    from core import receipt_service
    from core.whatsapp_link import receipt_link
    purchase_id = _sale(admin_emp_id)
    monkeypatch.setattr(receipt_service, "receipt_for_sale",
                        lambda pid: {"purchase_id": pid, "receipt_text": "x" * 5000})
    link = receipt_link(purchase_id, phone="03001234567")
    text = unquote(link["url"].split("?text=", 1)[1])
    assert len(text) <= 3500
    assert "…" in text
    assert text.endswith(f"Receipt #{purchase_id}")


def test_link_writes_no_business_records(admin_emp_id, customer, seeded_shop):
    from core.whatsapp_link import receipt_link
    purchase_id = _sale(admin_emp_id, customer)
    receipt_link(purchase_id)  # first read may store the immutable receipt snapshot
    conn = seeded_shop.get_conn()
    before = conn.raw_conn.total_changes
    receipt_link(purchase_id)
    assert conn.raw_conn.total_changes == before


def test_controllers_build_the_link(admin_emp_id, customer):
    from controllers.pos_controller import POSController
    from controllers.return_controller import ReturnController
    purchase_id = _sale(admin_emp_id, customer)
    assert POSController().whatsapp_receipt(purchase_id)["phone"] == "923001234567"
    assert ReturnController().whatsapp_receipt(purchase_id)["phone"] == "923001234567"


class _ImmediateTasks:
    def __init__(self, *_args):
        pass

    def invalidate(self, _key):
        pass

    def run(self, fn, complete, failed=None):
        try:
            result = fn()
        except Exception as error:  # pragma: no cover - surfaced through failed()
            if failed is None:
                raise
            failed(str(error))
        else:
            complete(result)

    def run_latest(self, _key, fn, complete, failed=None):
        self.run(fn, complete, failed)


@pytest.fixture
def opened(monkeypatch):
    from PySide6.QtGui import QDesktopServices
    urls = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: urls.append(url.toString()) or True)
    return urls


@pytest.fixture
def sale_screen(seeded_shop, admin_emp_id, monkeypatch, qapp):
    from ui.app.state.session_state import SessionState
    from ui.screens import pos_screen
    SessionState._instance = None
    SessionState.get_instance().set_user({"id": admin_emp_id, "username": "admin", "occupation": "Admin"})
    monkeypatch.setattr(pos_screen, "AsyncTaskRunner", _ImmediateTasks)
    screen = pos_screen.POSScreen(show_message_box=False)
    screen.resize(1366, 768)
    screen.show()
    qapp.processEvents()
    yield screen
    screen.close()
    screen.deleteLater()
    qapp.processEvents()
    SessionState._instance = None


def _show_completed_sale(screen, purchase_id):
    # The same state _checkout_finished leaves after a saved sale.
    screen._last_sale_id = purchase_id
    screen.last_sale_frame.show()


def test_button_hidden_until_a_sale_is_completed(sale_screen):
    assert sale_screen.btn_whatsapp.text() == "Send on WhatsApp"
    assert not sale_screen.btn_whatsapp.isVisible()


def test_button_opens_url(sale_screen, admin_emp_id, customer, opened, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    asked = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: asked.append(a) or ("", False))
    purchase_id = _sale(admin_emp_id, customer)
    _show_completed_sale(sale_screen, purchase_id)
    assert opened == []  # nothing is sent without a click
    sale_screen.btn_whatsapp.click()
    assert len(opened) == 1
    assert opened[0].startswith("https://wa.me/923001234567?text=")
    assert asked == []
    assert sale_screen.btn_whatsapp.isEnabled()


def test_button_asks_for_number_without_phone(sale_screen, admin_emp_id, opened, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    asked = []

    def get_text(*args, **kwargs):
        asked.append(args)
        return "0333 1112223", True
    monkeypatch.setattr(QInputDialog, "getText", get_text)
    purchase_id = _sale(admin_emp_id)
    _show_completed_sale(sale_screen, purchase_id)
    sale_screen.btn_whatsapp.click()
    assert len(asked) == 1
    assert opened and opened[0].startswith("https://wa.me/923331112223?text=")
    assert len(opened) == 1


def test_cancelled_number_opens_nothing(sale_screen, admin_emp_id, opened, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    purchase_id = _sale(admin_emp_id)
    _show_completed_sale(sale_screen, purchase_id)
    sale_screen.btn_whatsapp.click()
    assert opened == []
    assert sale_screen.btn_whatsapp.isEnabled()


def test_returns_screen_sends_looked_up_sale(seeded_shop, admin_emp_id, customer, opened, monkeypatch, qapp):
    from ui.app.state.session_state import SessionState
    from ui.screens import returns_screen
    SessionState._instance = None
    SessionState.get_instance().set_user({"id": admin_emp_id})
    monkeypatch.setattr(returns_screen, "AsyncTaskRunner", _ImmediateTasks)
    purchase_id = _sale(admin_emp_id, customer)
    screen = returns_screen.ReturnsScreen(show_message_box=False)
    screen.show()
    try:
        assert not screen.btn_whatsapp.isEnabled()
        screen.txt_sale_id.setText(str(purchase_id))
        screen.find_sale()
        assert screen.current_sale
        assert screen.btn_whatsapp.isEnabled()
        screen.btn_whatsapp.click()
        assert len(opened) == 1 and opened[0].startswith("https://wa.me/923001234567?text=")
        screen.clear_sale()
        assert not screen.btn_whatsapp.isEnabled()
    finally:
        screen.close()
        screen.deleteLater()
        qapp.processEvents()
        SessionState._instance = None
