"""Till name search must match the text index once, not once per batch.

Field test (v2.5.1): with 10,000 products a typed search took 5 s ("pan") to
54 s ("tablet") because SQLite looped over every sellable batch and re-ran the
full-text match inside that loop.
"""


def _seed(cur, count=60):
    cur.execute("INSERT INTO Supplier(supplier_name,supplier_company_name,Email_address,phone_number) "
                "VALUES('F','F','n@x.invalid','0')")
    supplier = cur.lastrowid
    for i in range(count):
        cur.execute("INSERT INTO Products(product_name,company_name,category,price,stock_quantity,is_active) "
                    "VALUES(%s,'F','F',5,100,%s)", (f"Panadol {i:02d} Tablet", 0 if i == 7 else 1))
        product = cur.lastrowid
        for expiry, qty, status in (("2099-01-01", 10, "SELLABLE"), ("2098-01-01", 5, "SELLABLE"),
                                    ("2001-01-01", 9, "SELLABLE"), ("2097-01-01", 0, "SELLABLE"),
                                    ("2096-01-01", 4, "QUARANTINED")):
            cur.execute("INSERT INTO Batch(number_of_product,expiry_date,product_id,supplier_id,quantity,"
                        "manufacture_Date,stock_status) VALUES('F',%s,%s,%s,%s,'2000-01-01',%s)",
                        (expiry, product, supplier, qty, status))


def test_text_search_drives_the_join(seeded_shop):
    from core.db_engine import get_db
    from core.product_search_service import search_sellable_products
    with get_db(immediate=True) as (_conn, cur):
        _seed(cur)
    raw = seeded_shop.get_conn().raw_conn
    statements = []
    raw.set_trace_callback(statements.append)
    try:
        assert search_sellable_products("panadol tablet")
    finally:
        raw.set_trace_callback(None)
    fts = [sql for sql in statements if "MATCH" in sql]
    assert len(fts) == 1
    plan = [row[-1] for row in raw.execute("EXPLAIN QUERY PLAN " + fts[0])]
    assert plan[0].startswith("SCAN f VIRTUAL TABLE"), plan
    assert not any(step.startswith("SCAN") for step in plan[1:]), plan


def test_text_search_results_stay_correct(seeded_shop):
    from core.db_engine import get_db
    from core.product_search_service import search_sellable_products
    with get_db(immediate=True) as (_conn, cur):
        _seed(cur)
    rows = search_sellable_products("panadol 0")
    names = [row[1] for row in rows]
    # Products 00-09 match "0*"; inactive product 07 is excluded.
    assert "Panadol 07 Tablet" not in names
    assert len(rows) == 9 * 2  # only the two in-date, in-stock, sellable batches each
    for name in set(names):
        expiries = [row[5] for row in rows if row[1] == name]
        assert expiries == ["2098-01-01", "2099-01-01"]  # earliest expiry first
    assert len(search_sellable_products("tablet")) == 40  # bounded result count
    assert search_sellable_products("nosuchmedicine") == []
