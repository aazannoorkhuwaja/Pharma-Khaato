"""Profit report: revenue minus the cost of the batches actually sold."""

from decimal import Decimal

import pytest


def _product(cur, name, units_per_strip=1):
    cur.execute(
        "INSERT INTO Products (product_name, company_name, category, barcode, stock_quantity, price, units_per_strip) "
        "VALUES (%s, 'Co', 'Cat', %s, 100, 15.0, %s)",
        (name, f"BC-{name}", units_per_strip),
    )
    return cur.lastrowid


def _batch(cur, product_id, cost):
    cur.execute(
        "INSERT INTO Batch (product_id, number_of_product, quantity, expiry_date, manufacture_Date, supplier_id, cost_price) "
        "VALUES (%s, %s, 100, '2099-12-31', '2026-01-01', 1, %s)",
        (product_id, f"B{product_id}-{cost}", cost),
    )
    return cur.lastrowid


def _sale(cur, day, lines, discount=0.0):
    """lines: (batch_id, smallest-unit quantity, line subtotal[, display quantity, multiplier, unit code])."""
    subtotal = sum(line[2] for line in lines)
    cur.execute(
        "INSERT INTO Purchase (number_of_products, total_price, price_with_tax, customer_id, employee_id, "
        "payment_method, discount_amount) VALUES (%s, %s, %s, 'WALKIN', 1, 'Cash', %s)",
        (len(lines), subtotal - discount, subtotal - discount, discount),
    )
    purchase_id = cur.lastrowid
    for line in lines:
        batch_id, quantity, line_subtotal = line[:3]
        display, multiplier, code = line[3:6] if len(line) > 3 else (quantity, 1, "UNIT")
        cur.execute(
            "INSERT INTO Sales_details (purchase_id, batch_id, Quantity, unit_price, line_subtotal, unit_code, "
            "unit_multiplier, display_quantity) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (purchase_id, batch_id, quantity, line_subtotal / display, line_subtotal, code, multiplier, display),
        )
    cur.execute(
        "INSERT INTO Receipt (printing_date, time, purchase_id, number_of_items) VALUES (%s, '10:00:00', %s, %s)",
        (day, purchase_id, len(lines)),
    )
    return purchase_id


def _return(cur, purchase_id, day, items):
    """items: (product_id, batch_id, quantity, base subtotal)."""
    refund = sum(item[3] for item in items)
    cur.execute(
        "INSERT INTO Customer_Returns (purchase_id, customer_id, employee_id, refund_amount, reason, return_date, "
        "return_time, refund_method, refund_status) VALUES (%s, 'WALKIN', 1, %s, 'test', %s, '11:00:00', 'Cash', 'RECORDED')",
        (purchase_id, refund, day),
    )
    return_id = cur.lastrowid
    for product_id, batch_id, quantity, subtotal in items:
        cur.execute(
            "INSERT INTO Return_Items (return_id, product_id, batch_id, quantity, unit_price, subtotal, restock_status) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'RESTOCKED')",
            (return_id, product_id, batch_id, quantity, subtotal / quantity, subtotal),
        )


@pytest.fixture()
def cur(seeded_shop):
    conn = seeded_shop.get_conn()
    cursor = conn.cursor()
    yield cursor
    conn.commit()


def _report(_cur, start, end=None):
    from core import db_engine
    db_engine.get_conn().commit()
    from core.profit_report import get_profit_report
    return get_profit_report(start, end or start)


def test_profit_uses_batch_cost(cur):
    product = _product(cur, "Panadol")
    batch = _batch(cur, product, 10.00)
    _sale(cur, "2026-12-01", [(batch, 4, 60.00)])
    report = _report(cur, "2026-12-01")
    assert report["revenue"] == Decimal("60.00")
    assert report["cost"] == Decimal("40.00")
    assert report["profit"] == Decimal("20.00")
    assert report["margin_percent"] == Decimal("33.33")
    assert report["rows"] == [{
        "product_name": "Panadol", "quantity": 4, "revenue": Decimal("60.00"),
        "cost": Decimal("40.00"), "profit": Decimal("20.00"),
    }]


def test_strip_sale_costs_smallest_units(cur):
    product = _product(cur, "Augmentin", units_per_strip=10)
    batch = _batch(cur, product, 1.00)
    # One strip: Quantity holds smallest units (10 tablets), display_quantity is 1.
    _sale(cur, "2026-12-01", [(batch, 10, 15.00, 1, 10, "STRIP")])
    report = _report(cur, "2026-12-01")
    assert report["revenue"] == Decimal("15.00")
    assert report["cost"] == Decimal("10.00")
    assert report["profit"] == Decimal("5.00")


