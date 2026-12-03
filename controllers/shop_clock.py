"""Shop business clock for views, which never import core services directly.

Sales, reports and expiry decisions use the shop's time zone, not the PC's
own clock, so every date a screen shows or pre-fills must come from here.
"""


def shop_today():
    from core.business_time import business_date
    return business_date()


def shop_now():
    from core.business_time import business_now
    return business_now()


def clock_zone_warning():
    from core.business_time import clock_zone_warning as warning
    try:
        return warning()
    except Exception:
        return ""
