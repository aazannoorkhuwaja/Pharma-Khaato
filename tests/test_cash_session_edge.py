"""Cash session lifecycle: open/move/expected/close edge cases."""


class TestOpenSession:
    def test_negative_float_rejected(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, msg = css.open_session(admin_emp_id, opening_cash=-5)
        assert not ok

    def test_duplicate_open_rejected(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, _ = css.open_session(admin_emp_id, 100)
        assert ok
        ok2, msg2 = css.open_session(admin_emp_id, 50)
        assert not ok2 and "already" in str(msg2).lower()


class TestMovements:
    def test_invalid_movement_type_rejected(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, _ = css.open_session(admin_emp_id, 100)
        assert ok
        ok1, _ = css.record_cash_movement(1, admin_emp_id, "PAYOUT", 10)
        assert not ok1

    def test_nonpositive_amount_rejected(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, _ = css.open_session(admin_emp_id, 100)
        assert ok
        assert not css.record_cash_movement(1, admin_emp_id, "CASH_IN", 0)[0]
        assert not css.record_cash_movement(1, admin_emp_id, "CASH_IN", -5)[0]

    def test_cash_in_out_change_expected_cash(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, sid = css.open_session(admin_emp_id, 500)
        assert ok
        ok1, _ = css.record_cash_movement(sid, admin_emp_id, "CASH_OUT", 120.00, "supplier payment")
        ok2, _ = css.record_cash_movement(sid, admin_emp_id, "CASH_IN", 30.50, "found cash")
        assert ok1 and ok2
        _opening, _sales, expected = css.calculate_expected_cash(sid)
        assert abs(expected - (500 - 120 + 30.5)) < 0.001

    def test_cash_out_cannot_exceed_drawer(self, seeded_shop, admin_emp_id):
        # Field test: Rs.10,000 cash-out from a ~Rs.125 drawer left expected cash at -9,874.94.
        from core import cash_session_service as css
        ok, sid = css.open_session(admin_emp_id, 125)
        assert ok
        ok_big, msg = css.record_cash_movement(sid, admin_emp_id, "CASH_OUT", 10000, "too much")
        assert not ok_big and "125.00" in msg
        assert not css.record_cash_movement(sid, admin_emp_id, "REFUND", 125.01, "too much")[0]
        assert css.record_cash_movement(sid, admin_emp_id, "CASH_OUT", 125, "all of it")[0]
        assert css.calculate_expected_cash(sid)[2] == 0
        assert not css.record_cash_movement(sid, admin_emp_id, "CASH_OUT", 0.01, "empty drawer")[0]
        assert css.record_cash_movement(sid, admin_emp_id, "CASH_IN", 50, "owner float")[0]
        assert css.record_cash_movement(sid, admin_emp_id, "CASH_OUT", 50, "supplier")[0]


class TestCloseSession:
    def test_close_with_shortage(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, sid = css.open_session(admin_emp_id, 200)
        assert ok
        # Count Rs.190 — Rs.10 shortage must be accepted and session closed.
        ok_c, result = css.close_session(sid, 190.0, notes="short test", employee_id=admin_emp_id)
        assert ok_c, result
        assert css.get_active_session(admin_emp_id) is None

    def test_expected_equals_opening_when_no_activity(self, seeded_shop, admin_emp_id):
        from core import cash_session_service as css
        ok, sid = css.open_session(admin_emp_id, 300)
        assert ok
        _o, _s, expected = css.calculate_expected_cash(sid)
        assert abs(expected - 300) < 0.001
