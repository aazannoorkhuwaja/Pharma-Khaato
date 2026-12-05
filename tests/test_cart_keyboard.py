"""Regression: keys pressed in the New Sale cart must not raise.

2.5.0-2.5.2 compared key presses with ``Qt.Key_Hyphen``, which PySide6 does
not define. With a cart row selected, every key other than Delete, Backspace,
+ and = raised AttributeError, so arrow keys, Tab and Enter were swallowed and
the minus key never lowered the quantity.
"""
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QTableWidgetItem  # noqa: E402

from ui.widgets.pos_widgets import CartTableWidget  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _cart(app):
    changes, deletes = [], []
    cart = CartTableWidget(
        on_delete_callback=deletes.append,
        on_qty_change_callback=lambda row, delta: changes.append((row, delta)),
    )
    cart.setRowCount(3)
    for row in range(3):
        cart.setItem(row, 0, QTableWidgetItem(f"Medicine {row}"))
    cart.setCurrentCell(1, 0)
    return cart, changes, deletes


def _press(widget, key, modifiers=Qt.NoModifier, text=""):
    widget.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, modifiers, text))


def test_minus_key_lowers_quantity(app):
    cart, changes, _ = _cart(app)
    _press(cart, Qt.Key_Minus, text="-")
    _press(cart, Qt.Key_Minus, Qt.KeypadModifier, "-")
    assert changes == [(1, -1), (1, -1)]


def test_plus_and_delete_still_work(app):
    cart, changes, deletes = _cart(app)
    _press(cart, Qt.Key_Plus, text="+")
    _press(cart, Qt.Key_Delete)
    assert changes == [(1, 1)]
    assert deletes == [1]


@pytest.mark.parametrize("key", [Qt.Key_Down, Qt.Key_Up, Qt.Key_Tab, Qt.Key_Return, Qt.Key_5, Qt.Key_A])
def test_other_keys_reach_the_table_without_error(app, key):
    cart, changes, deletes = _cart(app)
    _press(cart, key)  # raised AttributeError before the fix
    assert changes == [] and deletes == []


def test_arrow_keys_move_between_cart_rows(app):
    cart, _, _ = _cart(app)
    _press(cart, Qt.Key_Down)
    assert cart.currentRow() == 2


def test_every_qt_key_name_in_the_app_exists():
    """Catch misspelled Qt.Key_* names anywhere in the shipped code."""
    names = set()
    for folder in ("ui", "core", "controllers"):
        for path in (ROOT / folder).rglob("*.py"):
            names.update(re.findall(r"\bQt\.(Key_[A-Za-z0-9_]+)", path.read_text(encoding="utf-8")))
    missing = sorted(name for name in names if not hasattr(Qt, name))
    assert not missing, f"Qt has no key named: {missing}"
