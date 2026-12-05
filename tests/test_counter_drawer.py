"""One counter, one drawer: supervisor cash actions use the counter's open shift.

Field test (v2.5.1): with a cashier's shift open, a pharmacist or owner could not
refund or correct cash on that counter, and could not open a second shift there.
Cash paid out must also never exceed what the drawer should hold.
"""
import uuid


def _staff(admin_emp_id, username, occupation):
    from core.auth_service import create_employee
    from core.db_engine import get_db
    assert create_employee(username, "counterpass", "Test", occupation, occupation, actor_id=admin_emp_id)[0]
    with get_db() as (_conn, cur):
        cur.execute("SELECT Employee_id FROM Employee WHERE username=%s", (username,))
        return int(cur.fetchone()[0])


def _sale(employee_id, qty, method="Cash", customer=None):
    from core.pos_service import confirm_sale
    ok, msg = confirm_sale(customer, employee_id, [{"prod_id": 1, "name": "TestMed", "price": 15.0, "qty": qty}],
                           payment_method=method)
    assert ok, msg
    return int(msg.split("Sale #")[1].split(" ")[0])


def _count(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def test_pharmacist_refunds_from_cashiers_open_shift(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session, get_session_cash_summary, get_active_session
    from core.return_service import process_return
    cashier = _staff(admin_emp_id, "till", "Salesman")
    pharmacist = _staff(admin_emp_id, "pharma", "Pharmacist")
    ok, shift = open_session(cashier, 100)
    assert ok
    purchase = _sale(cashier, 2)
    assert get_session_cash_summary(shift)["expected_cash"] == 130.0
    # The pharmacist cannot open a second shift on the same counter ...
    assert not open_session(pharmacist, 0)[0]
    # ... but can still pay the refund from the drawer that is open there.
    ok, result = process_return(purchase, [{"batch_id": 1, "qty": 1}], pharmacist, reason="Wrong strength")
    assert ok, result
    assert get_session_cash_summary(shift)["expected_cash"] == 115.0
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT session_id, employee_id FROM Cash_Movement WHERE movement_type='REFUND'")
    assert cur.fetchall() == [(shift, pharmacist)]
    assert get_active_session(cashier)["id"] == shift


def test_cash_refund_cannot_exceed_drawer_cash(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session, record_cash_movement, get_session_cash_summary
    from core.return_service import process_return
    ok, shift = open_session(admin_emp_id, 0)
    assert ok
    purchase = _sale(admin_emp_id, 2)
    assert record_cash_movement(shift, admin_emp_id, "CASH_OUT", 25, "bank deposit")[0]
    cur = seeded_shop.get_conn().cursor()
    stock = _count(cur, "SELECT quantity FROM Batch WHERE id=1")
    ok, message = process_return(purchase, [{"batch_id": 1, "qty": 1}], admin_emp_id)
    assert not ok and "Rs.5.00" in message
    assert _count(cur, "SELECT COUNT(*) FROM Customer_Returns") == 0
    assert _count(cur, "SELECT quantity FROM Batch WHERE id=1") == stock
    assert get_session_cash_summary(shift)["expected_cash"] == 5.0


def test_refund_without_any_open_shift_on_counter_is_refused(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session, close_session
    from core.return_service import process_return
    ok, shift = open_session(admin_emp_id, 100)
    purchase = _sale(admin_emp_id, 1)
    assert close_session(shift, 115, employee_id=admin_emp_id)[0]
    ok, message = process_return(purchase, [{"batch_id": 1, "qty": 1}], admin_emp_id)
    assert not ok and "Open a cash shift on this counter" in message


def test_shift_on_another_counter_is_never_used(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session
    from core.return_service import process_return
    cashier = _staff(admin_emp_id, "till", "Salesman")
    assert open_session(cashier, 100, terminal_id="counter-2")[0]
    ok, _shift = open_session(admin_emp_id, 100)
    purchase = _sale(admin_emp_id, 1)
    ok, message = process_return(purchase, [{"batch_id": 1, "qty": 1}], _staff(admin_emp_id, "pharma", "Pharmacist"),
                                 terminal_id="counter-3")
    assert not ok and "Open a cash shift on this counter" in message


def test_owner_reverses_cash_credit_payment_at_cashiers_counter(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session, get_session_cash_summary
    from core.credit_payment_service import record_customer_payment, reverse_credit_payment
    from core.customer_service import create_customer
    cashier = _staff(admin_emp_id, "till", "Salesman")
    ok, _message, customer = create_customer("Ahmed Ali", phone="03001234567")
    assert ok
    _sale(admin_emp_id, 4, method="Khatoo Credit", customer=customer)
    ok, shift = open_session(cashier, 0)
    assert ok
    ok, message, payment = record_customer_payment(customer, 50, cashier, operation_id=uuid.uuid4().hex)
    assert ok, message
    payment_id = payment["payment_ids"][0]
    ok, message, _ = reverse_credit_payment(payment_id, admin_emp_id, "Entered against wrong customer",
                                            operation_id=uuid.uuid4().hex)
    assert ok, message
    assert get_session_cash_summary(shift)["expected_cash"] == 0.0


def test_credit_reversal_cannot_overdraw_drawer(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session, record_cash_movement
    from core.credit_payment_service import record_customer_payment, reverse_credit_payment
    from core.customer_service import create_customer
    ok, _message, customer = create_customer("Ahmed Ali", phone="03001234567")
    _sale(admin_emp_id, 4, method="Khatoo Credit", customer=customer)
    ok, shift = open_session(admin_emp_id, 0)
    ok, message, payment = record_customer_payment(customer, 50, admin_emp_id, operation_id=uuid.uuid4().hex)
    assert ok, message
    assert record_cash_movement(shift, admin_emp_id, "CASH_OUT", 30, "bank deposit")[0]
    payment_id = payment["payment_ids"][0]
    ok, message, _ = reverse_credit_payment(payment_id, admin_emp_id, "Wrong customer", operation_id=uuid.uuid4().hex)
    assert not ok and "Rs.20.00" in message


def test_cashier_cannot_put_cash_into_another_cashiers_shift(seeded_shop, admin_emp_id):
    """Security review: the counter-shift fallback let any staff member post a
    cash collection into the shift open on a counter they named, so one cashier
    could keep a customer's cash and leave another cashier's drawer short."""
    from core.cash_session_service import open_session, get_session_cash_summary
    from core.credit_payment_service import record_customer_payment
    from core.customer_service import create_customer
    cashier_b = _staff(admin_emp_id, "till", "Salesman")
    cashier_a = _staff(admin_emp_id, "till2", "Salesman")
    pharmacist = _staff(admin_emp_id, "pharma", "Pharmacist")
    ok, _message, customer = create_customer("Ahmed Ali", phone="03001234567")
    _sale(admin_emp_id, 4, method="Khatoo Credit", customer=customer)
    ok, shift_b = open_session(cashier_b, 0, terminal_id="counter-2")
    assert ok
    ok, message, _ = record_customer_payment(customer, 50, cashier_a, operation_id=uuid.uuid4().hex,
                                             terminal_id="counter-2")
    assert not ok and "shift" in message.lower(), message
    assert get_session_cash_summary(shift_b)["expected_cash"] == 0.0
    # A supervisor at that till still takes the cash into its open drawer.
    ok, message, _ = record_customer_payment(customer, 50, pharmacist, operation_id=uuid.uuid4().hex,
                                             terminal_id="counter-2")
    assert ok, message
    assert get_session_cash_summary(shift_b)["expected_cash"] == 50.0
