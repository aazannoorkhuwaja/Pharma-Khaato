"""Export any report to an Excel-ready CSV."""

import csv


def test_export_starts_with_bom_and_keeps_urdu(tmp_path):
    from core.report_export import write_csv
    path = tmp_path / "report.csv"
    returned = write_csv(str(path), [("Low Stock", ["Product", "In Stock"], [["پیناڈول", 3]])])
    assert returned == str(path)
    data = path.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    assert "پیناڈول" in text
    rows = list(csv.reader(text.splitlines()))
    assert rows == [["Low Stock"], ["Product", "In Stock"], ["پیناڈول", "3"], []]


def test_formula_cells_are_escaped(tmp_path):
    from core.report_export import write_csv
    path = tmp_path / "report.csv"
    write_csv(str(path), [("=HYPERLINK(1)", ["@head"], [["=1+1"], ["+92"], ["-cmd"], [-15.5]])])
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    cells = [cell for row in rows for cell in row]
    assert not any(cell.lstrip().startswith(("=", "+", "@")) for cell in cells)
    assert "'=1+1" in cells
    # Numbers keep their numeric meaning so Excel can add them up.
    assert "-15.5" in cells


def test_export_screen_writes_current_tab(owner, qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QFileDialog
    from ui.screens.reports_screen import ReportsScreen
    target = tmp_path / "expiry.csv"
    offered = {}

    def fake_dialog(_parent, _title, default_name, _filter):
        offered["name"] = default_name
        return str(target), "CSV Files (*.csv)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_dialog)
    screen = ReportsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    screen.tabs.setCurrentIndex(1)
    qtbot.waitUntil(lambda: 1 in screen._loaded_tabs, timeout=10000)
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
    screen.export_csv()
    qtbot.waitUntil(target.exists, timeout=10000)
    qtbot.waitUntil(lambda: screen.btn_export.isEnabled(), timeout=10000)
    text = target.read_text(encoding="utf-8-sig")
    assert "Expiry Alerts" in text
    assert "Overview" in text and "Customer Dues Outstanding" in text
    assert "Low Stock" not in text
    assert offered["name"].startswith("PharmaKhaato_Expiry_Alerts_")
    assert screen.btn_export.text() == "Export Report"


def test_export_profit_tab(owner, qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QFileDialog
    from ui.screens.reports_screen import ReportsScreen
    target = tmp_path / "profit.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    screen = ReportsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    screen.tabs.setCurrentWidget(screen.profit_tab)
    qtbot.waitUntil(lambda: screen._profit_report is not None, timeout=10000)
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
    screen.export_csv()
    qtbot.waitUntil(lambda: screen.btn_export.isEnabled() and target.exists(), timeout=10000)
    text = target.read_text(encoding="utf-8-sig")
    assert "Profit" in text and "Cost of Goods" in text and "Units Sold" in text
