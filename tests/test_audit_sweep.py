"""Regression tests for the 2.5.3 whole-app bug audit (docs/audit/2026-12-audit-report.md)."""

import json


# --- Settings changes leave an audit trail -----------------------------------

def _audit_rows(db, action):
    cur = db.get_conn().cursor()
    cur.execute("SELECT user_id, details FROM Audit_Log WHERE action=%s ORDER BY id", (action,))
    return cur.fetchall()


def test_money_setting_change_is_audited_with_old_and_new_value(seeded_shop, admin_emp_id):
    """Sales tax, discounts and the credit limit change every bill; a change must be traceable."""
    from core.settings_service import SettingsService
    assert SettingsService.update_settings({"default_tax_rate": "5", "owner_discount_percent": "2"},
                                           actor_id=admin_emp_id)
    rows = _audit_rows(seeded_shop, "SETTINGS_CHANGED")
    assert len(rows) == 1
    user_id, details = rows[0]
    assert user_id == str(admin_emp_id)
    assert "default_tax_rate" in details and "5" in details
    assert "owner_discount_percent" in details and "2" in details


def test_saving_unchanged_settings_writes_no_audit_row(seeded_shop, admin_emp_id):
    from core.settings_service import SettingsService
    assert SettingsService.update_settings({"pharmacy_name": "City Care"}, actor_id=admin_emp_id)
    assert SettingsService.update_settings({"pharmacy_name": "City Care"}, actor_id=admin_emp_id)
    assert len(_audit_rows(seeded_shop, "SETTINGS_CHANGED")) == 1


def test_refused_settings_change_writes_no_audit_row(seeded_shop, cashier_emp_id):
    from core.settings_service import SettingsService
    assert not SettingsService.update_settings({"default_tax_rate": "9"}, actor_id=cashier_emp_id)
    assert _audit_rows(seeded_shop, "SETTINGS_CHANGED") == []


# --- Held sales name the customer, never their database key or CNIC ----------

def _registered_customer(admin_emp_id):
    from core.customer_service import create_customer
    result = create_customer("Ayesha Siddiqui", phone="03001234567", area="Lahore", employee_id=admin_emp_id)
    from core.db_engine import get_db
    with get_db() as (_conn, cur):
        cur.execute("SELECT id_card_number FROM Customers WHERE display_name='Ayesha Siddiqui'")
        return cur.fetchone()[0], result


def test_resumed_held_sale_keeps_customer_name(seeded_shop, admin_emp_id):
    from core import hold_sale_service
    key, _ = _registered_customer(admin_emp_id)
    assert key.startswith("CUST_")
    cart = [{"prod_id": 1, "name": "TestMed", "price": 15.0, "qty": 2, "subtotal": 30.0}]
    ok, hold_id = hold_sale_service.hold_sale(key, admin_emp_id, cart,
                                              draft={"customer_name": "Ayesha Siddiqui", "cart": cart})
    assert ok, hold_id
    ok, resumed = hold_sale_service.recall_sale(hold_id, admin_emp_id)
    assert ok, resumed
    assert resumed["draft"].get("customer_name") == "Ayesha Siddiqui"


def test_held_sales_list_shows_customer_name_not_key(seeded_shop, admin_emp_id, qapp):
    from core import hold_sale_service
    from ui.widgets.pos_widgets import RecallSaleDialog
    key, _ = _registered_customer(admin_emp_id)
    cart = [{"prod_id": 1, "name": "TestMed", "price": 15.0, "qty": 1, "subtotal": 15.0}]
    assert hold_sale_service.hold_sale(key, admin_emp_id, cart)[0]
    assert hold_sale_service.hold_sale("WALKIN", admin_emp_id, cart)[0]
    dialog = RecallSaleDialog(hold_sale_service.get_held_sales(admin_emp_id))
    shown = {dialog.table.item(row, 1).text() for row in range(dialog.table.rowCount())}
    assert shown == {"Ayesha Siddiqui", "Walk-in customer"}
    dialog.deleteLater()


def test_pos_restore_never_shows_customer_key(qapp, seeded_shop, admin_emp_id, owner):
    from ui.screens.pos_screen import POSScreen
    screen = POSScreen(show_message_box=False)
    try:
        for key in ("CUST_0123456789abcdef", "3520112345671"):
            screen._restore_draft({"cart": [], "customer_id": key,
                                   "selected_customer": {"id": key, "name": "Bilal Ahmed"}})
            assert key not in screen.lbl_cust_status.text()
            assert screen.lbl_cust_status.text() == "Bilal Ahmed"
            screen._restore_draft({"cart": [], "customer_id": key})
            assert key not in screen.lbl_cust_status.text()
            assert key[-6:] not in screen.lbl_cust_status.text()
    finally:
        screen.deleteLater()


# --- The system check speaks to the cashier, and a failed check is shown -----

def test_health_issues_do_not_show_raw_errors_or_paths(fresh_db, monkeypatch, tmp_path):
    from core import health_service

    def broken():
        raise RuntimeError(f"database disk image is malformed: {tmp_path}/pharma.db")
    monkeypatch.setattr(health_service, "get_conn", broken)
    monkeypatch.setattr(health_service.os, "access", lambda *_args: False)
    issues = health_service.SystemHealthService.run_diagnostics()["issues"]
    text = " ".join(issues)
    assert issues
    assert str(tmp_path) not in text
    assert "malformed" not in text and "RuntimeError" not in text
    assert "Settings" in text