def test_batch_without_cost_is_listed_not_counted(cur):
    product = _product(cur, "NoCost")
    batch = _batch(cur, product, None)
    _sale(cur, "2026-12-01", [(batch, 4, 60.00)])
    report = _report(cur, "2026-12-01")
    assert report["revenue"] == Decimal("0.00")
    assert report["cost"] == Decimal("0.00")
    assert report["profit"] == Decimal("0.00")
    assert report["margin_percent"] is None
    assert report["uncosted_revenue"] == Decimal("60.00")
    assert report["uncosted_products"] == ["NoCost"]
    assert report["rows"] == []


def test_discount_shared_across_lines(cur):
    first = _batch(cur, _product(cur, "First"), 5.00)
    second = _batch(cur, _product(cur, "Second"), 2.00)
    # Subtotals 60 + 40 = 100 with a Rs. 10 bill discount: 6 and 4 come off.
    _sale(cur, "2026-12-01", [(first, 6, 60.00), (second, 10, 40.00)], discount=10.00)
    report = _report(cur, "2026-12-01")
    assert report["revenue"] == Decimal("90.00")
    assert report["cost"] == Decimal("50.00")
    assert report["profit"] == Decimal("40.00")
    by_name = {row["product_name"]: row for row in report["rows"]}
    assert by_name["First"]["revenue"] == Decimal("54.00")
    assert by_name["First"]["profit"] == Decimal("24.00")
    assert by_name["Second"]["revenue"] == Decimal("36.00")
    assert by_name["Second"]["profit"] == Decimal("16.00")
    assert [row["product_name"] for row in report["rows"]] == ["First", "Second"]


def test_return_on_later_day_reduces_that_day_only(cur):
    product = _product(cur, "Brufen")
    batch = _batch(cur, product, 10.00)
    purchase = _sale(cur, "2026-12-01", [(batch, 4, 60.00)])
    _return(cur, purchase, "2026-12-02", [(product, batch, 1, 15.00)])

    sale_day = _report(cur, "2026-12-01")
    assert (sale_day["revenue"], sale_day["cost"], sale_day["profit"]) == (
        Decimal("60.00"), Decimal("40.00"), Decimal("20.00"))

    return_day = _report(cur, "2026-12-02")
    assert (return_day["revenue"], return_day["cost"], return_day["profit"]) == (
        Decimal("-15.00"), Decimal("-10.00"), Decimal("-5.00"))

    both = _report(cur, "2026-12-01", "2026-12-02")
    assert (both["revenue"], both["cost"], both["profit"]) == (
        Decimal("45.00"), Decimal("30.00"), Decimal("15.00"))
    assert both["rows"][0]["quantity"] == 3


def test_return_of_discounted_sale_gives_back_the_discounted_revenue(cur):
    product = _product(cur, "Disc")
    batch = _batch(cur, product, 10.00)
    purchase = _sale(cur, "2026-12-01", [(batch, 4, 60.00)], discount=6.00)
    _return(cur, purchase, "2026-12-01", [(product, batch, 4, 60.00)])
    report = _report(cur, "2026-12-01")
    assert (report["revenue"], report["cost"], report["profit"]) == (
        Decimal("0.00"), Decimal("0.00"), Decimal("0.00"))


def test_cashier_cannot_read_profit(seeded_shop, admin_emp_id):
    from core import auth_service
    from controllers.reports_controller import ReportsController
    from ui.app.state.session_state import SessionState
    ok, _ = auth_service.create_employee('till1', 'cashpass123', 'Sara', 'Khan', 'Cashier', actor_id=admin_emp_id)
    assert ok
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT Employee_id FROM Employee WHERE username='till1'")
    cashier_id = cur.fetchone()[0]
    state = SessionState.get_instance()
    try:
        state.set_user({'id': cashier_id, 'username': 'till1', 'occupation': 'Admin'})
        with pytest.raises(PermissionError):
            ReportsController().profit("2026-12-01", "2026-12-01")
        state.set_user({'id': admin_emp_id, 'username': 'admin', 'occupation': 'Admin'})
        assert ReportsController().profit("2026-12-01", "2026-12-01")["revenue"] == Decimal("0.00")
    finally:
        state.clear_user()


