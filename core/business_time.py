"""One explicit shop timezone for dates used in financial and expiry decisions."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ShopClockError(ValueError):
    """The configured business clock cannot be used safely."""


def business_timezone():
    name = os.environ.get("PHARMA_KHAATO_TIMEZONE", "Asia/Karachi")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ShopClockError(
            "Invalid shop timezone. Set PHARMA_KHAATO_TIMEZONE to a valid timezone "
            "such as Asia/Karachi, then restart Pharma Khaato. "
            "Database access and interrupted-restore recovery wait until the timezone is corrected."
        ) from exc


def business_now():
    return datetime.now(business_timezone())


def business_timestamp():
    """Shop time as audit, cash and receipt records store it: "YYYY-MM-DD HH:MM:SS"."""
    return business_now().strftime("%Y-%m-%d %H:%M:%S")


def business_date():
    return business_now().date()


def _utc_offset_label(moment):
    minutes = int(moment.utcoffset().total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours:02d}:{rest:02d}"


def clock_zone_warning(local_now=None):
    """Explain a PC clock set to another time zone than the shop, else ''.

    Sales, reports and expiry checks follow shop time. Staff reading the PC's
    own clock would otherwise see dates that disagree with their reports.
    ``local_now`` is an aware time in the PC's zone (tests pass one).
    """
    local = local_now or datetime.now().astimezone()
    shop = local.astimezone(business_timezone())
    if local.utcoffset() == shop.utcoffset():
        return ""
    return (f"This computer's clock uses {_utc_offset_label(local)}, but the shop uses "
            f"{business_timezone().key} ({_utc_offset_label(shop)}). Pharma Khaato dates sales, "
            "reports and expiry checks in shop time. Set this computer to the shop's time zone to avoid confusion.")
