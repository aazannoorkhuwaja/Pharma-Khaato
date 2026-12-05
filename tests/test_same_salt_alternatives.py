"""Same-salt alternatives on New Sale when the asked medicine has no stock.

The cashier is shown in-stock medicines with the same formula and strength.
Nothing is substituted or added to the cart without the cashier choosing it.
"""
import pytest


def _product(cur, name, formula, strength, stock=0, expiry="2099-12-31", status="SELLABLE", barcode=None):
    cur.execute("INSERT INTO Products(product_name,company_name,category,price,stock_quantity,is_active,"
                "formula,strength,barcode) VALUES(%s,'Co','Tablet',10,%s,1,%s,%s,%s)",
                (name, stock, formula, strength, barcode))
    product_id = cur.lastrowid
    if stock:
        cur.execute("INSERT INTO Batch(number_of_product,expiry_date,product_id,supplier_id,quantity,"
                    "manufacture_Date,stock_status) VALUES('L',%s,%s,1,%s,'2026-01-01',%s)",
                    (expiry, product_id, stock, status))
    return product_id


@pytest.fixture
def salts(seeded_shop):
    from core.db_engine import get_db
    with get_db(immediate=True) as (_conn, cur):
        _product(cur, "Panadol", "paracetamol", "500mg", barcode="8960000000017")
        _product(cur, "Calpol", "Paracetamol ", "500 mg", stock=20)
        _product(cur, "Calpol 250", "paracetamol", "250mg", stock=20)
        _product(cur, "Brufen", "ibuprofen", "400mg", stock=20)
    return seeded_shop


def test_alternative_has_same_formula_and_strength(salts):
    from core.product_search_service import same_salt_alternatives
    names = [row[1] for row in same_salt_alternatives("Panadol")]
    assert names == ["Calpol"]
    # The same choice is offered when the out-of-stock medicine is scanned.
    assert [row[1] for row in same_salt_alternatives("8960000000017")] == ["Calpol"]


def test_alternative_rows_match_search_shape(salts):
    from core.product_search_service import same_salt_alternatives, search_sellable_products
    alternative = same_salt_alternatives("Panadol")[0]
    sellable = search_sellable_products("Calpol")[0]
    assert len(alternative) == len(sellable) == 7
    assert alternative[6].keys() == sellable[6].keys()
    assert alternative[3] == sellable[3]  # the earliest-expiry sellable batch


@pytest.mark.parametrize("formula", ["N/A", "", "-", " n/a ", "None", "NA"])
def test_unknown_formula_offers_nothing(seeded_shop, formula):
    from core.db_engine import get_db
    from core.product_search_service import same_salt_alternatives
    with get_db(immediate=True) as (_conn, cur):
        _product(cur, "Mystery", formula, "500mg")
        _product(cur, "Other A", formula, "500mg", stock=5)
        _product(cur, "Other B", "N/A", "500mg", stock=5)
    assert same_salt_alternatives("Mystery") == []


def test_unknown_strength_offers_nothing(seeded_shop):
    from core.db_engine import get_db
    from core.product_search_service import same_salt_alternatives
    with get_db(immediate=True) as (_conn, cur):
        _product(cur, "Panadol", "paracetamol", "N/A")
        _product(cur, "Calpol", "paracetamol", "N/A", stock=5)
    assert same_salt_alternatives("Panadol") == []


def test_expired_or_blocked_alternative_not_offered(seeded_shop):
    from core.db_engine import get_db
    from core.product_search_service import same_salt_alternatives
    with get_db(immediate=True) as (_conn, cur):
        _product(cur, "Panadol", "paracetamol", "500mg")
        _product(cur, "Old Calpol", "paracetamol", "500mg", stock=5, expiry="2001-01-01")
        _product(cur, "Held Calpol", "paracetamol", "500mg", stock=5, status="QUARANTINED")
        inactive = _product(cur, "Gone Calpol", "paracetamol", "500mg", stock=5)
        cur.execute("UPDATE Products SET is_active=0 WHERE id=%s", (inactive,))
    assert same_salt_alternatives("Panadol") == []


def test_in_stock_medicine_is_not_its_own_alternative(salts):
    from core.product_search_service import same_salt_alternatives
    # Calpol has stock, so nothing is out of stock for this search.
    assert same_salt_alternatives("Calpol") == []
    assert same_salt_alternatives("") == []


def test_alternatives_are_bounded(seeded_shop):
    from core.db_engine import get_db
    from core.product_search_service import same_salt_alternatives
    with get_db(immediate=True) as (_conn, cur):
        _product(cur, "Panadol", "paracetamol", "500mg")
        for i in range(12):
            _product(cur, f"Brand {i:02d}", "paracetamol", "500mg", stock=5)
    assert len(same_salt_alternatives("Panadol")) == 8
    assert len(same_salt_alternatives("Panadol", limit=3)) == 3


def test_search_writes_nothing(salts):
    from core.product_search_service import same_salt_alternatives
    conn = salts.get_conn()
    before = conn.raw_conn.total_changes
    same_salt_alternatives("Panadol")
    assert conn.raw_conn.total_changes == before


class _ImmediateTasks:
    def __init__(self, *_args):
        pass

    def invalidate(self, _key):
        pass

    def run(self, fn, complete, failed=None):
        try:
            result = fn()
        except Exception as error:  # pragma: no cover - surfaced through failed()
            if failed is None:
                raise
            failed(str(error))
        else:
            complete(result)

    def run_latest(self, _key, fn, complete, failed=None):
        self.run(fn, complete, failed)


@pytest.fixture
def sale_screen(salts, monkeypatch, qapp):
    from ui.app.state.session_state import SessionState
    from ui.screens import pos_screen
    SessionState._instance = None
    SessionState.get_instance().set_user({"id": 1, "username": "admin", "occupation": "Admin"})
    monkeypatch.setattr(pos_screen, "AsyncTaskRunner", _ImmediateTasks)
    screen = pos_screen.POSScreen(show_message_box=False)
    screen.resize(1366, 768)
    screen.show()
    qapp.processEvents()
    yield screen
    screen.close()
    screen.deleteLater()
    qapp.processEvents()
    SessionState._instance = None


def test_screen_lists_alternatives(sale_screen):
    screen = sale_screen
    screen.txt_search.setText("Panadol")
    screen.perform_live_search()
    assert "No stock. Same salt and strength in stock:" in screen.lbl_search_feedback.text()
    assert screen.search_table.isVisible()
    assert [row[1] for row in screen.search_results_data] == ["Calpol"]
    assert screen.search_catalog_model.rowCount() == 1
    assert not screen.session.active_cart
    screen.add_product_from_search_table(0)
    assert [item["name"] for item in screen.session.active_cart] == ["Calpol"]


def test_screen_keeps_message_without_alternatives(sale_screen):
    screen = sale_screen
    screen.txt_search.setText("Nosuchmedicine")
    screen.perform_live_search()
    assert screen.lbl_search_feedback.text().startswith("Medicine not found")
    assert not screen.search_table.isVisible()


def test_screen_falls_back_when_alternatives_unavailable(sale_screen, monkeypatch):
    """A counter connected to the main shop computer may not offer the lookup yet."""
    from ui.screens import pos_screen

    def refuse(_term):
        raise PermissionError("This action is not available on this counter.")
    monkeypatch.setattr(pos_screen._POS_CONTROLLER, "same_salt_alternatives", refuse)
    screen = sale_screen
    screen.txt_search.setText("Panadol")
    screen.perform_live_search()
    assert screen.lbl_search_feedback.text().startswith("Medicine found, but no stock")
    assert not screen.search_table.isVisible()