def test_real_sale_and_return_through_the_services(seeded_shop, admin_emp_id, cash_shift):
    """Money written by checkout and returns reads back at the right scale."""
    from core import db_engine, pos_service, return_service
    from core.business_time import business_date
    from core.profit_report import get_profit_report
    conn = db_engine.get_conn()
    conn.cursor().execute("UPDATE Batch SET cost_price = 9.5 WHERE id = 1")
    conn.commit()
    ok, message = pos_service.confirm_sale(
        None, admin_emp_id, [{"prod_id": 1, "name": "TestMed", "price": 15.0, "qty": 4}],
        payment_method="Cash",
    )
    assert ok, message
    purchase_id = int(message.split("Sale #")[1].split(" ")[0])
    ok, result = return_service.process_return(
        purchase_id, [{"batch_id": 1, "qty": 1}], admin_emp_id,
        reason="Changed mind", condition="SELLABLE",
    )
    assert ok, result
    today = business_date().isoformat()
    report = get_profit_report(today, today)
    assert report["revenue"] == Decimal("45.00")
    assert report["cost"] == Decimal("28.50")
    assert report["profit"] == Decimal("16.50")
    assert report["rows"][0]["quantity"] == 3


def _settle(qtbot):
    from PySide6.QtCore import QThreadPool
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


def _tab_titles(screen):
    return [screen.tabs.tabText(i) for i in range(screen.tabs.count()) if screen.tabs.isTabVisible(i)]


def test_profit_tab_shows_owner_the_report(owner, qtbot):
    from core import db_engine
    from ui.screens.reports_screen import ReportsScreen
    from controllers.shop_clock import shop_today
    cur = db_engine.get_conn().cursor()
    product = _product(cur, "Panadol")
    batch = _batch(cur, product, 10.00)
    _sale(cur, str(shop_today()), [(batch, 4, 60.00)])
    _sale(cur, str(shop_today()), [(_batch(cur, _product(cur, "Mystery"), None), 1, 25.00)])
    db_engine.get_conn().commit()

    screen = ReportsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    assert "Profit" in _tab_titles(screen)
    screen.tabs.setCurrentWidget(screen.profit_tab)
    qtbot.waitUntil(lambda: screen.card_profit.val_label.text() == "Rs. 20.00", timeout=10000)
    assert screen.card_revenue.val_label.text() == "Rs. 60.00"
    assert screen.card_cost.val_label.text() == "Rs. 40.00"
    assert screen.card_margin.val_label.text() == "33.33%"
    assert screen.tbl_profit.rowCount() == 1
    assert screen.tbl_profit.item(0, 0).text() == "Panadol"
    assert not screen.lbl_uncosted.isHidden()
    assert "Mystery" in screen.lbl_uncosted.text()
    assert "Rs. 25.00" in screen.lbl_uncosted.text()
    _settle(qtbot)


def test_profit_tab_hidden_from_staff(qapp, seeded_shop, admin_emp_id, qtbot):
    from core import auth_service
    from ui.app.state.session_state import SessionState
    from ui.screens.reports_screen import ReportsScreen
    ok, _ = auth_service.create_employee('pharm1', 'pharmpass123', 'Ali', 'Raza', 'Pharmacist', actor_id=admin_emp_id)
    assert ok
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT Employee_id FROM Employee WHERE username='pharm1'")
    state = SessionState.get_instance()
    state.set_user({'id': cur.fetchone()[0], 'username': 'pharm1', 'occupation': 'Pharmacist'})
    try:
        screen = ReportsScreen(show_message_box=False)
        qtbot.addWidget(screen)
        assert "Profit" not in _tab_titles(screen)
        _settle(qtbot)
    finally:
        state.clear_user()


def test_demoted_owner_loses_profit_at_once(owner, admin_emp_id, seeded_shop):
    """The role is read from Employee on every request, not from a cached copy."""
    from controllers.reports_controller import ReportsController
    controller = ReportsController()
    controller.profit("2026-12-01", "2026-12-01")  # warms any role cache
    conn = seeded_shop.get_conn()
    conn.cursor().execute("UPDATE Employee SET occupation='Pharmacist' WHERE Employee_id=%s", (admin_emp_id,))
    conn.commit()
    try:
        with pytest.raises(PermissionError):
            controller.profit("2026-12-01", "2026-12-01")
    finally:
        conn.cursor().execute("UPDATE Employee SET occupation='Admin' WHERE Employee_id=%s", (admin_emp_id,))
        conn.commit()


def test_profit_queries_read_only_the_bills_in_range(seeded_shop):
    """Sharing the discount must not add up every sale line the shop ever made."""
    from core import profit_report
    cur = seeded_shop.get_conn().cursor()
    for sql, params in ((profit_report._SALES_SQL, profit_report._sales_params),
                        (profit_report._RETURNS_SQL, profit_report._returns_params)):
        cur.execute("EXPLAIN QUERY PLAN " + sql, params("2026-12-01", "2026-12-02"))
        plan = [str(row[-1]) for row in cur.fetchall()]
        assert not any(step.startswith("SCAN Sales_details") for step in plan), plan
