"""Every key on every input of the main screens must be harmless.

2.5.2 crashed when a cashier pressed a key the cart handled with a Qt name that
PySide6 does not have. Unit tests never pressed that key. Here every Qt key,
alone and with Ctrl, Shift or Alt, is sent to every focusable input of each
major screen and the sign-in screen. Dialogs and file pickers are answered
automatically so a key that opens one cannot block the run; pytest-qt fails the
test if any key handler raises.
"""
import pytest
from PySide6.QtCore import QEvent, Qt, QThreadPool
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox,
                               QDialog, QFileDialog, QLineEdit, QMessageBox, QPlainTextEdit, QTextEdit, QWidget)

SCREENS = [
    ("ui.screens.pos_screen", "POSScreen"), ("ui.screens.inventory_screen", "InventoryScreen"),
    ("ui.screens.customer_screen", "CustomerScreen"), ("ui.screens.khatoo_screen", "KhatooScreen"),
    ("ui.screens.cash_session_screen", "CashSessionScreen"), ("ui.screens.reports_screen", "ReportsScreen"),
    ("ui.screens.returns_screen", "ReturnsScreen"), ("ui.screens.settings_screen", "SettingsScreen"),
]
INPUTS = (QLineEdit, QAbstractItemView, QAbstractSpinBox, QComboBox, QTextEdit, QPlainTextEdit, QAbstractButton)
KEYS = sorted({int(member.value) for member in Qt.Key})
MODIFIERS = [Qt.NoModifier, Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier]


@pytest.fixture
def no_blocking_dialogs(monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtPrintSupport import QPrintDialog
    monkeypatch.setattr(QDialog, "exec", lambda self, *a: QDialog.Rejected)
    monkeypatch.setattr(QPrintDialog, "exec", lambda self, *a: QDialog.Rejected)
    monkeypatch.setattr(QMessageBox, "exec", lambda self, *a: QMessageBox.Cancel)
    for name in ("question", "warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.No))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda *a, **k: False))


def _press_everything(qapp, root):
    inputs = [w for w in root.findChildren(QWidget) if isinstance(w, INPUTS)]
    # Buttons only matter for their own shortcuts; one is enough to cover button key handling.
    buttons = [w for w in inputs if isinstance(w, QAbstractButton)][:1]
    targets = [w for w in inputs if not isinstance(w, QAbstractButton)] + buttons + [root]
    from shiboken6 import isValid
    for widget in targets:
        for modifier in MODIFIERS:
            for key in KEYS:
                # A key may hold or clear the sale and delete cart widgets; that is expected.
                if not isValid(widget) or not widget.isVisible() or not widget.isEnabled():
                    break
                QApplication.sendEvent(widget, QKeyEvent(QEvent.KeyPress, key, modifier))
                QApplication.sendEvent(widget, QKeyEvent(QEvent.KeyRelease, key, modifier))
            qapp.processEvents()


def _settle(qapp, qtbot):
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=15000)
    qapp.processEvents()


@pytest.mark.parametrize("module,name", SCREENS, ids=[name for _m, name in SCREENS])
def test_every_key_on_every_input_is_harmless(module, name, owner, qtbot, qapp, no_blocking_dialogs):
    import importlib
    screen = getattr(importlib.import_module(module), name)(show_message_box=False)
    qtbot.addWidget(screen)
    screen.resize(1280, 800)
    screen.show()
    _settle(qapp, qtbot)
    if name == "POSScreen":
        # The 2.5.2 crash was in the cart: put a medicine in it so the cart's own keys run.
        screen.txt_search.setText("TestMed")
        screen.on_search_submit()
        qtbot.waitUntil(lambda: screen.cart_table.rowCount() >= 1, timeout=10000)
        screen.cart_table.setFocus()
        screen.cart_table.selectRow(0)
    _press_everything(qapp, screen)
    _settle(qapp, qtbot)


def test_every_key_on_the_sign_in_screen_is_harmless(qapp, seeded_shop, qtbot, no_blocking_dialogs, monkeypatch):
    from ui.screens import login_screen
    monkeypatch.setattr(login_screen.LoginDialog, "_read_overview", staticmethod(lambda: {"role": "standalone"}))
    # Pressing Enter must not sign anyone in during the key sweep.
    monkeypatch.setattr(login_screen.LoginDialog, "handle_login", lambda self: None)
    dialog = login_screen.LoginDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    _settle(qapp, qtbot)
    _press_everything(qapp, dialog)
    _settle(qapp, qtbot)
