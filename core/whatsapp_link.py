"""Build a WhatsApp link for a saved receipt.

The link is opened by the cashier's click in the shop's own WhatsApp; nothing
is sent from here, and no paid provider is involved. Only data is read.
"""
import re
from urllib.parse import quote

ASK_FOR_MOBILE = "Enter the customer's mobile number."
_MAX_TEXT = 3500


def normalise_pk_mobile(text):
    """Return a Pakistani mobile as ``92`` + 10 digits starting with 3, or None.

    Accepts ``03XXXXXXXXX``, ``3XXXXXXXXX`` and ``+92``/``92``/``0092`` forms,
    with spaces, dashes, dots or brackets. Landlines and short numbers are None.
    """
    value = re.sub(r"[\s\-().]", "", str(text or ""))
    if value.startswith("+"):
        value = value[1:]
    if not value.isdigit():
        return None
    for prefix in ("0092", "92", "0"):
        if value.startswith(prefix) and len(value) == len(prefix) + 10:
            value = value[len(prefix):]
            break
    if len(value) == 10 and value.startswith("3"):
        return "92" + value
    return None


def _customer_phone(purchase_id):
    from core.db_engine import get_db
    with get_db() as (_conn, cur):
        cur.execute("SELECT c.phone FROM Purchase p JOIN Customers c ON c.id_card_number=p.customer_id "
                    "WHERE p.id=%s", (int(purchase_id),))
        row = cur.fetchone()
    return row[0] if row else None


def _fit(text, purchase_id):
    if len(text) <= _MAX_TEXT:
        return text
    tail = f"…\nReceipt #{purchase_id}"
    return text[:_MAX_TEXT - len(tail)].rstrip() + tail


def receipt_link(purchase_id, phone=None):
    """Return ``{"url", "phone", "reason"}`` for sending a saved receipt.

    ``phone`` typed by the cashier wins; otherwise the sale's customer phone is
    used. Without a usable mobile, ``url`` is None and ``reason`` asks for one.
    """
    from core import receipt_service
    purchase_id = int(purchase_id)
    number = normalise_pk_mobile(phone if phone not in (None, "") else _customer_phone(purchase_id))
    if number is None:
        return {"url": None, "phone": None, "reason": ASK_FOR_MOBILE}
    text = _fit(str(receipt_service.receipt_for_sale(purchase_id)["receipt_text"]), purchase_id)
    return {"url": f"https://wa.me/{number}?text={quote(text, safe='')}", "phone": number,
            "reason": "Check the message in WhatsApp, then press send."}
