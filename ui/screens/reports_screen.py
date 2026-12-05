"""Responsive day-to-day sales, stock, expiry, and activity reports."""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from PySide6.QtWidgets import (QSizePolicy, 
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QDateEdit, QFileDialog,
    QMessageBox, QTabWidget, QScrollArea, QFrame,
)
from PySide6.QtCore import Qt

from ui.theme.tokens import ThemeTokens
from ui.widgets.card import Card
from ui.widgets.report_chart import ReportChart
from ui.widgets.screen_header import ScreenHeader
from ui.widgets.toast import ToastType, show_toast
from ui.widgets.table_polish import polish_table
from ui.app.async_tasks import AsyncTaskRunner
from controllers.reports_controller import ReportsController
from controllers.shop_clock import shop_qdate, shop_today

_REPORTS_CONTROLLER = ReportsController()


class ReportsScreen(QWidget):
    """Keep report navigation responsive while database work runs in workers."""

    def __init__(self, parent=None, show_message_box: bool = True):
        super().__init__(parent)
        self.show_message_box = show_message_box
        self._tasks = AsyncTaskRunner(self)
        self._loaded_tabs: set[int] = set()
        self._loading_tabs: set[int] = set()
        self._tab_rows: dict[int, list] = {}

        # On 768-pixel screens the overview, charts and report tables need more
        # height than the window has; the page scrolls instead of crushing the cards.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.page_scroll = QScrollArea()
        self.page_scroll.setObjectName("referenceWorkArea")
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setFrameShape(QFrame.NoFrame)
        self.page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page = QWidget()
        page.setObjectName("referenceWorkBody")
        self.page_scroll.setWidget(page)
        outer.addWidget(self.page_scroll)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        header = ScreenHeader(
            "Owner Overview & Reports",
            "Review real sales, collections and stock risks before making decisions."
        )
        self.dt_picker = QDateEdit()
        self.dt_picker.setDate(shop_qdate())
        self.dt_picker.setCalendarPopup(True)
        self.dt_picker.setAccessibleName("Report date")
        self.dt_picker.dateChanged.connect(self._refresh_financials)
        header.add_widget(self.dt_picker)

        self.btn_export = QPushButton("Export Report")
        self.btn_export.setToolTip("Save the overview and the open report as a spreadsheet file")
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
            button = QPushButton(label.replace("&", "&&"))  # "&" is text, not a shortcut marker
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
        self.card_dues = self.create_kpi_card("Customer Dues Outstanding", "Rs. 0.00", ThemeTokens.WARNING)
        self._kpi_cards = [
            self.card_total, self.card_refunds, self.card_net, self.card_tx, self.card_cash,
            self.card_digital, self.card_credit, self.card_collections, self.card_dues,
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

        self._build_profit_tab()

        self.tabs.currentChanged.connect(self._load_current_tab)
        self.tabs.setMinimumHeight(340)
        layout.addWidget(self.tabs, 1)

        # These methods only schedule work; the screen can paint immediately.
        self._refresh_financials()
        self._load_current_tab(self.tabs.currentIndex())

    def _build_profit_tab(self):
        """Owner-only profit for a date range; the controller enforces the role again."""
        self.profit_tab = QWidget()
        profit_layout = QVBoxLayout(self.profit_tab)
        profit_layout.setSpacing(10)

        range_row = QHBoxLayout()
        self.profit_from = QDateEdit()
        self.profit_to = QDateEdit()
        for label_text, picker in (("From", self.profit_from), ("To", self.profit_to)):
            picker.setDate(shop_qdate())
            picker.setCalendarPopup(True)
            picker.setAccessibleName(f"Profit {label_text.lower()} date")
            picker.dateChanged.connect(self._refresh_profit)
            range_row.addWidget(QLabel(label_text))
            range_row.addWidget(picker)
        range_row.addStretch(1)
        profit_layout.addLayout(range_row)

        profit_kpis = QGridLayout()
        profit_kpis.setHorizontalSpacing(12)
        self.card_revenue = self.create_kpi_card("Sales Revenue", "Rs. 0.00", ThemeTokens.ACCENT)
        self.card_cost = self.create_kpi_card("Cost of Goods", "Rs. 0.00", ThemeTokens.WARNING)
        self.card_profit = self.create_kpi_card("Profit", "Rs. 0.00", ThemeTokens.SUCCESS)
        self.card_margin = self.create_kpi_card("Margin", "–", ThemeTokens.INFO)
        self._profit_cards = [self.card_revenue, self.card_cost, self.card_profit, self.card_margin]
        for column, card in enumerate(self._profit_cards):
            profit_kpis.addWidget(card, 0, column)
            profit_kpis.setColumnStretch(column, 1)
        profit_layout.addLayout(profit_kpis)

        self.lbl_uncosted = QLabel()
        self.lbl_uncosted.setWordWrap(True)
        # Let the notice take the tab's width and wrap, instead of widening the page.
        self.lbl_uncosted.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.lbl_uncosted.setStyleSheet(f"color: {ThemeTokens.WARNING}; font-weight: 600;")
        self.lbl_uncosted.hide()
        profit_layout.addWidget(self.lbl_uncosted)

        self.tbl_profit = QTableWidget(0, 5)
        self.tbl_profit.setHorizontalHeaderLabels(["Product", "Units Sold", "Revenue", "Cost", "Profit"])
        self.tbl_profit.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 5):
            self.tbl_profit.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        polish_table(self.tbl_profit)
        self.tbl_profit.verticalHeader().setVisible(False)
        self.tbl_profit.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_profit.setMinimumHeight(180)
        profit_layout.addWidget(self.tbl_profit, 1)

        self._profit_report = None
        self._profit_index = self.tabs.addTab(self.profit_tab, "Profit")
        self._apply_profit_visibility()

    @staticmethod
    def _signed_in_owner() -> bool:
        from ui.app.state.session_state import SessionState
        user = SessionState.get_instance().current_user or {}
        return str(user.get("occupation") or "").strip().lower() in {"admin", "administrator"}

    def _apply_profit_visibility(self):
        owner = self._signed_in_owner()
        if not owner and self.tabs.currentIndex() == self._profit_index:
            self.tabs.setCurrentIndex(0)
        self.tabs.setTabVisible(self._profit_index, owner)
        if not owner:
            self._profit_report = None
            self._populate_profit(None)

    @staticmethod
    def _rupees(value) -> str:
        return f"Rs. {float(value):,.2f}"

    def _refresh_profit(self, *_):
        if not self._signed_in_owner() or self.tabs.currentIndex() != self._profit_index:
            # Load when the owner opens the tab; a hidden tab never queries profit.
            self._loaded_tabs.discard(self._profit_index)
            return
        start = self.profit_from.date().toString("yyyy-MM-dd")
        end = self.profit_to.date().toString("yyyy-MM-dd")
        for card in self._profit_cards:
            card.val_label.setText("…")
        self._loading_tabs.add(self._profit_index)

        def completed(report):
            self._loading_tabs.discard(self._profit_index)
            self._loaded_tabs.add(self._profit_index)
            self._populate_profit(report)

        def failed(message):
            self._loading_tabs.discard(self._profit_index)
            for card in self._profit_cards:
                card.val_label.setText("Unavailable")
            self._task_failed("profit report", message)

        self._tasks.run_latest("profit", lambda: _REPORTS_CONTROLLER.profit(start, end), completed, failed)

    def _populate_profit(self, report):
        self._profit_report = report
        report = report or {"revenue": 0, "cost": 0, "profit": 0, "margin_percent": None,
                            "uncosted_revenue": 0, "uncosted_products": [], "rows": []}
        self.card_revenue.val_label.setText(self._rupees(report["revenue"]))
        self.card_cost.val_label.setText(self._rupees(report["cost"]))
        self.card_profit.val_label.setText(self._rupees(report["profit"]))
        margin = report["margin_percent"]
        self.card_margin.val_label.setText("–" if margin is None else f"{float(margin):.2f}%")
        names = report["uncosted_products"]
        if names:
            shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
            self.lbl_uncosted.setText(
                f"Cost not entered for {shown}. {self._rupees(report['uncosted_revenue'])} of sales from these "
                "items is not counted in profit. Add the cost price in Stock to include them."
            )
        self.lbl_uncosted.setVisible(bool(names))
        rows = report["rows"]
        self.tbl_profit.setUpdatesEnabled(False)
        try:
            self.tbl_profit.setRowCount(len(rows))
            for row, item in enumerate(rows):
                self.tbl_profit.setItem(row, 0, QTableWidgetItem(str(item["product_name"])))
                self.tbl_profit.setItem(row, 1, QTableWidgetItem(str(item["quantity"])))
                self.tbl_profit.setItem(row, 2, QTableWidgetItem(self._rupees(item["revenue"])))
                self.tbl_profit.setItem(row, 3, QTableWidgetItem(self._rupees(item["cost"])))
                self.tbl_profit.setItem(row, 4, QTableWidgetItem(self._rupees(item["profit"])))
        finally:
            self.tbl_profit.setUpdatesEnabled(True)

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
        # Nine cards sit in a 3 x 3 grid on laptop and desktop widths.
        columns = 3 if width >= 720 else (2 if width >= 480 else 1)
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
        card.title_label = title_label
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
            return sales, collections, _REPORTS_CONTROLLER.open_dues_total()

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
        sales, collections, dues = payload
        self.payment_mix.set_values(list(sales.get("tender_breakdown", {}).items()))
        self.card_total.val_label.setText(f"Rs. {float(sales.get('total_sales', 0)):.2f}")
        self.card_refunds.val_label.setText(f"Rs. {float(sales['returns_total']):,.2f}")
        self.card_net.val_label.setText(f"Rs. {float(sales['net_sales']):,.2f}")
        self.card_tx.val_label.setText(str(int(sales.get("total_transactions", 0))))
        self.card_cash.val_label.setText(f"Rs. {float(sales.get('cash_sales', 0)):.2f}")
        self.card_digital.val_label.setText(f"Rs. {float(sales.get('digital_sales', 0)):.2f}")
        self.card_credit.val_label.setText(f"Rs. {float(sales.get('credit_sales', 0)):.2f}")
        self.card_collections.val_label.setText(f"Rs. {float(collections['net_total']):,.2f}")
        self.card_dues.val_label.setText(f"Rs. {dues:,.2f}")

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
        elif index == self._profit_index:
            self._loading_tabs.discard(index)
            self._refresh_profit()
            return
        else:
            self._loading_tabs.discard(index)
            return

        def completed(rows):
            self._loading_tabs.discard(index)
            self._loaded_tabs.add(index)
            self._tab_rows[index] = list(rows or [])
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
        self._apply_profit_visibility()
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

    @staticmethod
    def _cell_value(text: str):
        """Overview card text back to a number for the spreadsheet where it is one."""
        cleaned = text.replace("Rs.", "").replace(",", "").strip()
        try:
            return int(cleaned) if cleaned.lstrip("-").isdigit() else Decimal(cleaned)
        except (InvalidOperation, ValueError):
            return text

    def _export_sections(self, index: int):
        """Overview plus the open tab, built from data this screen already loaded."""
        sections = [(
            f"Overview for {self._selected_date()}",
            ["Measure", "Amount"],
            [[card.title_label.text(), self._cell_value(card.val_label.text())] for card in self._kpi_cards],
        )]
        rows = self._tab_rows.get(index, [])
        if index == 0:
            sections.append(("Low Stock", ["Product", "Category", "In Stock", "Alert Level", "Price"], [
                [item["product_name"], item["category"], item["stock_quantity"], item["reorder_level"],
                 Decimal(str(item["unit_price"])).quantize(Decimal("0.01"))]
                for item in rows
            ]))
        elif index == 1:
            sections.append(("Expiry Alerts", ["Product", "Qty", "Expiry", "Days Left", "Category"], [
                [item["product_name"], item["quantity"], item["expiry_date"], item["days_left"], item["category"]]
                for item in rows
            ]))
        elif index == 2:
            sections.append(("Activity Log", ["Time", "User", "Activity"], [
                [item["timestamp"], item["username"], f"[{item['event_type']}] {item['description']}"]
                for item in rows
            ]))
        elif index == self._profit_index and self._profit_report is not None:
            report = self._profit_report
            sections.append((
                f"Profit from {report['start_date']} to {report['end_date']}",
                ["Measure", "Amount"],
                [
                    ["Sales Revenue", report["revenue"]],
                    ["Cost of Goods", report["cost"]],
                    ["Profit", report["profit"]],
                    ["Margin %", "" if report["margin_percent"] is None else report["margin_percent"]],
                    ["Sales with cost not entered (not counted)", report["uncosted_revenue"]],
                ],
            ))
            sections.append(("Profit by product", ["Product", "Units Sold", "Revenue", "Cost", "Profit"], [
                [item["product_name"], item["quantity"], item["revenue"], item["cost"], item["profit"]]
                for item in report["rows"]
            ]))
            if report["uncosted_products"]:
                sections.append(("Cost not entered", ["Product"], [[name] for name in report["uncosted_products"]]))
        return sections

    def export_csv(self):
        index = self.tabs.currentIndex()
        tab_name = self.tabs.tabText(index)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Report",
            f"PharmaKhaato_{tab_name.replace(' ', '_')}_{shop_today()}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return

        sections = self._export_sections(index)
        self.btn_export.setEnabled(False)
        self.btn_export.setText("Exporting…")

        def complete(saved_path):
            self.btn_export.setEnabled(True)
            self.btn_export.setText("Export Report")
            show_toast(self, f"Report saved to:\n{saved_path}", ToastType.SUCCESS)

        def failed(_message):
            self.btn_export.setEnabled(True)
            self.btn_export.setText("Export Report")
            QMessageBox.critical(self, "Could Not Export", "Could not save the report file. Try another location.")

        self._tasks.run_latest(
            "reports-export", lambda: _REPORTS_CONTROLLER.export_report(path, sections), complete, failed,
        )
