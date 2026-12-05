"""A transaction that holds the shared database lock too long is logged.

Every counter's sale waits on this lock, so a slow read anywhere looks like a
slow till. Field test (v2.5.1): one name search made another counter's sale
wait 10.6 s, and nothing in the logs said why.
"""
import logging
import time

import pytest


@pytest.fixture
def slow_log(fresh_db, monkeypatch, caplog):
    """The engine with a 50 ms threshold, and a reader for its slow-lock messages."""
    from core import db_engine
    monkeypatch.setattr(db_engine, "_SLOW_TRANSACTION_MS", 50)
    caplog.set_level(logging.WARNING, logger=db_engine.logger.name)

    def messages():
        return [record.getMessage() for record in caplog.records if "Shop database was held" in record.getMessage()]
    return db_engine, messages


def test_slow_transaction_names_its_caller(slow_log):
    db_engine, messages = slow_log

    def slow_report_query():
        with db_engine.get_db() as (_conn, cur):
            cur.execute("SELECT 1")
            time.sleep(0.08)
    slow_report_query()
    with db_engine.get_db() as (_conn, cur):
        cur.execute("SELECT 1")
    slow = messages()
    assert len(slow) == 1 and "slow_report_query" in slow[0] and "test_slow_transaction_log.py" in slow[0]


def test_nested_transactions_are_reported_once_by_the_owner(slow_log):
    db_engine, messages = slow_log
    with db_engine.get_db(immediate=True) as (_conn, cur):
        with db_engine.get_db() as (_inner, inner):
            inner.execute("SELECT 1")
            time.sleep(0.08)
    assert len(messages()) == 1


def test_log_names_real_caller_through_wrappers_and_separates_lock_waits(slow_log, caplog):
    """Code review: the caller was taken at a fixed stack depth, and time spent
    waiting for another program's write lock was blamed on the caller."""
    import sqlite3
    import threading
    from contextlib import ExitStack
    from core.path_manager import PathManager
    db_engine, messages = slow_log
    with db_engine.get_db() as (_conn, cur):  # let the app create the shop database first
        cur.execute("SELECT 1")
    caplog.clear()
    other = sqlite3.connect(PathManager.get_db_path(), check_same_thread=False)
    try:
        def wrapped_report_query():
            with ExitStack() as stack:
                _conn, cur = stack.enter_context(db_engine.get_db())
                cur.execute("SELECT 1")
                time.sleep(0.08)
        wrapped_report_query()
        other.execute("BEGIN IMMEDIATE")  # another program holds the write lock
        threading.Timer(0.12, other.rollback).start()

        def stock_receipt():
            with db_engine.get_db(immediate=True) as (_conn, cur):
                cur.execute("SELECT 1")
        stock_receipt()
    finally:
        other.close()
    slow = messages()
    assert len(slow) == 2, slow
    assert "wrapped_report_query" in slow[0] and "waiting" not in slow[0]
    assert "stock_receipt" in slow[1] and "waiting for another program's write lock" in slow[1]
