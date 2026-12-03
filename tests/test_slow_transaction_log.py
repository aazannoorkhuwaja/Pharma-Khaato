"""A transaction that holds the shared database lock too long is logged.

Every counter's sale waits on this lock, so a slow read anywhere looks like a
slow till. Field test (v2.5.1): one name search made another counter's sale
wait 10.6 s, and nothing in the logs said why.
"""
import logging
import time


def _capture(monkeypatch):
    from core import db_engine
    messages = []
    handler = logging.Handler()
    handler.emit = lambda record: messages.append(record.getMessage())
    db_engine.logger.addHandler(handler)
    monkeypatch.setattr(db_engine, "_SLOW_TRANSACTION_MS", 50)
    return db_engine, messages, handler


def test_slow_transaction_names_its_caller(fresh_db, monkeypatch):
    db_engine, messages, handler = _capture(monkeypatch)
    try:
        def slow_report_query():
            with db_engine.get_db() as (_conn, cur):
                cur.execute("SELECT 1")
                time.sleep(0.08)
        slow_report_query()
        with db_engine.get_db() as (_conn, cur):
            cur.execute("SELECT 1")
    finally:
        db_engine.logger.removeHandler(handler)
    slow = [message for message in messages if "Shop database was held" in message]
    assert len(slow) == 1 and "slow_report_query" in slow[0] and "test_slow_transaction_log.py" in slow[0]


def test_nested_transactions_are_reported_once_by_the_owner(fresh_db, monkeypatch):
    db_engine, messages, handler = _capture(monkeypatch)
    try:
        with db_engine.get_db(immediate=True) as (_conn, cur):
            with db_engine.get_db() as (_inner, inner):
                inner.execute("SELECT 1")
                time.sleep(0.08)
    finally:
        db_engine.logger.removeHandler(handler)
    assert len([message for message in messages if "Shop database was held" in message]) == 1
