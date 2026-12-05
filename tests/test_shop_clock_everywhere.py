"""Screens and services use shop time, never the PC's own clock.

Field test (v2.5.1): on a PC set to UTC, two sales made after 7 PM (past midnight
in Pakistan) were stored on the next shop day, but Reports opened on the PC's
date and showed zero sales.
"""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Technical timestamps (backup/support file names, migration records) and the
# database engine's old SQL date rewrites may use the PC clock; business dates
# may not.
_TECHNICAL = {"core/backup_service.py", "core/migration_manager.py", "core/support_service.py",
              "core/business_time.py", "core/db_engine.py"}


def _os_clock_calls(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            name = getattr(owner, "id", getattr(owner, "attr", ""))
            if (name, node.func.attr) in {("datetime", "now"), ("date", "today"), ("datetime", "today"),
                                          ("QDate", "currentDate"), ("QDateTime", "currentDateTime")}:
                if not (node.func.attr == "now" and node.args):  # datetime.now(tz) is explicit
                    yield node.lineno
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                "'localtime'" in node.value or "CURDATE()" in node.value or "DATE('now'" in node.value):
            yield node.lineno


def test_no_business_code_reads_the_pc_clock():
    offenders = []
    for folder in ("core", "controllers", "models", "ui"):
        for path in (ROOT / folder).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if rel in _TECHNICAL:
                continue
            offenders += [f"{rel}:{line}" for line in _os_clock_calls(path)]
    assert offenders == []


def test_clock_zone_warning(monkeypatch):
    from core.business_time import clock_zone_warning
    monkeypatch.setenv("PHARMA_KHAATO_TIMEZONE", "Asia/Karachi")
    karachi = datetime(2026, 12, 3, 20, 37, tzinfo=timezone(timedelta(hours=5)))
    assert clock_zone_warning(karachi) == ""
    utc = datetime(2026, 12, 3, 20, 37, tzinfo=timezone.utc)
    message = clock_zone_warning(utc)
    assert "UTC+00:00" in message and "Asia/Karachi (UTC+05:00)" in message


def test_debt_aging_uses_shop_date(seeded_shop, admin_emp_id, monkeypatch):
    from core import customer_service
    from core.customer_service import create_customer, get_customer_debt_aging
    from core.pos_service import confirm_sale
    ok, _msg, ref = create_customer("Ahmed Ali", phone="03001234567")
    assert confirm_sale(ref, admin_emp_id, [{"prod_id": 1, "name": "TestMed", "price": 15, "qty": 2}],
                        payment_method="Khatoo Credit")[0]
    sale_day = customer_service.business_date()
    monkeypatch.setattr(customer_service, "business_date", lambda: sale_day + timedelta(days=45))
    assert get_customer_debt_aging(ref)["31_60"] == 30.0


def test_discount_approval_audit_uses_audit_log_time_format(seeded_shop, cashier_emp_id):
    """Code review: approval rows were written as 2026-12-04T10:00:00+05:00 while
    the rest of the audit log uses 2026-12-04 10:00:00, so date filters on the
    log skipped that day's approvals."""
    import re
    from core.manager_auth_service import issue_discount_approval
    from core.pos_service import POSTransactionEngine
    from tests.test_financial_integrity import request
    req = request(cashier_emp_id, discount=5)
    token, message = issue_discount_approval("admin", "secret123", cashier_emp_id, 5, 15)
    assert token, message
    req.manager_approval_token = token
    assert POSTransactionEngine.process_checkout(req).success
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT timestamp FROM Audit_Log WHERE action='DISCOUNT_APPROVAL_USED'")
    stamps = [row[0] for row in cur.fetchall()]
    assert stamps and all(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", s) for s in stamps), stamps
