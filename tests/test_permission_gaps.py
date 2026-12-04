"""Permission checks hold below the UI, and navigation fails closed.

Field test (v2.5.1): core inventory functions accepted stock changes named to a
cashier, and the screen list granted every screen when no user was signed in.
"""
from types import SimpleNamespace


def _cashier(admin_emp_id):
    from core.auth_service import create_employee
    from core.db_engine import get_db
    assert create_employee("till", "counterpass", "Test", "Cashier", "Salesman", actor_id=admin_emp_id)[0]
    with get_db() as (_conn, cur):
        cur.execute("SELECT Employee_id FROM Employee WHERE username='till'")
        return int(cur.fetchone()[0])


def test_cashier_cannot_change_stock_through_core_services(seeded_shop, admin_emp_id):
    from core.inventory_service import add_batch, update_product, set_batch_count, register_product, register_supplier
    cashier = _cashier(admin_emp_id)
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT quantity FROM Batch WHERE id=1")
    before = cur.fetchone()[0]
    assert not add_batch(1, 1, 10, "2099-12-31", employee_id=cashier)[0]
    assert not set_batch_count(1, 0, "count check", employee_id=cashier)[0]
    assert not update_product(1, name="Renamed", price=1, employee_id=cashier)[0]
    assert not register_product("Cashier Added 5mg", 10, employee_id=cashier)[0]
    assert not register_supplier("Cashier Supplier", "0300", employee_id=cashier)[0]
    cur.execute("SELECT COUNT(*) FROM Products WHERE product_name='Cashier Added 5mg'")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM Supplier WHERE supplier_name='Cashier Supplier'")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT quantity FROM Batch WHERE id=1")
    assert cur.fetchone()[0] == before
    cur.execute("SELECT product_name FROM Products WHERE id=1")
    assert cur.fetchone()[0] == "TestMed"


def test_manager_and_internal_stock_changes_still_work(seeded_shop, admin_emp_id):
    from core.inventory_service import add_batch, register_product, register_supplier
    from models.services import InventoryModel
    assert add_batch(1, 1, 10, "2099-12-31", employee_id=admin_emp_id)[0]
    assert register_product("Owner Added 5mg", 10, employee_id=admin_emp_id)[0]
    assert register_supplier("Owner Supplier", "0300", employee_id=admin_emp_id)[0]
    assert InventoryModel().register_product("Model Added 5mg", 10, employee_id=admin_emp_id)[0]
    assert register_product("Setup Added 5mg", 10)[0]  # first-run setup and practice data
    assert add_batch(1, 1, 5, "2099-12-31")[0]  # first-run setup and practice data


def test_screens_fail_closed_without_signed_in_user():
    from ui.app.main_window import MainWindow
    allowed = MainWindow.get_allowed_screens
    assert allowed(SimpleNamespace(current_user=None)) == []
    assert allowed(SimpleNamespace(current_user={})) == []
    assert "settings" not in allowed(SimpleNamespace(current_user={"id": 5}))
    assert "settings" in allowed(SimpleNamespace(current_user={"id": 1, "occupation": "Admin"}))
    assert allowed(SimpleNamespace(current_user={"id": 2, "occupation": "Salesman"})) == [
        "pos", "customers", "khatoo", "cash_session"]
