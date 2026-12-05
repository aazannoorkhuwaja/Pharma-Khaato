"""Facts printed on shelf/pack labels, and the shop's own barcode for products without one.

Reading label data never changes anything. ``assign_internal_barcode`` is the
only write: it fills an empty ``Products.barcode`` with ``PK`` + the product id
and records who did it in ``Audit_Log``.
"""
from decimal import Decimal, ROUND_HALF_UP

from core.business_time import business_timestamp
from core.db_engine import get_db
from core.unit_service import code_matches


def _price_text(value) -> str:
    amount = Decimal(str(value if value is not None else 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"Rs. {amount:,.2f}"


def _month_year(expiry) -> str:
    text = str(expiry or "").strip()
    if len(text) >= 7 and text[4] == "-" and text[:4].isdigit() and text[5:7].isdigit():
        return f"{text[5:7]}/{text[:4]}"
    return ""


def label_data(product_id: int, batch_id: int | None = None) -> dict:
    """Name, price, barcode and expiry for one product's label.

    With a batch, its sale price (when set) and expiry month are used; without
    one, the product's price is used and no expiry is printed.
    """
    with get_db() as (_conn, cur):
        cur.execute("SELECT product_name, price, barcode FROM Products WHERE id=%s", (product_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError("The selected product was not found.")
        name, price, barcode = row
        expiry = ""
        if batch_id is not None:
            cur.execute("SELECT expiry_date, sale_price FROM Batch WHERE id=%s AND product_id=%s",
                        (batch_id, product_id))
            batch = cur.fetchone()
            if not batch:
                raise ValueError("The selected stock batch was not found for this product.")
            expiry = _month_year(batch[0])
            if batch[1] is not None:
                price = batch[1]
    return {
        "name": str(name or ""),
        "price": _price_text(price),
        "barcode": str(barcode or "").strip() or None,
        "expiry": expiry,
    }


def assign_internal_barcode(product_id: int, actor_id: int) -> str:
    """Give a product without a barcode the shop code ``PK{id:08d}``.

    Raises ``ValueError`` when the product already has a barcode, when the code
    already belongs to another product, or when the actor may not manage stock.
    """
    from core.inventory_service import clear_inventory_cache
    from core.permission_service import ensure_permission

    ensure_permission(actor_id, "inventory.manage")
    product_id = int(product_id)
    code = f"PK{product_id:08d}"
    with get_db(immediate=True) as (_conn, cur):
        cur.execute("SELECT product_name, barcode FROM Products WHERE id=%s", (product_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError("The selected product was not found.")
        if str(row[1] or "").strip():
            raise ValueError("This product already has a barcode.")
        if any(owner != product_id for owner, _unit in code_matches(cur, code)):
            raise ValueError(f"Barcode {code} already belongs to another product. "
                             "Enter this product's barcode in Edit Product instead.")
        cur.execute("UPDATE Products SET barcode=%s WHERE id=%s AND (barcode IS NULL OR TRIM(barcode)='')",
                    (code, product_id))
        if cur.rowcount != 1:
            raise ValueError("This product already has a barcode.")
        cur.execute("INSERT INTO Audit_Log(timestamp,user_id,action,details) VALUES (%s,%s,%s,%s)",
                    (business_timestamp(), str(actor_id), "BARCODE_ASSIGNED",
                     f"Product {product_id}: {row[0]}; barcode {code}"))
    clear_inventory_cache()
    return code
