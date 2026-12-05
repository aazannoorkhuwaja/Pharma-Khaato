"""Profit for a date range: sales revenue minus the cost of the batches sold.

Read-only. Money comes from the exact ``_minor`` columns:

* ``Sales_details.line_subtotal_minor`` and ``Purchase.discount_amount_minor``: 1/100 rupee.
* ``Return_Items.subtotal_minor``: 1/100000000 rupee (migration 027; merchandise value before
  the bill discount).
* ``Batch.cost_price_minor``: 1/10000 rupee per smallest unit.

``Sales_details.Quantity`` and ``Return_Items.quantity`` are already smallest units, so a
strip or box sale costs ``Quantity x cost per unit``; ``display_quantity`` is never used.

The bill discount is shared across a sale's lines in proportion to their subtotals. Tax is
excluded. A return counts on its own return date and gives back the discounted revenue and
the cost of the returned units. Lines from a batch with no cost entered are kept out of
revenue, cost and profit and reported separately.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from core.db_engine import get_db

_PAISA = Decimal("100")
_RETURN_SCALE = Decimal("100000000")
_COST_SCALE = Decimal("10000")
_CENTS = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENTS, rounding=ROUND_HALF_UP) + Decimal("0.00")


def _net_of_discount(subtotal: Decimal, discount_minor, bill_subtotal_minor) -> Decimal:
    """Rupees left of a line after its share of the bill discount (both in rupees)."""
    bill = Decimal(int(bill_subtotal_minor or 0)) / _PAISA
    discount = Decimal(int(discount_minor or 0)) / _PAISA
    if bill > 0 and discount:
        subtotal -= discount * subtotal / bill
    return subtotal


def _has_cost(cost_minor) -> bool:
    return cost_minor is not None and int(cost_minor) > 0


# One row per sale line in range, with its bill's discount and subtotal for sharing.
# Bill subtotals are summed only for the bills in range, never the whole sales history.
_SALES_SQL = (
    "WITH bill AS ("
    "  SELECT sd.purchase_id, SUM(sd.line_subtotal_minor) AS subtotal_minor "
    "  FROM Receipt r JOIN Sales_details sd ON sd.purchase_id = r.purchase_id "
    "  WHERE r.printing_date BETWEEN %s AND %s GROUP BY sd.purchase_id) "
    "SELECT pr.product_name, sd.Quantity, sd.line_subtotal_minor, b.cost_price_minor, "
    "p.discount_amount_minor, bill.subtotal_minor "
    "FROM bill "
    "JOIN Purchase p ON p.id = bill.purchase_id "
    "JOIN Sales_details sd ON sd.purchase_id = bill.purchase_id "
    "JOIN Batch b ON b.id = sd.batch_id "
    "JOIN Products pr ON pr.id = b.product_id"
)

# One row per returned line whose return date is in range, priced with the original bill's discount.
_RETURNS_SQL = (
    "WITH returned AS ("
    "  SELECT id, purchase_id FROM Customer_Returns WHERE return_date BETWEEN %s AND %s), "
    "bill AS ("
    "  SELECT sd.purchase_id, SUM(sd.line_subtotal_minor) AS subtotal_minor FROM Sales_details sd "
    "  WHERE sd.purchase_id IN (SELECT purchase_id FROM returned) GROUP BY sd.purchase_id) "
    "SELECT pr.product_name, ri.quantity, ri.subtotal_minor, b.cost_price_minor, "
    "p.discount_amount_minor, bill.subtotal_minor "
    "FROM returned cr "
    "JOIN Return_Items ri ON ri.return_id = cr.id "
    "JOIN Batch b ON b.id = ri.batch_id "
    "JOIN Products pr ON pr.id = b.product_id "
    "LEFT JOIN Purchase p ON p.id = cr.purchase_id "
    "LEFT JOIN bill ON bill.purchase_id = cr.purchase_id"
)


def _sales_params(start_date, end_date):
    return (start_date, end_date)


def _returns_params(start_date, end_date):
    return (start_date, end_date)


def get_profit_report(start_date: str, end_date: str) -> dict:
    """Profit for sales printed and returns recorded between the two dates, inclusive."""
    if str(end_date) < str(start_date):
        start_date, end_date = end_date, start_date
    with get_db() as (_conn, cur):
        cur.execute(_SALES_SQL, _sales_params(start_date, end_date))
        sold = cur.fetchall()
        cur.execute(_RETURNS_SQL, _returns_params(start_date, end_date))
        returned = cur.fetchall()

    products: dict[str, dict] = {}
    uncosted_revenue = Decimal("0")
    uncosted: set[str] = set()
    for sign, scale, lines in ((1, _PAISA, sold), (-1, _RETURN_SCALE, returned)):
        for name, quantity, subtotal_minor, cost_minor, discount_minor, bill_minor in lines:
            name = str(name or "")
            quantity = int(quantity or 0)
            subtotal = Decimal(int(subtotal_minor or 0)) / scale
            revenue = _net_of_discount(subtotal, discount_minor, bill_minor) * sign
            if not _has_cost(cost_minor):
                uncosted_revenue += revenue
                uncosted.add(name)
                continue
            cost = Decimal(int(cost_minor)) * quantity / _COST_SCALE * sign
            row = products.setdefault(name, {"quantity": 0, "revenue": Decimal("0"), "cost": Decimal("0")})
            row["quantity"] += quantity * sign
            row["revenue"] += revenue
            row["cost"] += cost

    total_revenue = sum((row["revenue"] for row in products.values()), Decimal("0"))
    total_cost = sum((row["cost"] for row in products.values()), Decimal("0"))
    revenue = _money(total_revenue)
    cost = _money(total_cost)
    profit = _money(total_revenue - total_cost)
    margin = None if revenue == 0 else _money(profit * 100 / revenue)

    rows = [
        {
            "product_name": name,
            "quantity": values["quantity"],
            "revenue": _money(values["revenue"]),
            "cost": _money(values["cost"]),
            "profit": _money(values["revenue"] - values["cost"]),
        }
        for name, values in products.items()
    ]
    rows.sort(key=lambda row: (-row["profit"], row["product_name"].lower()))
    return {
        "start_date": start_date,
        "end_date": end_date,
        "revenue": revenue,
        "cost": cost,
        "profit": profit,
        "margin_percent": margin,
        "uncosted_revenue": _money(uncosted_revenue),
        "uncosted_products": sorted(uncosted, key=str.lower),
        "rows": rows,
    }