def test_periodic_health_check_failure_is_shown(qapp, qtbot):
    from PySide6.QtWidgets import QMainWindow, QStatusBar
    from ui.app.application import start_runtime_status
    from ui.app.async_tasks import AsyncTaskRunner

    window = QMainWindow()
    window.status_bar = QStatusBar()
    window.current_user = {"username": "sara"}
    calls = []

    class Controller:
        def health(self):
            calls.append(1)
            if len(calls) == 1:
                return {"db_connected": True, "db_integrity_ok": True, "issues": []}
            raise ConnectionError("main computer unreachable")

    tasks = AsyncTaskRunner(window)
    checks = start_runtime_status(window, Controller(), tasks, health_interval_ms=60_000)
    qtbot.waitUntil(lambda: window.status_bar.currentMessage().endswith("Ready"), timeout=5000)
    checks.run_health_check()
    qtbot.waitUntil(lambda: "Ready" not in window.status_bar.currentMessage(), timeout=5000)
    assert "System check unavailable" in window.status_bar.currentMessage()
    window.deleteLater()


# --- Display density is a counter preference, like theme and text size ------

def test_counter_keeps_display_density_locally(fresh_db):
    from models.remote import RemoteModel

    class Client:
        terminal_id = "counter-2"
        def call(self, *args, **kwargs):
            raise AssertionError(f"display density must not go to the main computer: {args}")

    settings = RemoteModel("SettingsModel", Client())
    settings.update({"theme_mode": "dark", "font_scale": "1.1", "display_density": "compact"})
    assert settings.get("display_density", "standard") == "compact"
    assert settings.get_many(["display_density"], {"display_density": "standard"}) == {"display_density": "compact"}


def test_workstation_preferences_are_not_business_audit_events(seeded_shop, admin_emp_id):
    from core.settings_service import SettingsService
    assert SettingsService.update_settings({"theme_mode": "dark", "font_scale": "1.1", "display_density": "compact"},
                                           actor_id=admin_emp_id)
    assert _audit_rows(seeded_shop, "SETTINGS_CHANGED") == []


# --- Saving a supplier never freezes the window ------------------------------

def test_add_supplier_saves_off_the_ui_thread(qapp, qtbot, monkeypatch, seeded_shop, owner):
    import threading
    from ui.screens import inventory_screen
    release = threading.Event()
    seen = {}

    def slow_register(*args, **kwargs):
        seen["thread"] = threading.current_thread() is threading.main_thread()
        seen["operation_id"] = kwargs.get("operation_id")
        release.wait(5)
        return True, "Supplier saved."
    monkeypatch.setattr(inventory_screen._INVENTORY_CONTROLLER, "register_supplier", slow_register)
    dialog = inventory_screen.AddSupplierDialog()
    dialog.txt_name.setText("Lahore Medical Traders")
    dialog.on_save()
    assert not dialog.btn_save.isEnabled()
    qtbot.waitUntil(lambda: "thread" in seen, timeout=3000)
    assert seen["thread"] is False
    assert seen["operation_id"]
    release.set()
    from PySide6.QtWidgets import QDialog
    qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted, timeout=5000)


# --- A failed printer test explains itself without OS error text ------------

def test_print_service_error_is_not_shown_raw(fresh_db, monkeypatch):
    from core import receipt_service

    def broken():
        raise OSError("CUPS: client-error-not-found /var/run/cups/cups.sock")
    monkeypatch.setattr(receipt_service, "available_printers", broken)
    ok, detail = receipt_service.print_test_receipt("Counter Printer", detailed=True)
    assert not ok
    assert "cups" not in detail.lower() and "/var/run" not in detail
    assert "printer" in detail.lower()


def test_printer_test_failure_never_shows_a_traceback(qapp, qtbot, monkeypatch, fresh_db):
    from PySide6.QtWidgets import QMessageBox
    from ui.widgets import printer_setup_dialog
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, text, *a, **k: shown.append(text))
    dialog = printer_setup_dialog.PrinterSetupDialog()

    def crash(*_args, **_kwargs):
        raise RuntimeError("spooler exploded")
    monkeypatch.setattr(dialog.controller, "print_test_receipt", crash)
    dialog.print_test()
    qtbot.waitUntil(lambda: bool(shown), timeout=5000)
    assert "Traceback" not in shown[0] and "spooler exploded" not in shown[0]
    assert dialog.btn_test.isEnabled()
    dialog.deleteLater()


def test_background_task_failure_is_logged_for_support(qapp, qtbot):
    """Screens show a friendly message; the traceback must still reach the log."""
    import logging
    from ui.app.async_tasks import AsyncTaskRunner
    records = []

    class Keep(logging.Handler):
        def emit(self, record):
            records.append(self.format(record))
    handler = Keep()
    logging.getLogger("PharmaKhaatoTasks").addHandler(handler)
    try:
        errors = []

        def fail():
            raise ValueError("stock lookup failed")
        AsyncTaskRunner().run(fail, lambda _value: None, errors.append)
        qtbot.waitUntil(lambda: bool(errors), timeout=5000)
        assert any("stock lookup failed" in text and "Traceback" in text for text in records)
    finally:
        logging.getLogger("PharmaKhaatoTasks").removeHandler(handler)


def test_background_task_failures_reach_the_shop_log_file():
    import logging
    from logging.handlers import RotatingFileHandler
    import ui.app.application  # noqa: F401  attaches the log file at startup
    handlers = logging.getLogger("PharmaKhaatoTasks").handlers
    assert any(isinstance(handler, RotatingFileHandler) for handler in handlers)
