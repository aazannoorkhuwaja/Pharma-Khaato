"""Platform-neutral startup/runtime health diagnostics."""

import os
import shutil
import time
from typing import Any

from core.path_manager import PathManager
from core.db_engine import get_conn
from core.logger import get_logger

logger = get_logger("PharmaKhaatoHealth")

# The first issue is shown in the cashier's status bar. Raw exception text and
# folder paths go to the log for support, never on screen.
_FOLDER_ISSUE = "A data folder cannot be saved to. Open Settings → System & Recovery."


class SystemHealthService:
    @staticmethod
    def run_diagnostics() -> dict[str, Any]:
        results = {
            "db_connected": False,
            "db_path": PathManager.get_db_path(),
            "receipts_dir": PathManager.get_receipts_dir(),
            "backups_dir": PathManager.get_backups_dir(),
            "logs_dir": PathManager.get_logs_dir(),
            "wal_enabled": False,
            "db_integrity_ok": False,
            "free_space_mb": 0,
            "writable_directories": False,
            "issues": [],
        }

        dirs_to_check = [
            results["receipts_dir"],
            results["backups_dir"],
            results["logs_dir"],
        ]
        all_writable = True
        for directory in dirs_to_check:
            try:
                os.makedirs(directory, exist_ok=True)
                if not os.access(directory, os.W_OK):
                    all_writable = False
                    logger.warning("Data folder is not writable: %s", directory)
            except OSError as exc:
                all_writable = False
                logger.warning("Data folder could not be prepared (%s): %s", directory, exc)
        if not all_writable:
            results["issues"].append(_FOLDER_ISSUE)
        results["writable_directories"] = all_writable

        conn = None
        try:
            conn = get_conn()
            results["db_connected"] = True
            if conn.is_sqlite:
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode;")
                row = cur.fetchone()
                results["wal_enabled"] = bool(row and str(row[0]).lower() == "wal")
                if not results["wal_enabled"]:
                    results["issues"].append("Shop records are not in safe-save mode. Restart Pharma Khaato; if this stays, contact support.")

                cur.execute("PRAGMA quick_check;")
                check = cur.fetchone()
                results["db_integrity_ok"] = bool(check and str(check[0]).lower() == "ok")
                if not results["db_integrity_ok"]:
                    results["issues"].append("Shop records failed their safety check. Open Settings → System & Recovery.")
            else:
                results["wal_enabled"] = True
                results["db_integrity_ok"] = True
        except Exception as exc:
            logger.error("System check could not read the shop records: %s", exc)
            results["issues"].append("Shop records could not be opened. Open Settings → System & Recovery.")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        # shutil.disk_usage is supported on both Windows and POSIX. The old
        # statvfs-only implementation silently skipped low-space protection on
        # Windows, even though backups can fail there for the same reason.
        try:
            base_dir = PathManager.get_base_data_dir()
            os.makedirs(base_dir, exist_ok=True)
            free_bytes = shutil.disk_usage(base_dir).free
            results["free_space_mb"] = int(free_bytes / (1024 * 1024))
            if results["free_space_mb"] < 200:
                results["issues"].append(
                    "Less than 200 MB free space is available for data and backups"
                )
        except OSError as exc:
            logger.warning("Free disk space could not be checked: %s", exc)
            results["issues"].append("Free disk space could not be checked. Open Settings → System & Recovery.")

        try:
            snapshots = [os.path.getmtime(os.path.join(results["backups_dir"], name))
                         for name in os.listdir(results["backups_dir"])
                         if name.endswith(".sqlite")]
            age = (time.time() - max(snapshots)) / 3600 if snapshots else None
            results["backup_age_hours"] = age
            if age is not None and age > 24:
                results["issues"].append("No backup has been saved in the last 24 hours. Open Settings → System & Recovery.")
        except OSError:
            results["issues"].append("The backup folder could not be checked.")

        from core.backup_service import backup_destination_status
        status, message = backup_destination_status()
        results["backup_destination_status"] = status
        results["backup_destination_message"] = message
        if status != "different_volume":
            results["issues"].append(message)

        return results
