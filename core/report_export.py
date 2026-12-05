"""Excel-ready CSV for any report.

UTF-8 with a byte-order mark so Excel shows Urdu names correctly. Text cells go through
``spreadsheet_text`` so a product or customer name cannot run as a formula; numbers stay
numbers so totals can be added up in the spreadsheet. The file is written next to its
destination and moved into place, so a failed export never leaves half a report behind.
"""

from __future__ import annotations

import csv
import os
from decimal import Decimal

from core.export_safety import spreadsheet_text


def _cell(value):
    if isinstance(value, bool) or value is None:
        return spreadsheet_text(value)
    if isinstance(value, (int, float, Decimal)):
        return value
    return spreadsheet_text(value)


def write_csv(path: str, sections: list[tuple[str, list[str], list[list]]]) -> str:
    """Write each section as a title row, a header row, its rows and a blank row."""
    path = str(path)
    temporary = f"{path}.part"
    try:
        with open(temporary, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            for title, headers, rows in sections:
                writer.writerow([_cell(title)])
                writer.writerow([_cell(header) for header in headers])
                for row in rows:
                    writer.writerow([_cell(value) for value in row])
                writer.writerow([])
        os.replace(temporary, path)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return path
