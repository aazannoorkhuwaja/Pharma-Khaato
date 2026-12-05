"""The owner gives discounts without asking anyone; cashiers still need approval above their limit."""


def _sell(employee_id, discount=75.0):
    from core.pos_service import CheckoutRequest, POSTransactionEngine
    return POSTransactionEngine.process_checkout(CheckoutRequest(
        'WALKIN', employee_id, [{'prod_id': 1, 'qty': 10, 'price': 15.0}],
        payment_method='Card', discount=discount))


def test_owner_discount_above_limit_needs_no_approval(seeded_shop, admin_emp_id):
    result = _sell(admin_emp_id)
    assert result.success, result.message


def test_cashier_discount_above_limit_still_needs_approval(seeded_shop, admin_emp_id):
    from core import auth_service
    ok, _ = auth_service.create_employee('cashier1', 'cashpass123', 'Sara', 'Khan', 'Cashier', actor_id=admin_emp_id)
    assert ok
    with seeded_shop.get_db() as (_, cur):
        cur.execute("SELECT Employee_id FROM Employee WHERE username='cashier1'")
        cashier_id = cur.fetchone()[0]
    result = _sell(cashier_id)
    assert not result.success
    assert 'approval' in result.message.lower()


def test_is_owner_reads_role_from_database(seeded_shop, admin_emp_id):
    from core.manager_auth_service import is_owner
    with seeded_shop.get_db() as (_, cur):
        assert is_owner(cur, admin_emp_id)
        assert not is_owner(cur, 999999)
