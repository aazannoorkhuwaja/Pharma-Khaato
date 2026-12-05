"""
Shared pytest fixtures for Pharma-Khaato core test suite.
Each test gets an isolated temp database via PHARMA_KHAATO_DATA_DIR.
"""

import atexit
import os
import shutil
import sys
import tempfile

# Loggers open app.log when their module is first imported, before any fixture
# runs. Point the data folder at a throwaway directory first so a test run can
# never write into the real shop's logs.
_TEST_ROOT = tempfile.mkdtemp(prefix="pk-tests-")
atexit.register(shutil.rmtree, _TEST_ROOT, ignore_errors=True)
os.environ["PHARMA_KHAATO_TEST_LOG_ROOT"] = os.environ.get("PHARMA_KHAATO_DATA_DIR") or _TEST_ROOT
os.environ.setdefault("PHARMA_KHAATO_DATA_DIR", _TEST_ROOT)

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """Isolated database per test: migrations run against a temp dir."""
    data_dir = tmp_path / "pk_data"
    monkeypatch.setenv("PHARMA_KHAATO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    # PathManager caches the resolved dir — reset it per test.
    from core.path_manager import PathManager
    PathManager._BASE_DATA_DIR = None

    import importlib
    from core import db_engine
    db_engine.reset_thread_connections()
    yield db_engine
    db_engine.reset_thread_connections()
    PathManager._BASE_DATA_DIR = None


@pytest.fixture()
def seeded_shop(fresh_db):
    """Minimal supplier/product/batch/admin ready to transact."""
    from core import auth_service, db_engine
    conn = db_engine.get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO Supplier (supplier_name, supplier_company_name, Email_address, phone_number) "
        "VALUES ('Sup', 'Co', 's@s.com', '0300')"
    )
    cur.execute(
        "INSERT INTO Products (product_name, company_name, category, barcode, stock_quantity, price) "
        "VALUES ('TestMed', 'Co', 'Cat', 'BC1', 100, 15.0)"
    )
    cur.execute(
        "INSERT INTO Batch (product_id, number_of_product, quantity, expiry_date, manufacture_Date, supplier_id) "
        "VALUES (1, 'B1', 100, '2099-12-31', '2026-01-01', 1)"
    )
    auth_service.register_initial_admin("admin", "secret123", "Test", "Admin")
    conn.commit()
    return db_engine


@pytest.fixture()
def admin_emp_id(seeded_shop):
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT Employee_id FROM Employee WHERE username='admin'")
    return cur.fetchone()[0]


@pytest.fixture()
def cashier_emp_id(seeded_shop, admin_emp_id):
    """A cashier account: discounts above the limit need a manager's approval."""
    from core import auth_service
    ok, message = auth_service.create_employee("cashier1", "cashpass123", "Sara", "Khan", "Cashier", actor_id=admin_emp_id)
    assert ok, message
    cur = seeded_shop.get_conn().cursor()
    cur.execute("SELECT Employee_id FROM Employee WHERE username='cashier1'")
    return cur.fetchone()[0]


@pytest.fixture()
def cash_shift(seeded_shop, admin_emp_id):
    """An explicitly opened local counter for tests accepting physical cash."""
    from core.cash_session_service import open_session
    ok, session_id = open_session(admin_emp_id, 0)
    assert ok, session_id
    return session_id


def _load_windows_ui_fonts():
    """Give offscreen Qt on Windows the fonts a Windows desktop has.

    Qt's offscreen platform on Windows looks for fonts only in its own fonts
    folder, which PySide6 does not ship. With no fonts every character is a
    square box as wide as the text is tall ("Rs. 1000000.00" measured 182 px,
    14 characters of 13 px), so layout tests measured placeholder boxes
    instead of Segoe UI.
    """
    from PySide6.QtGui import QFontDatabase
    if sys.platform != 'win32' or QFontDatabase.families():
        return
    import glob
    folder = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
    for pattern in ('segoeui*.ttf', 'segui*.ttf'):
        for path in sorted(glob.glob(os.path.join(folder, pattern))):
            QFontDatabase.addApplicationFont(path)


@pytest.fixture
def styled(qapp):
    """The real theme manager, the app's Fusion style and real fonts; resets
    theme, text size, stylesheet and style afterwards.

    The app sets Fusion on every platform (ui/app/application.py), so layout
    tests measure Fusion controls too, whatever the platform's default style.
    """
    from ui.theme.theme_manager import ThemeManager
    _load_windows_ui_fonts()
    previous_style = qapp.style().name()
    qapp.setStyle('Fusion')
    yield ThemeManager
    ThemeManager.set_font_scale(1, save=False)
    ThemeManager.set_theme('light', save=False)
    qapp.setStyleSheet('')
    qapp.setStyle(previous_style)


@pytest.fixture
def owner(qapp, seeded_shop, admin_emp_id, qtbot):
    """The shop owner signed in on screen; waits for screen work before signing out."""
    from PySide6.QtCore import QThreadPool
    from ui.app.state.session_state import SessionState
    state = SessionState.get_instance()
    state.set_user({'id': admin_emp_id, 'username': 'admin', 'occupation': 'Admin'})
    yield state
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
    qapp.processEvents()
    state.clear_user()
