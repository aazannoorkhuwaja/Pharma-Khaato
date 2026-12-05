"""What the sign-in screen shows about this shop before anyone signs in.

Read-only and best effort: any part that cannot be read is left out, and the
sign-in screen still works. Runs in a worker thread, never on the UI thread.
A shop-network counter does not read its own local database here; the shop's
records live on the main shop computer.
"""

from datetime import datetime
from urllib.parse import urlparse

from core.business_time import business_now
from core.logger import get_logger

logger = get_logger("PharmaKhaatoSignIn")
# Values a new database is seeded with before the owner names the shop.
_PLACEHOLDER_NAMES = {"pharma-khaato pos", "not_configured"}


def _friendly_time(moment, now):
    clock = moment.strftime("%I:%M %p").lstrip("0")
    if moment.date() == now.date():
        return f"today at {clock}"
    if (now.date() - moment.date()).days == 1:
        return f"yesterday at {clock}"
    return f"{moment.day} {moment.strftime('%b')} at {clock}"


def _shop_details(overview):
    from config import PharmacySettings
    from core.settings_service import SettingsService

    values = SettingsService.get_many(["pharmacy_name", "address"], {"pharmacy_name": "", "address": ""})
    name = values.get("pharmacy_name", "").strip()
    if name and name != PharmacySettings.NAME and name.lower() not in _PLACEHOLDER_NAMES:
        overview["shop_name"] = name
    address = values.get("address", "").strip()
    if address and address != PharmacySettings.ADDRESS and address.upper() != "NOT_CONFIGURED":
        overview["address"] = address


def _last_backup(overview, now):
    from core.backup_service import list_backups

    backups = list_backups()
    if backups:
        moment = datetime.fromtimestamp(backups[0]["modified_ts"], now.tzinfo)
        overview["last_backup"] = _friendly_time(moment, now)
        overview["backup_age_hours"] = max(0.0, (now - moment).total_seconds() / 3600)


def _open_shifts(overview, now):
    from core.db_engine import get_db
    from core.lan_config import is_main_counter_name

    with get_db() as (_conn, cur):
        cur.execute(
            "SELECT s.opened_at, s.terminal_id, e.first_name, e.last_name "
            "FROM Cash_Register_Session s JOIN Employee e ON e.Employee_id = s.employee_id "
            "WHERE s.status = 'OPEN' ORDER BY s.opened_at"
        )
        rows = cur.fetchall()
    shifts = []
    for opened_at, terminal_id, first_name, last_name in rows:
        try:
            opened = datetime.strptime(str(opened_at)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=now.tzinfo)
            since = _friendly_time(opened, now)
        except ValueError:
            since = ""
        counter = "Main computer" if is_main_counter_name(terminal_id) else str(terminal_id or "")
        name = " ".join(part for part in (first_name, last_name) if part).strip() or "A staff member"
        shifts.append({"name": name, "since": since, "counter": counter})
    overview["open_shifts"] = shifts


def sign_in_overview():
    overview = {"role": "standalone", "shop_name": "", "address": "", "open_shifts": [],
                "last_backup": "", "backup_age_hours": None}
    try:
        import json
        from core.lan_config import configuration_path, load_counter_config

        counter = load_counter_config()
        if counter:
            overview["role"] = "counter"
            overview["counter_name"] = str(counter.get("terminal_id", ""))
            overview["main_computer"] = urlparse(str(counter.get("server_url", ""))).hostname or ""
            return overview
        path = configuration_path()
        if path.exists() and json.loads(path.read_text(encoding="utf-8")).get("mode") == "host":
            overview["role"] = "main"
    except Exception as exc:  # A broken network setting must not block sign-in.
        logger.warning("Shop network setting could not be read for sign-in: %s", exc)

    try:
        now = business_now()
    except Exception as exc:  # e.g. an invalid shop timezone; sign-in shows its own warning
        logger.warning("Shop clock unavailable for the sign-in overview: %s", exc)
        return overview
    for part in (lambda: _shop_details(overview), lambda: _last_backup(overview, now),
                 lambda: _open_shifts(overview, now)):
        try:
            part()
        except Exception as exc:
            logger.warning("Part of the sign-in overview could not be read: %s", exc)
    return overview
