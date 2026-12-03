"""Responsive day-to-day sales, stock, expiry, and activity reports."""

from datetime import date, timedelta
import csv

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QDateEdit, QFileDialog,
    QMessageBox, QTabWidget,
)
from PySide6.QtCore import QDate

from ui.theme.tokens import ThemeTokens
from ui.widgets.card import Card
from ui.widgets.report_chart import ReportChart
from ui.widgets.screen_header import ScreenHeader
from ui.widgets.toast import ToastType, show_toast
from ui.widgets.table_polish import polish_table
from ui.app.async_tasks import AsyncTaskRunner
from controllers.reports_controller import ReportsController
from controllers.shop_clock import shop_today

_REPORTS_CONTROLLER = ReportsController()


class ReportsScreen(QWidget):
    """Keep report navigation responsive while database work runs in workers."""

    def __init__(self, parent=None, show_message_box: bool = True):
        super().__init__(parent)
        self.show_message_box = show_message_box
        self._tasks = AsyncTaskRunner(self)
        self._loaded_tabs: set[int] = set()
        self._loading_tabs: set[int] = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        header = ScreenHeader(
            "Owner Overview & Reports",
            "Review real sales, collections and stock risks before making decisions."
        )
        self.dt_picker = QDateEdit()
        today = shop_today()
        self.dt_picker.setDate(QDate(today.year, today.month, today.day))
        self.dt_picker.setCalendarPopup(True)
        self.dt_picker.setAccessibleName("Report date")
        self.dt_picker.dateChanged.connect(self._refresh_financials)
        header.add_widget(self.dt_picker)

        self.btn_export = QPushButton("Export Stock Report")
        self.btn_export.setObjectName("primaryButton")
        self.btn_export.clicked.connect(self.export_csv)
        header.add_widget(self.btn_export)
        layout.addWidget(header)

        # Task-first operational links use the existing router and permissions.
        # They never duplicate financial or inventory calculations in widgets.
        shortcuts = QGridLayout()
        shortcuts.setHorizontalSpacing(8)
        shortcuts.setVerticalSpacing(8)
        for column, (label, destination) in enumerate((
            ("Review Stock Alerts", "inventory"),
            ("Customer Dues", "khatoo"),
            ("Shift & Cash", "cash_session"),
            ("System & Backup", "settings"),
        )):
            button = QPushButton(label)
            button.setAccessibleName(label)
            button.setToolTip(f"Open {label}")
            button.clicked.connect(
                lambda _checked=False, key=destination: self._open_workspace(key)
            )
            button.setProperty("compact", True)
            shortcuts.addWidget(button, 0, column)
        layout.addLayout(shortcuts)

        self.kpi_grid = QGridLayout()
        self.kpi_grid.setHorizontalSpacing(12)
        self.kpi_grid.setVerticalSpacing(12)
        self.card_total = self.create_kpi_card("Gross Sales", "Rs. 0.00", ThemeTokens.SUCCESS)
        self.card_refunds = self.create_kpi_card("Returns", "Rs. 0.00", ThemeTokens.WARNING)
        self.card_net = self.create_kpi_card("Net Sales", "Rs. 0.00", ThemeTokens.SUCCESS)
        self.card_tx = self.create_kpi_card("Number of Sales", "0", ThemeTokens.ACCENT)
        self.card_cash = self.create_kpi_card("Cash Sales", "Rs. 0.00", ThemeTokens.INFO)
        self.card_digital = self.create_kpi_card("Card & Wallets", "Rs. 0.00", ThemeTokens.ACCENT)
        self.card_credit = self.create_kpi_card("Customer Credit Sales", "Rs. 0.00", ThemeTokens.WARNING)
        self.card_collections = self.create_kpi_card("Net Credit Collected", "Rs. 0.00", ThemeTokens.SUCCESS)
        self._kpi_cards = [
            self.card_total, self.card_refunds, self.card_net, self.card_tx, self.card_cash,
            self.card_digital, self.card_credit, self.card_collections,
        ]
        self._kpi_columns = 0
        self._reflow_kpis(3)
        layout.addLayout(self.kpi_grid)

        self.chart_panel = QWidget()
        charts = QHBoxLayout(self.chart_panel)
        charts.setContentsMargins(0, 0, 0, 0)
        self.sales_trend = ReportChart("trend")
        self.payment_mix = ReportChart("mix")
        for title, chart in (("Net Sales Trend · Last 7 Days", self.sales_trend),
                             ("Payment Method Distribution", self.payment_mix)):
            card = Card()
            label = QLabel(title)
            label.setObjectName("h2")
            card.addWidget(label)
            card.addWidget(chart)
            charts.addWidget(card, 1)
        layout.addWidget(self.chart_panel, 1)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)

        low_stock_tab = QWidget()
        low_layout = QVBoxLayout(low_stock_tab)
        self.tbl_reorder = QTableWidget(0, 5)
        self.tbl_reorder.setHorizontalHeaderLabels(
            ["Product", "Category", "In Stock", "Alert Level", "Price"]
        )
        self.tbl_reorder.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 5):
            self.tbl_reorder.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        polish_table(self.tbl_reorder)
        self.tbl_reorder.verticalHeader().setVisible(False)
        self.tbl_reorder.setEditTriggers(QTableWidget.NoEditTriggers)
        low_layout.addWidget(self.tbl_reorder)
        self.tabs.addTab(low_stock_tab, "Low Stock")

        expiry_tab = QWidget()
        expiry_layout = QVBoxLayout(expiry_tab)
        self.tbl_expiry = QTableWidget(0, 5)
        self.tbl_expiry.setHorizontalHeaderLabels(
            ["Product", "Qty", "Expiry", "Days Left", "Category"]
        )
        self.tbl_expiry.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 5):
            self.tbl_expiry.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        polish_table(self.tbl_expiry)
        self.tbl_expiry.verticalHeader().setVisible(False)
        self.tbl_expiry.setEditTriggers(QTableWidget.NoEditTriggers)
        expiry_layout.addWidget(self.tbl_expiry)
        self.tabs.addTab(expiry_tab, "Expiry Alerts")

        audit_tab = QWidget()
        audit_layout = QVBoxLayout(audit_tab)
        self.tbl_audit = QTableWidget(0, 3)
        self.tbl_audit.setHorizontalHeaderLabels(["Time", "User", "Activity"])
        self.tbl_audit.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_audit.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_audit.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        polish_table(self.tbl_audit)
        self.tbl_audit.verticalHeader().setVisible(False)
        self.tbl_audit.setEditTriggers(QTableWidget.NoEditTriggers)
        audit_layout.addWidget(self.tbl_audit)
        self.tabs.addTab(audit_tab, "Activity Log")

        self.tabs.currentChanged.connect(self._load_current_tab)
        layout.addWidget(self.tabs, 1)

        # These methods only schedule work; the screen can paint immediately.
        self._refresh_financials()
        self._load_current_tab(self.tabs.currentIndex())

    def _open_workspace(self, key: str):
        window = self.window()
        if not hasattr(window, "get_allowed_screens") or key not in window.get_allowed_screens():
            return
        window.on_nav_clicked(key)
        target = window.router.get_screen(key)
        if key == "inventory" and target is not None and hasattr(target, "tabs"):
            target.tabs.setCurrentIndex(2)  # existing Stock Alerts tab
        elif key == "settings" and target is not None and hasattr(target, "tabs"):
            target.tabs.setCurrentWidget(target.tab_technical)

    def resizeEvent(self, event):
        width = event.size().width()
        columns = 4 if width >= 1000 else (2 if width >= 720 else 1)
        self.chart_panel.setVisible(width >= 900 and event.size().height() >= 650)
        self._reflow_kpis(columns)
        super().resizeEvent(event)

    def _reflow_kpis(self, columns: int):
        if columns == self._kpi_columns:
            return
        self._kpi_columns = columns
        for card in self._kpi_cards:
            self.kpi_grid.removeWidget(card)
        for index, card in enumerate(self._kpi_cards):
            row, column = divmod(index, columns)
            self.kpi_grid.addWidget(card, row, column)
        for column in range(4):
            self.kpi_grid.setColumnStretch(column, 1 if column < columns else 0)

    def create_kpi_card(self, title: str, value: str, color: str) -> Card:
        card = Card()
        card_layout = card.layout()
        title_label = QLabel(title)
        title_label.setStyleSheet(f"font-weight: 600; color: {ThemeTokens.TEXT_MUTED};")
        value_label = QLabel(value)
        value_label.setObjectName("metric")
        value_label.setStyleSheet(f"font-weight: 800; color: {color};")
        card_layout.addWidget(title_label)
        card_layout.addWidget(value_label)
        card.val_label = value_label
        return card

    def _selected_date(self):
        return self.dt_picker.date().toString("yyyy-MM-dd")

    def _set_financials_loading(self):
        for card in self._kpi_cards:
            card.val_label.setText("…")

    def _refresh_financials(self, *_):
        selected_date = self._selected_date()
        self._set_financials_loading()
        self.payment_mix.set_values([])
        self.sales_trend.set_values([])
        def trend():
            end = date.fromisoformat(selected_date)
            return [((end-timedelta(days=offset)).strftime("%d %b"),
                     _REPORTS_CONTROLLER.daily_sales((end-timedelta(days=offset)).isoformat())["net_sales"])
                    for offset in range(6,-1,-1)]
        self._tasks.run_latest("sales-trend", trend, self.sales_trend.set_values,
                               lambda _details: self.sales_trend.set_values([]))

        def load():
            sales = _REPORTS_CONTROLLER.daily_sales(selected_date)
            collections = _REPORTS_CONTROLLER.credit_collections(selected_date)
            if sales is None or collections is None:
                raise RuntimeError("The report could not be loaded. Retry before using these totals.")
            return sales, collections

        def failed(message):
            for card in self._kpi_cards:
                card.val_label.setText("Unavailable")
            self._task_failed("financial summary", message)

        self._tasks.run_latest(
            "reports-financials",
            load,
            self._apply_financials,
            failed,
        )

    def _apply_financials(self, payload):
        sales, collections = payload
        self.payment_mix.set_values(list(sales.get("tender_breakdown", {}).items()))
        self.card_total.val_label.setText(f"Rs. {float(sales.get('total_sales', 0)):.2f}")
        self.card_refunds.val_label.setText(f"Rs. {float(sales['returns_total']):,.2f}")
        self.card_net.val_label.setText(f"Rs. {float(sales['net_sales']):,.2f}")
        self.card_tx.val_label.setText(str(int(sales.get("total_transactions", 0))))
        self.card_cash.val_label.setText(f"Rs. {float(sales.get('cash_sales', 0)):.2f}")
        self.card_digital.val_label.setText(f"Rs. {float(sales.get('digital_sales', 0)):.2f}")
        self.card_credit.val_label.setText(f"Rs. {float(sales.get('credit_sales', 0)):.2f}")
        self.card_collections.val_label.setText(f"Rs. {float(collections['net_total']):,.2f}")

    def _load_current_tab(self, index):
        index = int(index)
        if index in self._loaded_tabs or index in self._loading_tabs:
            return
        self._loading_tabs.add(index)

        if index == 0:
            key = "reports-low-stock"
            fn = _REPORTS_CONTROLLER.reorder_stock
            apply = self._populate_low_stock
        elif index == 1:
            key = "reports-expiry"
            fn = lambda: _REPORTS_CONTROLLER.expiry_alert(60)
            apply = self._populate_expiry
        elif index == 2:
            key = "reports-audit"
            fn = lambda: _REPORTS_CONTROLLER.audit_log(75)
            apply = self._populate_audit
        else:
            self._loading_tabs.discard(index)
            return

        def completed(rows):
            self._loading_tabs.discard(index)
            self._loaded_tabs.add(index)
            apply(rows or [])

        def failed(message):
            self._loading_tabs.discard(index)
            self._task_failed("report table", message)

        self._tasks.run_latest(key, fn, completed, failed)

    def _populate_low_stock(self, rows):
        self.tbl_reorder.setUpdatesEnabled(False)
        try:
            self.tbl_reorder.setRowCount(len(rows))
            for row, item in enumerate(rows):
                self.tbl_reorder.setItem(row, 0, QTableWidgetItem(str(item["product_name"])))
                self.tbl_reorder.setItem(row, 1, QTableWidgetItem(str(item["category"])))
                self.tbl_reorder.setItem(row, 2, QTableWidgetItem(str(item["stock_quantity"])))
                self.tbl_reorder.setItem(row, 3, QTableWidgetItem(str(item["reorder_level"])))
                self.tbl_reorder.setItem(row, 4, QTableWidgetItem(f"Rs. {float(item['unit_price']):.2f}"))
        finally:
            self.tbl_reorder.setUpdatesEnabled(True)

    def _populate_expiry(self, rows):
        self.tbl_expiry.setUpdatesEnabled(False)
        try:
            self.tbl_expiry.setRowCount(len(rows))
            for row, item in enumerate(rows):
                self.tbl_expiry.setItem(row, 0, QTableWidgetItem(str(item["product_name"])))
                self.tbl_expiry.setItem(row, 1, QTableWidgetItem(str(item["quantity"])))
                self.tbl_expiry.setItem(row, 2, QTableWidgetItem(str(item["expiry_date"])))
                self.tbl_expiry.setItem(row, 3, QTableWidgetItem("Expired" if item["days_left"] < 0 else ("Expires today" if item["days_left"] == 0 else f"{item['days_left']} days left")))
                self.tbl_expiry.setItem(row, 4, QTableWidgetItem(str(item["category"])))
        finally:
            self.tbl_expiry.setUpdatesEnabled(True)

    def _populate_audit(self, rows):
        self.tbl_audit.setUpdatesEnabled(False)
        try:
            self.tbl_audit.setRowCount(len(rows))
            for row, item in enumerate(rows):
                self.tbl_audit.setItem(row, 0, QTableWidgetItem(str(item["timestamp"])))
                self.tbl_audit.setItem(row, 1, QTableWidgetItem(str(item["username"])))
                self.tbl_audit.setItem(row, 2, QTableWidgetItem(f"[{item['event_type']}] {item['description']}"))
        finally:
            self.tbl_audit.setUpdatesEnabled(True)

    # Backward-compatible method names retained for tests/callers. They now
    # invalidate and schedule worker-backed refreshes instead of blocking Qt.
    def _refresh_low_stock(self):
        self._loaded_tabs.discard(0)
        self._load_current_tab(0)

    def _refresh_expiry(self):
        self._loaded_tabs.discard(1)
        self._load_current_tab(1)

    def _refresh_audit(self):
        self._loaded_tabs.discard(2)
        self._load_current_tab(2)

    def refresh_all_reports(self):
        self._loaded_tabs.clear()
        self._refresh_financials()
        self._load_current_tab(self.tabs.currentIndex())

    def on_screen_show(self):
        self.refresh_all_reports()

    def _task_failed(self, context: str, _details: str):
        if self.show_message_box:
            show_toast(
                self,
                f"Could not load {context}. Try again.",
                ToastType.WARNING,
            )

    @staticmethod
    def _visible_headers(table):
        headers = []
        for column in range(table.columnCount()):
            if table.isColumnHidden(column):
                continue
            item = table.horizontalHeaderItem(column)
            headers.append(item.text() if item else "")
        return headers

    @staticmethod
    def _visible_row(table, row: int):
        values = []
        for column in range(table.columnCount()):
            if table.isColumnHidden(column):
                continue
            item = table.item(row, column)
            values.append(item.text() if item else "")
        return values

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Stock Report",
            f"PharmaKhaato_Stock_{shop_today()}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return

        self.btn_export.setEnabled(False)
        self.btn_export.setText("Exporting…")

        def create_export():
            low_rows = _REPORTS_CONTROLLER.reorder_stock() or []
            expiry_rows = _REPORTS_CONTROLLER.expiry_alert(60) or []
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["LOW STOCK"])
                writer.writerow(["Product", "Category", "In Stock", "Alert Level", "Price"])
                for item in low_rows:
                    writer.writerow([
                        ReportsController.spreadsheet_text(item["product_name"]),
                        ReportsController.spreadsheet_text(item["category"]),
                        item["stock_quantity"],
                        item["reorder_level"],
                        f"Rs. {float(item['unit_price']):.2f}",
                    ])
                writer.writerow([])
                writer.writerow(["EXPIRING SOON"])
                writer.writerow(["Product", "Qty", "Expiry", "Days Left", "Category"])
                for item in expiry_rows:
                    writer.writerow([
                        ReportsController.spreadsheet_text(item["product_name"]),
                        item["quantity"],
                        ReportsController.spreadsheet_text(item["expiry_date"]),
                        item["days_left"],
                        ReportsController.spreadsheet_text(item["category"]),
                    ])
            return path

        def complete(saved_path):
            self.btn_export.setEnabled(True)
            self.btn_export.setText("Export Stock Report")
            show_toast(self, f"Report saved to:\n{saved_path}", ToastType.SUCCESS)

        def failed(_message):
            self.btn_export.setEnabled(True)
            self.btn_export.setText("Export Stock Report")
            QMessageBox.critical(self, "Could Not Export", "Could not save the report file. Try another location.")

        self._tasks.run_latest("reports-export", create_export, complete, failed)
