"""Every Qt enum/attribute the app names must exist in the installed PySide6.

2.5.2 shipped ``Qt.Key_Hyphen``, which PySide6 does not have; the cart crashed
the first time that key path ran. This scans the sources instead of waiting
for a user to reach the line.
"""
import ast
from pathlib import Path

from PySide6 import QtCore, QtGui, QtPrintSupport, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
MODULES = (QtCore, QtGui, QtWidgets, QtPrintSupport)


def _broken(chain):
    base = next((getattr(m, chain[0]) for m in MODULES if hasattr(m, chain[0])), None)
    if base is None:
        return False  # not a Qt class (e.g. a local name starting with Q)
    for part in chain[1:]:
        if not hasattr(base, part):
            return True
        base = getattr(base, part)
    return False


def _qt_chains(source):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            chain, value = [], node
            while isinstance(value, ast.Attribute):
                chain.insert(0, value.attr)
                value = value.value
            if isinstance(value, ast.Name) and value.id.startswith("Q"):
                yield node.lineno, [value.id, *chain]


def test_every_qt_name_in_the_app_exists():
    missing = []
    for folder in ("ui", "core", "controllers", "models"):
        for path in (ROOT / folder).rglob("*.py"):
            for line, chain in _qt_chains(path.read_text(encoding="utf-8")):
                if _broken(chain):
                    missing.append(f"{path.relative_to(ROOT)}:{line} {'.'.join(chain)}")
    assert not missing, missing


def test_scanner_catches_the_2_5_2_cart_key():
    source = "from PySide6.QtCore import Qt\nkey = Qt.Key_Hyphen\n"
    assert any(_broken(chain) for _line, chain in _qt_chains(source))
