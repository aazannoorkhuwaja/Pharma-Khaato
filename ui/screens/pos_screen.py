"""Fast, keyboard-friendly pharmacy counter screen for Pharma-Khaato."""

import copy
import re
from types import SimpleNamespace
from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QComboBox, QDoubleSpinBox,
    QFrame, QDialog, QScrollArea, QCheckBox, QMessageBox, QSizePolicy, QBoxLayout, QInputDialog,
)
from PySide6.QtCore import Qt, QTimer, QEvent, QSize, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut

from ui.widgets.payment_tile import PaymentTile
from ui.widgets.reference_icons import icon
from ui.theme.tokens import ThemeTokens
from ui.widgets.card import Card
from ui.widgets.toast import Toast, ToastType
from ui.widgets.pos_models import ProductCatalogModel
from ui.widgets.responsive import flexible_side_panel
from ui.widgets.semantic_style import set_tone
from ui.widgets.pos_widgets import (
    SearchLineEdit, SearchResultsTable, CartTableWidget, RecallSaleDialog,
)
from ui.widgets.table_polish import polish_table
from ui.theme.theme_manager import ThemeManager
from ui.theme.layout import LayoutMetrics
from ui.app.state.session_state import SessionState
from ui.app.async_tasks import AsyncTaskRunner
from core.logger import get_logger
from controllers.pos_controller import POSController
from ui.ux_copy import PAYMENT_OPTIONS

_POS_CONTROLLER = POSController()



_PACK_LABEL = re.compile(r"(.+?) \((\d+) [^)]*\)")


def _box_unit_label(label: str) -> str:
    """"Strip (10 tablets)" becomes "Strip (10)" in the cart's unit box.

    The pack and its count stay readable while the medicine name keeps its
    width on small screens; the base unit is listed beside it and the tooltip
    carries the full name.
    """
    match = _PACK_LABEL.fullmatch(label)
    return f"{match[1]} ({match[2]})" if match else label

class POSScreen(QWidget):
    def __init__(self, parent=None, show_message_box: bool = True):
        super().__init__(parent)
        self.show_message_box = show_message_box
        self.session = SessionState.get_instance()
        self.selected_customer_cnic = None
        self.is_customer_verified = False
        self._cart_undo_cache = []
        self.search_results_data = []
        self.cust_search_data = []
        self._checkout_in_progress = False
        self._tasks = AsyncTaskRunner(self)
        self._search_term = None
        self._customer_search_term = None
        self._cash_shift_open = False
        self._shift_revision = 0
        self._owner_rate = 0.0
        self._government_rate = 0.0
        self._tax_rate = 0.0
        self._tax_ready = False
        self._pending_retry_ready = False
        self._last_sale_id = None
        self._sale_generation = 0
        self._submitted_terms = []
        self._product_submit_active = False
        self._displayed_total = 0.0
        self._notice_shortfall = None
        self.search_catalog_model = ProductCatalogModel(self)

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.timeout.connect(self.perform_live_search)

        self.cust_search_timer = QTimer(self)
        self.cust_search_timer.setSingleShot(True)
        self.cust_search_timer.timeout.connect(self.perform_customer_search)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        left_body = QWidget()
        left_body.setObjectName("referenceWorkBody")
        left_body.setMinimumWidth(0)
        left_body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        left_col = QVBoxLayout(left_body)
        left_col.setContentsMargins(0, 0, 0, 0)
        self.left_scroll = QScrollArea()
        self.left_scroll.setObjectName("referenceWorkArea")
        self.left_scroll.setWidgetResizable(True)
        self.left_scroll.setFrameShape(QFrame.NoFrame)
        self.left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.left_scroll.setWidget(left_body)
        left_col.setSpacing(12)

        search_card = Card()
        search_card.setObjectName("searchToolbar")
        search_layout = search_card.layout()
        search_layout.setContentsMargins(10, 8, 10, 8)
        search_layout.setSpacing(8)

        self.lbl_shortcuts = QLabel("F1 Medicine · F2 Customer · F7 Cart · F12 Checkout")
        self.lbl_shortcuts.setObjectName("caption")
        set_tone(self.lbl_shortcuts, "muted")
        self.lbl_shortcuts.setToolTip(
            "Keyboard shortcuts: F1 product search, F2 customer, F3 discount, "
            "F4 payment method, F5 hold, F6 held sales, F7 cart (+/- quantity, Delete removes a line), F10/F12 complete sale."
        )
        self.lbl_shortcuts.setObjectName("shortcutStrip")

        self.txt_search = SearchLineEdit(
            on_down_callback=self.on_search_input_arrow_down,
            on_escape_callback=self.hide_search_table,
        )
        self.txt_search.setPlaceholderText("Scan a barcode or type the medicine name")
        self.txt_search.setAccessibleName("Find product")
        self.txt_search.setAccessibleDescription(
            "Scan a barcode or type a medicine name or ingredient."
        )
        self.txt_search.setObjectName("primarySearch")
        self.txt_search.textChanged.connect(self.on_search_text_changed)
        self.txt_search.returnPressed.connect(self.on_search_submit)
        self.search_toolbar = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.search_toolbar.setSpacing(10)
        self.search_toolbar.addWidget(self.txt_search, 1)
        search_layout.addLayout(self.search_toolbar)

        # Context actions sit beside the scan workflow, not in the payment
        # footer. They preserve the existing shortcuts and controller methods.
        quick_actions = QHBoxLayout()
        quick_actions.setSpacing(6)
        self.btn_customer_focus = QPushButton("Customer (F2)")
        self.btn_customer_focus.setProperty("compact", True)
        self.btn_customer_focus.setToolTip("Find or choose a customer without leaving this sale")
        self.btn_customer_focus.clicked.connect(lambda: self.txt_customer.setFocus())
        quick_actions.addWidget(self.btn_customer_focus)

        self.btn_hold = QPushButton("Hold Sale (F5)")
        self.btn_hold.setProperty("compact", True)
        self.btn_hold.setToolTip("Save this sale for later")
        self.btn_hold.clicked.connect(self.on_hold_sale)
        quick_actions.addWidget(self.btn_hold)

        self.btn_recall = QPushButton("Resume Sale (F6)")
        self.btn_recall.setProperty("compact", True)
        self.btn_recall.setToolTip("Resume a previously held sale")
        self.btn_recall.clicked.connect(self.on_recall_sale)
        quick_actions.addWidget(self.btn_recall)
        self.btn_toolbar_reprint = QPushButton("Reprint")
        self.btn_toolbar_reprint.setProperty("compact", True)
        self.btn_toolbar_reprint.setIcon(icon("print"))
        self.btn_toolbar_reprint.setEnabled(False)
        self.btn_toolbar_reprint.setToolTip("Reprint the last completed sale")
        self.btn_toolbar_reprint.clicked.connect(lambda: self.btn_reprint.click())
        quick_actions.addWidget(self.btn_toolbar_reprint)
        quick_actions.addStretch(1)
        self.search_toolbar.addLayout(quick_actions)

        self.lbl_search_feedback = QLabel()
        self.lbl_search_feedback.setObjectName("caption")
        self.lbl_search_feedback.setWordWrap(True)
        self.lbl_search_feedback.hide()
        search_layout.addWidget(self.lbl_search_feedback)

        layout.addWidget(search_card)
        left_col.addWidget(self.lbl_shortcuts)

        self.search_table = SearchResultsTable(
            on_select_callback=self.add_product_from_search_table,
            on_cancel_callback=self.hide_search_table,
        )
        self.search_table.setModel(self.search_catalog_model)
        self.search_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.search_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.search_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.search_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.search_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.search_table.verticalHeader().setVisible(False)
        self.search_table.setColumnHidden(1, True)
        self.search_table.setColumnHidden(4, True)
        self.search_table.setMinimumHeight(0)
        self.search_table.setMaximumHeight(0)
        self.search_table.hide()
        self.search_table.doubleClicked.connect(self.on_search_table_double_clicked)


        cart_card = Card()
        cart_layout = cart_card.layout()

        cart_header_row = QHBoxLayout()
        cart_header = QLabel("Sale Items")
        cart_header.setObjectName("h2")
        cart_header_row.addWidget(cart_header)
        cart_header_row.addStretch()
        self.lbl_cart_count = QLabel("0 items")
        self.lbl_cart_count.setObjectName("caption")
        cart_header_row.addWidget(self.lbl_cart_count)
        cart_layout.addLayout(cart_header_row)
        cart_layout.setAlignment(Qt.AlignTop)

        self.cart_table = CartTableWidget(
            on_delete_callback=self.remove_cart_row,
            on_qty_change_callback=self.on_cart_qty_delta,
        )
        self.cart_table.setAccessibleName("Items in this sale")
        self.cart_table.setToolTip(
            "Select an item and press Delete to remove it. Use + or - to change quantity."
        )
        self.cart_table.setHorizontalHeaderLabels(
            ["Product", "Expiry", "Price", "Qty", "Amount", "In Stock", "Unit", ""]
        )
        self.cart_table.setColumnCount(8)
        self.cart_table.setHorizontalHeaderLabels(
            ["Product", "Expiry", "Price", "Qty", "Amount", "In Stock", "Unit", ""]
        )
        self.cart_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.cart_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.cart_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.cart_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.cart_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.cart_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.cart_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        # Reorder presentation only; callbacks retain their stable model columns.
        self.cart_table.horizontalHeader().moveSection(6, 2)
        self.cart_table.verticalHeader().setVisible(False)
        self.cart_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cart_table.itemChanged.connect(self.on_cart_cell_changed)
        polish_table(self.cart_table)
        self.cart_table.setColumnHidden(1, True)
        self.cart_table.setColumnHidden(5, True)
        self.cart_table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)

        self.lbl_cart_empty = QLabel("No items yet — scan a barcode or search for a product")
        self.lbl_cart_empty.setAlignment(Qt.AlignCenter)
        self.lbl_cart_empty.setObjectName("emptyState")
        self.lbl_cart_empty.setWordWrap(True)

        cart_layout.addWidget(self.cart_table)
        cart_layout.addWidget(self.lbl_cart_empty, 1)
        left_col.addWidget(cart_card, 1)

        # Reference: customer context and live product results beneath the cart.
        self.context_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.context_row.setSpacing(10)
        self.customer_card = Card()
        customer_layout = self.customer_card.layout()
        customer_title = QLabel("Customer Information")
        customer_title.setObjectName("h2")
        customer_layout.addWidget(customer_title)
        results_card = Card()
        self.results_card = results_card
        results_layout = results_card.layout()
        results_title = QLabel("Suggested / Search Results")
        results_title.setObjectName("h2")
        results_layout.addWidget(results_title)
        self.lbl_result_empty = QLabel("Search above to find medicines.\nSelect a result or press Enter to add it.")
        self.lbl_result_empty.setObjectName("caption")
        results_layout.setAlignment(Qt.AlignTop)
        self.lbl_result_empty.setWordWrap(True)
        results_layout.addWidget(self.lbl_result_empty)
        results_layout.addWidget(self.search_table, 1)
        self.context_row.addWidget(self.customer_card, 2)
        self.context_row.addWidget(results_card, 3)
        left_col.addLayout(self.context_row)

        right_card = Card()
        flexible_side_panel(right_card, minimum=292, maximum=460)
        right_layout = right_card.layout()
        right_layout.setSpacing(12)

        # Persistent error-prevention cue: counter staff should know about a
        # closed shift before they reach the final checkout click.
        self.shift_banner = QFrame()
        self.shift_banner.setObjectName("insetPanel")
        shift_layout = QHBoxLayout(self.shift_banner)
        shift_layout.setContentsMargins(10, 8, 10, 8)
        shift_layout.setSpacing(8)

        self.lbl_shift_notice = QLabel("No shift open — start a cash shift before completing sales.")
        self.lbl_shift_notice.setWordWrap(True)
        set_tone(self.lbl_shift_notice, "warning", "semibold")
        shift_layout.addWidget(self.lbl_shift_notice, 1)

        self.btn_start_shift = QPushButton("Start Shift")
        self.btn_start_shift.setObjectName("successButton")
        self.btn_start_shift.setProperty("compact", True)
        self.btn_start_shift.clicked.connect(self._start_shift_from_pos)
        shift_layout.addWidget(self.btn_start_shift)
        right_layout.addWidget(self.shift_banner)

        summary_scroll = QScrollArea()
        summary_scroll.setWidgetResizable(True)
        summary_scroll.setFrameShape(QFrame.Shape.NoFrame)
        summary_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        summary_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        summary_scroll.setObjectName("paymentSummaryScroll")

        summary_body = QWidget()
        summary_body.setObjectName("paymentSummaryBody")
        summary_body.setMinimumWidth(0)
        summary_body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        summary_layout = QVBoxLayout(summary_body)
        summary_layout.setContentsMargins(0, 0, 4, 0)
        summary_layout.setSpacing(12)
        summary_scroll.setWidget(summary_body)
        right_layout.removeWidget(self.shift_banner)
        summary_layout.addWidget(self.shift_banner)

        summary_title = QLabel("Invoice Summary")
        summary_title.setObjectName("h2")
        self.lbl_summary_title = summary_title
        summary_layout.addWidget(summary_title)

        customer_label = QLabel("Customer (optional):")
        self.txt_customer = SearchLineEdit(on_down_callback=self._focus_customer_results)
        self.txt_customer.setToolTip("F2 to find a customer. Use Down to browse matches and Enter to select.")
        self.txt_customer.setPlaceholderText("For credit: search name or phone")
        self.txt_customer.setAccessibleName("Find customer")
        self.txt_customer.textChanged.connect(self.on_cust_text_changed)
        self.lbl_customer_prompt = customer_label
        customer_layout.addWidget(customer_label)
        # Field and Add button share a row whenever the card is wide enough,
        # which keeps the card short and leaves more rows for the cart.
        self.customer_entry_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.customer_entry_row.setSpacing(8)
        self.customer_entry_row.addWidget(self.txt_customer, 1)
        customer_layout.addLayout(self.customer_entry_row)

        self.cust_table = QTableWidget(0, 1)
        self.cust_table.setHorizontalHeaderLabels(["Customer · Phone / Area"])
        self.cust_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.cust_table.verticalHeader().setVisible(False)
        self.cust_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cust_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cust_table.setMinimumHeight(96)
        self.cust_table.setMaximumHeight(180)
        self.cust_table.hide()
        self.cust_table.doubleClicked.connect(self.on_cust_table_double_clicked)
        self.cust_table.installEventFilter(self)
        customer_layout.addWidget(self.cust_table)
        self.txt_customer.returnPressed.connect(self.on_customer_lookup)

        self.btn_add_customer = QPushButton("Add Customer")
        self.btn_add_customer.setToolTip("Add a customer without leaving this sale")
        self.btn_add_customer.clicked.connect(self._quick_add_customer)
        self.customer_entry_row.addWidget(self.btn_add_customer)

        self.lbl_cust_status = QLabel("Walk-in customer")
        self.lbl_cust_status.setWordWrap(True)
        set_tone(self.lbl_cust_status, "muted")
        customer_layout.addWidget(self.lbl_cust_status)
        summary_layout.addSpacing(4)

        payment_label = QLabel("Payment Method")
        payment_label.setObjectName("h2")
        self.cmb_pay_method = QComboBox()
        for display_label, backend_value in PAYMENT_OPTIONS:
            self.cmb_pay_method.addItem(display_label, backend_value)
        self.cmb_pay_method.setAccessibleName("Payment method")
        self.cmb_pay_method.setToolTip(
            "Pay Later requires a registered customer."
        )
        self.cmb_pay_method.currentIndexChanged.connect(self._on_payment_method_changed)
        customer_layout.addStretch(1)
        summary_layout.addWidget(payment_label)
        # A hidden Qt combo remains the authoritative UI selection, preserving
        # F4 cycling and all existing controller/checkout integrations.
        summary_layout.addWidget(self.cmb_pay_method)
        self.cmb_pay_method.hide()
        self.payment_choice_buttons = []
        choices = QGridLayout()
        self.payment_choices_layout = choices
        choices.setHorizontalSpacing(6)
        choices.setVerticalSpacing(6)
        choices.setColumnStretch(0, 1)
        choices.setColumnStretch(1, 1)
        for index, (display_label, _backend_value) in enumerate(PAYMENT_OPTIONS):
            label = display_label
            button = PaymentTile(label)
            button.setObjectName("paymentOption")
            button.setCheckable(True)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setAccessibleName(display_label)
            button.setToolTip(
                "Requires a registered credit customer" if display_label == "Pay Later"
                else "Pay with " + display_label
            )
            button.clicked.connect(
                lambda _checked=False, choice=index:
                    self._select_payment_method(choice)
            )
            # Payment panel can be 292px wide, so three tiles clip here.
            choices.addWidget(button, index // 2, index % 2)
            self.payment_choice_buttons.append(button)
        summary_layout.addLayout(choices)
        summary_layout.addSpacing(2)

        fin_frame = QFrame()
        fin_frame.setObjectName("insetPanel")
        fin_layout = QVBoxLayout(fin_frame)

        self.lbl_subtotal = QLabel("Subtotal: Rs. 0.00")
        set_tone(self.lbl_subtotal, "primary", "bold")

        discount_row = QHBoxLayout()
        discount_row.addWidget(QLabel("Discount:"))
        self.spn_discount = QDoubleSpinBox()
        self.spn_discount.setRange(0.0, 100000.0)
        self.spn_discount.setPrefix("Rs. ")
        self.spn_discount.setDecimals(2)
        self.spn_discount.setAccessibleName("Discount amount")
        self.spn_discount.valueChanged.connect(self.refresh_payment_totals)
        discount_row.addWidget(self.spn_discount)

        cash_row = QHBoxLayout()
        self.lbl_cash_received = QLabel("Cash received:")
        cash_row.addWidget(self.lbl_cash_received)
        self.spn_cash_received = QDoubleSpinBox()
        self.spn_cash_received.setRange(0.0, 1000000.0)
        self.spn_cash_received.setPrefix("Rs. ")
        self.spn_cash_received.setDecimals(2)
        self.spn_cash_received.setAccessibleName("Cash received")
        self.spn_cash_received.valueChanged.connect(self.refresh_payment_totals)
        cash_row.addWidget(self.spn_cash_received)
        self._cash_amount_row = cash_row

        self.lbl_total = QLabel("Total: Rs. 0.00")
        self.lbl_total.setObjectName("posTotal")
        self.lbl_total.setWordWrap(True)

        self.lbl_tax = QLabel("Tax: Rs. 0.00")
        set_tone(self.lbl_tax, "secondary", "bold")

        self.lbl_change = QLabel("Change: Rs. 0.00")
        self.lbl_change.setObjectName("changeDue")
        set_tone(self.lbl_change, "success", "bold")

        fin_layout.addWidget(self.lbl_subtotal)
        fin_layout.addLayout(discount_row)
        self.discount_breakdown = QLabel()
        self.discount_breakdown.setWordWrap(True)
        fin_layout.addWidget(self.discount_breakdown)
        self.chk_exact_cash = QCheckBox("Exact Cash")
        self.chk_exact_cash.setChecked(True)
        self.chk_exact_cash.setToolTip("The customer pays exactly the amount due")
        self.chk_exact_cash.toggled.connect(self._on_payment_method_changed)
        fin_layout.addSpacing(8)
        fin_layout.addWidget(self.lbl_tax)

        # Cash received sits with Total, Change and Complete Sale, outside the
        # scrolling summary, so a cashier never scrolls to type the cash handed
        # over on a short laptop screen.
        self.cash_entry = QWidget()
        self.cash_entry.setObjectName("cashEntry")
        self.cash_entry_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.cash_entry)
        self.cash_entry_layout.setContentsMargins(0, 0, 0, 0)
        self.cash_entry_layout.setSpacing(8)
        self.cash_entry_layout.addWidget(self.chk_exact_cash)
        self.cash_entry_layout.addStretch(1)
        self.cash_entry_layout.addLayout(cash_row)
        # The cash row's width depends on the label, the text size and the
        # platform style, so it is re-fitted whenever the space changes.
        self.cash_entry.installEventFilter(self)
        summary_layout.addWidget(fin_frame)
        self.lbl_checkout_state = QLabel()
        self.lbl_checkout_state.setWordWrap(True)
        self.lbl_checkout_state.hide()
        summary_layout.addWidget(self.lbl_checkout_state)
        self.last_sale_frame = QFrame()
        last_sale_layout = QVBoxLayout(self.last_sale_frame)
        self.lbl_last_sale = QLabel()
        self.lbl_last_sale.setWordWrap(True)
        last_sale_layout.addWidget(self.lbl_last_sale)
        self.btn_reprint = QPushButton("Reprint Last Receipt")
        self.btn_reprint.clicked.connect(self._reprint_last_sale)
        last_sale_layout.addWidget(self.btn_reprint)
        self.btn_whatsapp = QPushButton("Send on WhatsApp")
        self.btn_whatsapp.setToolTip("Opens WhatsApp with the receipt. Check it there, then press send.")
        self.btn_whatsapp.setAccessibleName("Send last receipt on WhatsApp")
        self.btn_whatsapp.clicked.connect(lambda: self._send_whatsapp_receipt())
        last_sale_layout.addWidget(self.btn_whatsapp)
        self.last_sale_frame.hide()
        summary_layout.addWidget(self.last_sale_frame)
        summary_layout.addStretch()
        right_layout.addWidget(summary_scroll, 1)

        self.btn_checkout = QPushButton("Complete Sale (F12)")
        self.btn_checkout.setObjectName("primaryButton")
        self.btn_checkout.setAccessibleName("Complete sale")
        self.btn_checkout.setToolTip("Complete this sale (F10 or F12)")
        self.btn_checkout.setMinimumHeight(44)
        self.btn_checkout.clicked.connect(self.on_checkout)

        self.btn_clear = QPushButton("Clear Sale")
        self.btn_clear.setToolTip("Clear the sale (Ctrl+Delete)")
        self.btn_clear.clicked.connect(self.on_clear_cart_requested)

        right_layout.addWidget(self.cash_entry)
        right_layout.addWidget(self.lbl_total)
        right_layout.addWidget(self.lbl_change)
        self.checkout_row = QBoxLayout(QBoxLayout.Direction.BottomToTop)
        self.checkout_row.setSpacing(8)
        self.checkout_row.addWidget(self.btn_clear)
        self.checkout_row.addWidget(self.btn_checkout, 1)
        right_layout.addLayout(self.checkout_row)

        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self.left_scroll, 65)
        body.addWidget(right_card, 35)
        layout.addLayout(body, 1)
        # Invoice arithmetic precedes tender selection, matching the reference.
        summary_layout.removeWidget(fin_frame)
        summary_layout.insertWidget(2, fin_frame)
        self._reference_fin_layout = fin_layout
        self._reference_summary_layout = summary_layout
        self._reference_right_layout = right_layout
        self._reference_right_card = right_card
        self._reference_payment_label = payment_label
        self._reference_wide = None
        self._reference_columns = None
        self._reference_compact_context = None
        self._reference_short = False
        self._cart_price_inline = None

        for button, name in ((self.btn_customer_focus, "customers"),
                             (self.btn_hold, "hold"), (self.btn_recall, "resume"),
                             (self.btn_reprint, "print"), (self.btn_clear, "returns")):
            button.setIcon(icon(name))
        self.btn_checkout.setIcon(icon("check", "#FFFFFF"))
        self.search_icon_action = self.txt_search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.customer_icon_action = self.txt_customer.addAction(icon("customers"), QLineEdit.LeadingPosition)
        for button, name in zip(self.payment_choice_buttons, ("cash", "card", "cash", "cash", "customers")):
            button.setIcon(icon(name, ThemeTokens.ACCENT))
            button.setIconSize(QSize(18, 18))
        self.toast = Toast(self)
        self.session.cash_session_changed.connect(self._apply_cash_shift)
        self.setup_hotkeys()
        self._on_payment_method_changed()
        self._refresh_shift_state()
        self.refresh_cart_display()
        self._restore_pending_checkout()
        ThemeManager.events.changed.connect(self._resize_cart_controls)
        self._resize_cart_controls()

    def resizeEvent(self, event):
        # Do not allow shortcut labels to compress the search field on small
        # pharmacy screens or with larger Windows text scaling.
        compact = event.size().width() < 850
        if hasattr(self, "btn_customer_focus"):
            self.btn_customer_focus.setText("Customer" if compact else "Customer (F2)")
            self.btn_hold.setText("Hold" if compact else "Hold Sale (F5)")
            self.btn_recall.setText("Resume" if compact else "Resume Sale (F6)")
            self.btn_customer_focus.setToolTip("Find customer (F2)")
        self._reflow_reference_layout()
        # Child widths settle after this event; reflow once more with them.
        QTimer.singleShot(0, self, self._reflow_reference_layout)
        super().resizeEvent(event)

    def _reflow_reference_layout(self):
        if not hasattr(self, "_reference_right_card"):
            return
        scale = ThemeManager.get_font_scale()
        compact_context = self.height() < 600 or self.width() < 850 or scale >= 1.5
        if compact_context != self._reference_compact_context:
            self._reference_compact_context = compact_context
            self.context_row.removeWidget(self.customer_card)
            self._reference_summary_layout.removeWidget(self.customer_card)
            if compact_context:
                self._reference_summary_layout.insertWidget(0, self.customer_card)
            else:
                self.context_row.insertWidget(0, self.customer_card, 2)
        short = self.height() < LayoutMetrics.POS_SHORT_HEIGHT or scale >= 1.25
        self._reference_short = short
        # On short screens an empty results card only takes rows from the cart.
        self.results_card.setVisible(self._results_card_wanted())
        self.lbl_customer_prompt.setVisible(not short)
        self.lbl_summary_title.setVisible(not short)
        self.customer_entry_row.setDirection(
            QBoxLayout.Direction.LeftToRight if self.customer_card.width() >= 340
            else QBoxLayout.Direction.TopToBottom)
        self._update_cash_label()
        # Short screens: Clear Sale sits beside Complete Sale instead of below it.
        self.checkout_row.setDirection(
            QBoxLayout.Direction.LeftToRight if short else QBoxLayout.Direction.BottomToTop)
        self.btn_clear.setText("Clear" if short else "Clear Sale")
        for button in self.payment_choice_buttons:
            button.set_compact(short)
        wide = self.width() >= 1000 and self.height() >= 610 and scale <= 1.1
        self.search_toolbar.setDirection(QBoxLayout.Direction.LeftToRight if self.width() >= 950 else QBoxLayout.Direction.TopToBottom)
        self.context_row.setDirection(QBoxLayout.Direction.LeftToRight)
        columns = 5 if self._reference_right_card.width() >= 380 and scale <= 1.1 else 3
        if columns != self._reference_columns:
            self._reference_columns = columns
            for index, button in enumerate(self.payment_choice_buttons):
                self.payment_choices_layout.removeWidget(button)
                self.payment_choices_layout.addWidget(button, index // columns, index % columns)
            for column in range(5):
                self.payment_choices_layout.setColumnStretch(column, 1 if column < columns else 0)
        # The final amount must stay with checkout at every window size,
        # including when the operator scrolls through the payment details.
        self._reference_wide = wide
        self.lbl_shortcuts.setText(
            "F1 Medicine · F2 Customer · F7 Cart · F12 Checkout" if wide else "F1 Search · F12 Sale"
        )
        # A narrow cart gives its width to medicine names; the unit price then
        # moves under the name instead of having its own column.
        # Measured on the always-visible work area: the cart table itself is
        # hidden while empty and reports a stale width.
        price_inline = self.left_scroll.viewport().width() - 40 < 620
        if price_inline != self._cart_price_inline:
            self._cart_price_inline = price_inline
            self.cart_table.setColumnHidden(2, price_inline)
            if self.session.active_cart:
                self.refresh_cart_display()

    def _results_card_wanted(self):
        searching = bool(self.search_results_data) or self.search_table.isVisibleTo(self)
        return searching or not (self._reference_compact_context or self._reference_short)

    def _resize_cart_controls(self):
        self._reflow_reference_layout()
        for button, name in ((self.btn_customer_focus, "customers"), (self.btn_hold, "hold"),
                             (self.btn_recall, "resume"), (self.btn_reprint, "print"),
                             (self.btn_toolbar_reprint, "print"), (self.btn_clear, "returns")):
            button.setIcon(icon(name, ThemeTokens.TEXT_PRIMARY))
        self.search_icon_action.setIcon(icon("search", ThemeTokens.TEXT_PRIMARY))
        self.customer_icon_action.setIcon(icon("customers", ThemeTokens.TEXT_PRIMARY))
        for row in range(self.cart_table.rowCount()):
            combo = self.cart_table.cellWidget(row, 6)
            if combo:
                combo.ensurePolished()
                self.cart_table.setRowHeight(row, max(58, combo.sizeHint().height() + 8))
        self.cust_table.resizeRowsToContents()

    def on_screen_show(self):
        self._refresh_shift_state()
        self._restore_pending_checkout()
        self.txt_search.setFocus()

    def setup_hotkeys(self):
        self.sc_f1 = QShortcut(QKeySequence("F1"), self, activated=self.txt_search.setFocus)
        self.sc_f2 = QShortcut(QKeySequence("F2"), self, activated=self.txt_customer.setFocus)
        self.sc_f3 = QShortcut(QKeySequence("F3"), self, activated=self.spn_discount.setFocus)
        self.sc_f4 = QShortcut(QKeySequence("F4"), self, activated=self.toggle_pay_method)
        self.sc_f5 = QShortcut(QKeySequence("F5"), self, activated=self.on_hold_sale)
        self.sc_f6 = QShortcut(QKeySequence("F6"), self, activated=self.on_recall_sale)
        self.sc_f7 = QShortcut(QKeySequence("F7"), self, activated=self._focus_cart)
        self.sc_f10 = QShortcut(QKeySequence("F10"), self, activated=self.on_checkout)
        self.sc_f12 = QShortcut(QKeySequence("F12"), self, activated=self.on_checkout)
        self.sc_esc = QShortcut(QKeySequence("Esc"), self, activated=self._on_escape)
        self.sc_clear = QShortcut(
            QKeySequence("Ctrl+Delete"), self, activated=self.on_clear_cart_requested
        )

        for shortcut in (self.sc_f4, self.sc_f5, self.sc_f6, self.sc_f10, self.sc_f12, self.sc_clear):
            shortcut.setAutoRepeat(False)

    def _focus_cart(self):
        if self.cart_table.rowCount():
            self.cart_table.setFocus()
            if self.cart_table.currentRow() < 0:
                self.cart_table.selectRow(0)

    def _current_employee_id(self) -> int | None:
        user = self.session.current_user
        return int(user["id"]) if user and user.get("id") is not None else None

    def _apply_cash_shift(self, session):
        self._shift_revision += 1
        self._cash_shift_open = bool(session)
        self.shift_banner.setVisible(not self._cash_shift_open)

    def _refresh_shift_state(self) -> bool:
        employee_id = self._current_employee_id()
        if employee_id is None:
            return False
        revision = self._shift_revision
        def loaded(payload):
            if self._current_employee_id() != employee_id:
                return
            shift, self._tax_rate, self._government_rate, self._owner_rate = payload
            if self._shift_revision == revision:
                self.session.set_cash_session(shift)
            self._tax_ready = True
            self.refresh_cart_display()
        self._tasks.run_latest(
            "counter-state",
            lambda: (_POS_CONTROLLER.active_session(employee_id), float(_POS_CONTROLLER.tax_rate()), _POS_CONTROLLER.government_discount_percent(), _POS_CONTROLLER.owner_discount_percent()),
            loaded,
            lambda _details: self._set_checkout_notice("Could not check shift and tax settings. Try opening New Sale again.", "danger"),
        )
        return self._cash_shift_open

    def _start_shift_from_pos(self):
        from ui.screens.cash_session_screen import OpenSessionDialog

        dialog = OpenSessionDialog(self._current_employee_id(), parent=self)
        if dialog.exec() == QDialog.Accepted:
            self._refresh_shift_state()
            self.txt_search.setFocus()

    def _set_search_feedback(self, text: str = "", tone: str = "muted"):
        self.lbl_search_feedback.setText(text)
        self.lbl_search_feedback.setVisible(bool(text))
        if text:
            set_tone(self.lbl_search_feedback, tone, "semibold" if tone == "danger" else None)

    def _on_escape(self):
        if self.search_table.isVisible():
            self.hide_search_table()
        elif self.txt_search.hasFocus():
            self.txt_search.clear()
            self.txt_search.clearFocus()

    def _select_payment_method(self, index):
        # Programmatic combo changes remain possible while it is hidden, so
        # refuse tile changes during an unresolved financial request.
        if self.session.pending_checkout or self._checkout_in_progress:
            return
        self.cmb_pay_method.setCurrentIndex(index)
        self._on_payment_method_changed()

    def _on_payment_method_changed(self, *_):
        selected = self.cmb_pay_method.currentIndex()
        for index, button in enumerate(getattr(self, "payment_choice_buttons", [])):
            button.setChecked(index == selected)
        is_cash = (
            self.cmb_pay_method.currentData() or self.cmb_pay_method.currentText()
        ) == "Cash"
        exact = self.chk_exact_cash.isChecked()
        self.spn_cash_received.setEnabled(is_cash and not exact)
        self.lbl_cash_received.setEnabled(is_cash)
        self.spn_cash_received.setVisible(is_cash and not exact)
        # Exact Cash and the cash label live in cash_entry; with Exact Cash
        # ticked the label confirms the amount being taken.
        self.cash_entry.setVisible(is_cash)
        self.lbl_change.setVisible(is_cash)
        self.btn_add_customer.setVisible(True)
        if not is_cash and self.spn_cash_received.value() != 0.0:
            self.spn_cash_received.setValue(0.0)
        self.spn_cash_received.setToolTip(
            "Untick Exact Cash and enter the amount handed over to calculate change."
            if is_cash
            else "Cash received is only used for cash payments."
        )

        self.refresh_payment_totals()

    def toggle_pay_method(self):
        index = (self.cmb_pay_method.currentIndex() + 1) % self.cmb_pay_method.count()
        self.cmb_pay_method.setCurrentIndex(index)

    def on_search_text_changed(self, text: str):
        self.search_timer.stop()
        self._tasks.invalidate("product-search")
        self._search_term = None
        self.hide_search_table(clear_feedback=True)
        term = text.strip()
        if not term:
            return
        # Timing must never select medicine: EAN-8 can prefix EAN-13. Only a
        # completed scanner terminator (Return) or explicit result adds stock.
        self.search_timer.start(150)

    def perform_live_search(self):
        term = self.txt_search.text().strip()
        if not term:
            self.hide_search_table(clear_feedback=True)
            return

        self._set_search_feedback("Finding products…")
        self._tasks.run_latest(
            "product-search", lambda: _POS_CONTROLLER.search_products(term),
            lambda results: self._apply_product_search(term, results),
            lambda _details: self._set_search_feedback("Could not search stock. Try again.", "danger"),
        )

    def _apply_product_search(self, term, results, add_single=False):
        if self.txt_search.text().strip() != term or self.session.pending_checkout:
            return
        self._search_term = term
        if not results:
            self.hide_search_table()
            self._set_search_feedback("Checking medicine list…")
            def lookup():
                # Same formula and strength in stock are offered for the
                # cashier to choose; nothing is substituted automatically.
                try:
                    alternatives = _POS_CONTROLLER.same_salt_alternatives(term)
                except Exception:  # e.g. a counter whose main computer lacks the lookup
                    get_logger("PharmaKhaatoPOS").warning("Same-salt lookup unavailable", exc_info=True)
                    alternatives = []
                return alternatives, (None if alternatives else _POS_CONTROLLER.catalog_matches(term))
            def explain(payload):
                if self.txt_search.text().strip() != term or self.session.pending_checkout:
                    return
                alternatives, matches = payload
                if alternatives:
                    self._set_search_feedback("No stock. Same salt and strength in stock: choose one to add it.", "warning")
                    self.search_results_data = list(alternatives)
                    self.search_catalog_model.update_data(alternatives)
                    self.show_search_table()
                    self.search_table.selectRow(0)
                    return
                self._set_search_feedback(
                    "Medicine found, but no stock is available for sale. Check Stock & Products for stock, expiry or blocked batches."
                    if matches else "Medicine not found. Check the spelling or barcode, or ask the owner to add it in Stock & Products.", "warning")
            self._tasks.run_latest("product-search", lookup, explain,
                                   lambda _e: self._set_search_feedback("Could not check the medicine list. Try again.", "danger"))
            return
        if add_single and len(results) == 1:
            self._add_result_tuple_to_cart(results[0])
            return
        self._set_search_feedback("Choose a lot and price. Earliest expiry is listed first." if len(results) > 1 else "")
        self.search_results_data = list(results)
        self.search_catalog_model.update_data(results)
        self.show_search_table()
        self.search_table.selectRow(0)

    def on_search_submit(self):
        if self.session.pending_checkout:
            return
        self.search_timer.stop()
        term = self.txt_search.text().strip()
        if not term:
            self.hide_search_table(clear_feedback=True)
            return

        if (self._search_term == term and self.search_table.isVisible()
                and self.search_table.rowCount() > 0):
            row = max(0, self.search_table.currentRow())
            self.add_product_from_search_table(row)
            return

        # Empty the scanner buffer at its terminator, not at an asynchronous
        # lookup result. Several fast scans must each survive a slow disk read.
        self.txt_search.clear()
        self._submitted_terms.append((term, self._sale_generation, self._current_employee_id()))
        self._resolve_next_submitted_term()

    def _resolve_next_submitted_term(self):
        if self._product_submit_active or not self._submitted_terms:
            return
        term, generation, employee_id = self._submitted_terms.pop(0)
        self._product_submit_active = True
        self._set_search_feedback("Finding scanned product…")
        def resolve():
            return _POS_CONTROLLER.search_products(term)
        def complete(results):
            self._product_submit_active = False
            if (generation == self._sale_generation and employee_id == self._current_employee_id()
                    and not self.session.pending_checkout):
                if len(results or []) == 1:
                    self._add_result_tuple_to_cart(results[0], clear_search=False)
                    self._set_search_feedback()
                elif not self.txt_search.text():
                    self.txt_search.blockSignals(True)
                    self.txt_search.setText(term)
                    self.txt_search.blockSignals(False)
                    self._apply_product_search(term, results)
            self._resolve_next_submitted_term()
        def failed(_details):
            self._product_submit_active = False
            self._set_search_feedback(f"Could not find {term}. Scan again.", "danger")
            self._resolve_next_submitted_term()
        self._tasks.run(resolve, complete, failed)

    def _add_result_tuple_to_cart(self, result, clear_search=True):
        if self.session.pending_checkout:
            return
        product_id, product_name, price, batch_id, batch_qty, batch_expiry = result[:6]
        metadata = result[6] if len(result) > 6 else {}
        if metadata.get("requires_prescription"):
            self._set_search_feedback("Prescription verification is not configured. This medicine cannot be sold yet.", "warning")
            return
        product = {
            "prod_id": product_id,
            "name": product_name,
            "price": float(price),
            "batch_id": batch_id,
            "expiry_date": str(batch_expiry or ""),
            "stock": batch_qty,
            "base_stock": metadata.get("base_stock", batch_qty),
            "unit_code": metadata.get("unit_code", "base"),
            "unit_label": metadata.get("unit_label", "unit"),
            "unit_multiplier": metadata.get("unit_multiplier", 1),
            "units": metadata.get("units", []),
            "lot_number": metadata.get("lot_number", ""),
            "requires_prescription": metadata.get("requires_prescription", False),
        }
        self.session.add_to_cart(product, qty=1)
        if clear_search:
            self.txt_search.clear()
            self.hide_search_table(clear_feedback=True)
        self.refresh_cart_display()
        self.txt_search.setFocus()

    def on_search_input_arrow_down(self) -> bool:
        if self.search_table.isVisible() and self.search_table.rowCount() > 0:
            self.search_table.setFocus()
            self.search_table.selectRow(0)
            return True
        return False

    def hide_search_table(self, clear_feedback: bool = False):
        self.search_results_data = []
        self.search_table.setMinimumHeight(0)
        self.search_table.setMaximumHeight(0)
        self.search_table.hide()
        self.lbl_result_empty.show()
        self.results_card.setVisible(self._results_card_wanted())
        if clear_feedback:
            self._set_search_feedback()

    def show_search_table(self):
        self.results_card.show()
        self.lbl_result_empty.hide()
        self.search_table.setMinimumHeight(140)
        self.search_table.setMaximumHeight(140)
        self.search_table.show()

    def add_product_from_search_table(self, row: int):
        if 0 <= row < len(self.search_results_data):
            self._add_result_tuple_to_cart(self.search_results_data[row])

    def on_search_table_double_clicked(self, index):
        self.add_product_from_search_table(index.row())

    def on_cart_cell_changed(self, item):
        if self.session.pending_checkout:
            self.refresh_cart_display()
            return
        if item.column() != 3:
            return
        try:
            self.session.update_cart_qty(item.row(), int(item.text()))
            self.refresh_cart_display()
        except ValueError:
            self.toast.show_message("Enter a whole number for quantity.", ToastType.WARNING)
            self.refresh_cart_display()

    def on_cart_qty_delta(self, row: int, delta: int):
        if self.session.pending_checkout:
            return
        if 0 <= row < len(self.session.active_cart):
            current = self.session.active_cart[row]["qty"]
            self.session.update_cart_qty(row, current + delta)
            self.refresh_cart_display()
            if 0 <= row < self.cart_table.rowCount():
                self.cart_table.selectRow(row)

    def on_cust_text_changed(self, text: str):
        self.cust_search_timer.stop()
        self._tasks.invalidate("customer-search")
        self._customer_search_term = None
        self.selected_customer_cnic = None
        self.is_customer_verified = False
        self.refresh_payment_totals()
        self.cust_search_data = []
        self.cust_table.hide()
        self.lbl_cust_status.setText("Choose a customer from the results" if text.strip() else "Walk-in customer")
        set_tone(self.lbl_cust_status, "muted")
        value = text.strip()
        if not value:
            self.cust_table.hide()
            self.cust_search_data = []
            self.selected_customer_cnic = None
            self.is_customer_verified = False
            self.lbl_cust_status.setText("Walk-in customer")
            set_tone(self.lbl_cust_status, "muted")
            return
        self.cust_search_timer.start(120)

    def _focus_customer_results(self):
        if not self.cust_table.isVisible() or not self.cust_search_data:
            return False
        self.cust_table.setFocus()
        self.cust_table.selectRow(0)
        return True

    def perform_customer_search(self):
        value = self.txt_customer.text().strip()
        if not value:
            self.cust_table.hide()
            return

        self._tasks.run_latest(
            "customer-search", lambda: _POS_CONTROLLER.search_customers(value),
            lambda customers: self._apply_customer_search(value, customers),
            lambda _details: self.lbl_cust_status.setText("Could not search customers. Try again."),
        )

    def _apply_customer_search(self, value, customers):
        if self.txt_customer.text().strip() != value or self.session.pending_checkout:
            return
        self._customer_search_term = value
        if not customers:
            self.cust_table.hide()
            self.cust_search_data = []
            self.selected_customer_cnic = None
            self.is_customer_verified = False
            self.lbl_cust_status.setText(
                "Customer not found. Use Add Customer to create an account."
            )
            set_tone(self.lbl_cust_status, "danger", "semibold")
            return

        self.cust_search_data = customers
        self.cust_table.setRowCount(len(customers))
        for row, item in enumerate(customers):
            _ref, first_name, last_name, phone, city = item
            name = f"{first_name} {last_name}".strip()
            details = " · ".join(str(value) for value in (phone, city) if value)
            cell = QTableWidgetItem(name + ("\n" + details if details else ""))
            cell.setToolTip(cell.text())
            self.cust_table.setItem(row, 0, cell)
        self.cust_table.resizeRowsToContents()

        self.cust_table.show()
        self.cust_table.selectRow(0)

    def on_cust_table_double_clicked(self, index):
        row = index.row() if hasattr(index, "row") else int(index)
        if 0 <= row < len(self.cust_search_data):
            cnic, first_name, last_name, _email, _city = self.cust_search_data[row]
            self.selected_customer_cnic = cnic
            self.is_customer_verified = True
            self.refresh_payment_totals()
            self.txt_customer.blockSignals(True)
            self.txt_customer.setText(f"{first_name} {last_name}".strip())
            self.txt_customer.blockSignals(False)
            self.cust_table.hide()
            self.txt_search.setFocus()
            self.lbl_cust_status.setText(
                f"{first_name} {last_name}".strip() + " • Checking balance…"
            )
            set_tone(self.lbl_cust_status, "accent", "bold")
            def loaded(debt):
                if self.selected_customer_cnic == cnic:
                    self.lbl_cust_status.setText(f"{first_name} {last_name}".strip() + f" • Due: Rs. {float(debt):,.2f}")
            self._tasks.run_latest("customer-balance", lambda: _POS_CONTROLLER.customer_total_debt(cnic), loaded,
                                   lambda _details: self.lbl_cust_status.setText("Customer selected. Balance unavailable."))

    def on_customer_lookup(self):
        self.cust_search_timer.stop()
        if self.is_customer_verified and self.selected_customer_cnic:
            return
        value = self.txt_customer.text().strip()
        if not value:
            self.selected_customer_cnic = None
            self.is_customer_verified = False
            self.lbl_cust_status.setText("Walk-in customer")
            set_tone(self.lbl_cust_status, "muted")
            return

        if (self._customer_search_term == value and self.cust_table.isVisible()
                and self.cust_table.rowCount() > 0):
            row = max(0, self.cust_table.currentRow())
            self.on_cust_table_double_clicked(self.cust_table.model().index(row, 0))
            return

        self.perform_customer_search()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is getattr(self, "cash_entry", None):
            self._update_cash_label()
        elif watched is self.cust_table and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.on_cust_table_double_clicked(self.cust_table.model().index(self.cust_table.currentRow(), 0))
                return True
            if event.key() == Qt.Key_Escape:
                self.cust_table.hide()
                self.txt_customer.setFocus()
                return True
        return super().eventFilter(watched, event)

    def _quick_add_customer(self):
        from ui.screens.customer_screen import AddCustomerDialog
        dialog = AddCustomerDialog(self, initial_name=self.txt_customer.text().strip())
        if dialog.exec() != QDialog.Accepted:
            return
        customer_id = getattr(dialog, "created_customer_id", None)
        if not customer_id:
            return
        name = getattr(dialog, "created_customer_name", "Customer")
        self.txt_customer.blockSignals(True)
        self.txt_customer.setText(name)
        self.txt_customer.blockSignals(False)
        self.selected_customer_cnic = customer_id
        self.is_customer_verified = True
        self.refresh_payment_totals()
        self.cust_table.hide()
        self.lbl_cust_status.setText(name + " • New customer")

    def refresh_cart_display(self):
        self.cart_table.blockSignals(True)
        self.cart_table.setRowCount(len(self.session.active_cart))

        for row, item in enumerate(self.session.active_cart):
            details = []
            if self._cart_price_inline:
                details.append(f"Rs. {float(item['price']):.2f} each")
            details.append("Exp " + str(item.get("expiry_date") or "Review"))
            if item.get("lot_number"):
                details.append("Lot " + str(item["lot_number"]))
            details.append(f"{item.get('stock', '—')} available")
            name_item = QTableWidgetItem(str(item["name"]) + "\n" + "  ·  ".join(details))
            name_item.setToolTip(str(item["name"]) + "\n" + "\n".join(details))
            self.cart_table.setItem(row, 0, name_item)
            # Lot-specific rows are revalidated by the authoritative checkout.
            expiry_item = QTableWidgetItem(str(item.get("expiry_date") or "Review"))
            expiry_item.setToolTip("Selected lot expiry; stock and price are rechecked at checkout.")
            self.cart_table.setItem(row, 1, expiry_item)
            self.cart_table.setItem(
                row, 2, QTableWidgetItem(f"Rs. {float(item['price']):.2f}")
            )
            self.cart_table.setItem(row, 3, QTableWidgetItem(str(item["qty"])))
            stepper = QWidget()
            stepper_layout = QHBoxLayout(stepper)
            stepper_layout.setContentsMargins(2, 2, 2, 2)
            stepper_layout.setSpacing(3)
            for label, delta in (("−", -1), ("+", 1)):
                button = QPushButton(label)
                button.setObjectName("quantityStep")
                button.setAccessibleName(("Decrease " if delta < 0 else "Increase ") + str(item["name"]) + " quantity")
                button.clicked.connect(lambda _checked=False, row=row, delta=delta: self.on_cart_qty_delta(row, delta))
                stepper_layout.addWidget(button)
                if delta == -1:
                    quantity = QLabel(str(item["qty"]))
                    quantity.setAlignment(Qt.AlignCenter)
                    stepper_layout.addWidget(quantity, 1)
            stepper.setMinimumWidth(88)
            self.cart_table.setCellWidget(row, 3, stepper)
            self.cart_table.setItem(
                row, 4, QTableWidgetItem(f"Rs. {float(item['subtotal']):.2f}")
            )
            self.cart_table.setItem(
                row, 5, QTableWidgetItem(str(item.get("stock", "-")))
            )
            for column in (0, 1, 2, 4, 5):
                cell = self.cart_table.item(row, column)
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            units = item.get("units") or [{"code": item.get("unit_code", "base"),
                "label": item.get("unit_label", "unit"), "multiplier": item.get("unit_multiplier", 1),
                "price": item["price"]}]
            combo = QComboBox()
            combo.setAccessibleName(f"Selling unit for {item['name']}")
            for index, unit in enumerate(units):
                combo.addItem(_box_unit_label(str(unit["label"])), unit)
                combo.setItemData(index, str(unit["label"]), Qt.ItemDataRole.ToolTipRole)
            selected = next((i for i, unit in enumerate(units) if unit["code"] == item.get("unit_code", "base")), 0)
            combo.setToolTip(str(units[selected]["label"]))
            # Size the box to the whole chosen unit ("Strip (10)"), not the
            # longest one, so names keep the width; the open list still shows
            # every unit in full.
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setIconSize(QSize(0, 0))
            combo.setMinimumContentsLength(max(4, len(combo.itemText(selected))))
            if len(units) > 1:  # a single-unit box is disabled and never opens
                combo.view().setMinimumWidth(max(combo.fontMetrics().horizontalAdvance(combo.itemText(i))
                                                 for i in range(combo.count())) + 32)
            combo.setCurrentIndex(selected)
            combo.setEnabled(len(units) > 1 and not self.session.pending_checkout)
            combo.currentIndexChanged.connect(lambda _index, row=row, combo=combo: self._change_cart_unit(row, combo.currentData()))
            self.cart_table.setCellWidget(row, 6, combo)
            remove = QPushButton("×")
            remove.setObjectName("quantityStep")
            remove.setAccessibleName("Remove " + str(item["name"]) + " from sale")
            remove.setToolTip("Remove item")
            remove.clicked.connect(lambda _checked=False, row=row: self.remove_cart_row(row))
            self.cart_table.setCellWidget(row, 7, remove)
            combo.ensurePolished()
            self.cart_table.setRowHeight(row, max(58, self.cart_table.rowHeight(row), combo.sizeHint().height() + 8))

        self.cart_table.blockSignals(False)

        has_items = bool(self.session.active_cart)
        if has_items and getattr(self, "_notice_for_previous_sale", False):
            self._set_checkout_notice()
        self.lbl_cart_empty.setVisible(not has_items)
        self.cart_table.setVisible(has_items)
        self.lbl_cart_count.setText(f"{len(self.session.active_cart)} items")
        self.refresh_payment_totals()

    def refresh_payment_totals(self):
        """Update payment math without rebuilding cart editors on each keystroke."""
        subtotal = self.session.get_cart_subtotal()
        from pricing_discounts import discount_amounts
        government, owner = discount_amounts(subtotal, self._government_rate, self._owner_rate)
        self.discount_breakdown.setText(f"Government ({self._government_rate:g}%): Rs. {government:.2f}   Owner ({self._owner_rate:g}%): Rs. {owner:.2f}")
        # Shops without a standing discount should not read two zero lines on every sale.
        self.discount_breakdown.setVisible(bool(self._government_rate or self._owner_rate))
        self.session.discount_amount = float(government + owner + Decimal(str(self.spn_discount.value())))
        net_total = self.session.get_cart_total()

        tax_rate = self._tax_rate
        net_dec = max(Decimal("0"), Decimal(str(net_total))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        tax_dec = (net_dec * Decimal(str(tax_rate))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        tax_amount = float(tax_dec)
        total_with_tax = float(net_dec + tax_dec)
        self._displayed_total = total_with_tax

        cash_value = total_with_tax if self.chk_exact_cash.isChecked() else self.spn_cash_received.value()
        change_due = max(0.0, cash_value - total_with_tax) if cash_value > 0 else 0.0

        self.lbl_subtotal.setText(f"Subtotal: Rs. {subtotal:,.2f}")
        self.lbl_tax.setText(f"Tax ({tax_rate * 100:.2f}%): Rs. {tax_amount:,.2f}" if self._tax_ready else "Tax: checking settings…")
        self.lbl_total.setText(f"Total: Rs. {total_with_tax:,.2f}")
        shortfall = max(0.0, total_with_tax - cash_value)
        self._update_cash_label()
        partial = shortfall > 0 and cash_value > 0 and self.is_customer_verified and self.selected_customer_cnic
        self.lbl_change.setText(f"Add to customer dues: Rs. {shortfall:,.2f}" if partial else f"Short: Rs. {shortfall:,.2f}" if shortfall > 0 else f"Change: Rs. {change_due:,.2f}")
        # Short is an error; dues are a debt the customer agreed to; change is fine.
        set_tone(self.lbl_change, "warning" if partial else "danger" if shortfall > 0 else "success", "bold")
        if self._notice_shortfall is not None and (partial or round(shortfall, 2) != self._notice_shortfall):
            self._set_checkout_notice()  # the "Cash is short" notice no longer matches the bill

    def _update_cash_label(self):
        """Word the cash label and lay out the cash row for the space it has.

        Exact Cash, the cash label and the amount box share one line, using
        the longest wording that fits with every control at full size. When
        space is short the label drops to the bare amount, or (while typing
        cash) hides, since the Rs. box beside Exact Cash explains itself.
        Only if even that does not fit does the label take its own line.
        Measuring, rather than a fixed panel width, keeps the amount readable
        at any text size and with any platform's fonts.
        """
        if self.chk_exact_cash.isChecked():
            amount = f"Rs. {self._displayed_total:,.2f}"
            wordings = (f"Receiving exact cash: {amount}", f"Exact cash: {amount}", amount)
        else:
            wordings = ("Cash received:", "Received:", "")
        available = self.cash_entry.width()
        text = next((w for w in wordings if self._cash_row_width(w) <= available), None)
        direction = QBoxLayout.Direction.LeftToRight
        if text is None:
            text, direction = wordings[1], QBoxLayout.Direction.TopToBottom
        self.lbl_cash_received.setText(text)
        self.lbl_cash_received.setVisible(bool(text))
        if self.cash_entry_layout.direction() != direction:
            self.cash_entry_layout.setDirection(direction)

    def _cash_row_width(self, label_text):
        """Width Exact Cash, the cash label and the amount box need on one line."""
        widths = [self.chk_exact_cash.sizeHint().width()]
        if label_text:
            label = self.lbl_cash_received
            margins = label.contentsMargins()
            widths.append(label.fontMetrics().horizontalAdvance(label_text)
                          + 2 * label.margin() + margins.left() + margins.right())
        if not self.chk_exact_cash.isChecked():
            widths.append(self.spn_cash_received.minimumSizeHint().width())
        return sum(widths) + self.cash_entry_layout.spacing() + max(self._cash_amount_row.spacing(), 0)

    def _change_cart_unit(self, row, unit):
        if self.session.pending_checkout or not (0 <= row < len(self.session.active_cart)):
            return
        item = self.session.active_cart[row]
        item.update(unit_code=unit["code"], unit_label=unit["label"],
                    unit_multiplier=int(unit["multiplier"]), price=float(unit["price"]))
        item["subtotal"] = item["qty"] * item["price"]
        item["stock"] = int(item.get("base_stock", 0)) // item["unit_multiplier"]
        self.refresh_cart_display()

    def remove_cart_row(self, row: int):
        if self.session.pending_checkout:
            return
        self.session.remove_from_cart(row)
        self.refresh_cart_display()
        self.toast.show_message("Item removed", ToastType.INFO)

    def _reset_cart_state(self):
        self._sale_generation += 1
        self._submitted_terms.clear()
        self.session.clear_cart()
        self.spn_discount.setValue(0.0)
        self.spn_cash_received.setValue(0.0)
        self.chk_exact_cash.setChecked(True)
        self.cmb_pay_method.setCurrentIndex(0)
        self.txt_customer.clear()
        self.selected_customer_cnic = None
        self.is_customer_verified = False
        self.lbl_cust_status.setText("Walk-in customer")
        set_tone(self.lbl_cust_status, "muted")
        self.refresh_cart_display()

    def on_clear_cart_requested(self):
        if self.session.pending_checkout or self._checkout_in_progress:
            return
        if not self.session.active_cart:
            self.toast.show_message("There are no items to clear.", ToastType.INFO)
            return
        item_count = len(self.session.active_cart)
        self._cart_undo_cache = self._draft_snapshot()
        self._reset_cart_state()
        self.toast.show_message(
            f"Sale cleared ({item_count} item{'s' if item_count != 1 else ''} removed)",
            ToastType.INFO,
            duration_ms=4000,
            undo_callback=self._restore_cart_from_undo,
        )

    def on_clear_cart(self):
        if self.session.pending_checkout:
            return
        self._reset_cart_state()
        self.txt_search.setFocus()

    def _restore_cart_from_undo(self):
        if not self._cart_undo_cache:
            return
        if self.session.pending_checkout:
            return
        self._restore_draft(self._cart_undo_cache)
        self._cart_undo_cache = []
        self.refresh_cart_display()
        self.toast.show_message("Sale restored", ToastType.SUCCESS)

    def _draft_snapshot(self):
        return {
            "cart": copy.deepcopy(self.session.active_cart),
            "customer_id": self.selected_customer_cnic or "WALKIN",
            "customer_name": self.txt_customer.text(),
            "customer_verified": self.is_customer_verified,
            "selected_customer": {"id": self.selected_customer_cnic, "name": self.txt_customer.text()},
            "discount": self.spn_discount.value(),
            "payment_method": self.cmb_pay_method.currentData() or "Cash",
            "cash_received": None if self.chk_exact_cash.isChecked() else self.spn_cash_received.value(),
            "held_sale_id": self.session.held_sale_id,
        }

    def _restore_draft(self, draft):
        self.session.active_cart = copy.deepcopy(draft.get("cart", []))
        self.session.held_sale_id = draft.get("held_sale_id")
        self.spn_discount.setValue(float(draft.get("discount", 0)))
        index = self.cmb_pay_method.findData(draft.get("payment_method", "Cash"))
        self.cmb_pay_method.setCurrentIndex(max(0, index))
        received = draft.get("cash_received")
        self.chk_exact_cash.setChecked(received is None)
        self.spn_cash_received.setValue(float(received or 0))
        customer_id = draft.get("customer_id", "WALKIN")
        selected = draft.get("selected_customer") if isinstance(draft.get("selected_customer"), dict) else {}
        # Older holds kept only selected_customer. Never fall back to the customer's
        # database key or CNIC: the cashier sees a name or a neutral label.
        customer_name = str(draft.get("customer_name") or selected.get("name") or "").strip()
        self.txt_customer.blockSignals(True)
        self.txt_customer.setText(customer_name if customer_id != "WALKIN" else "")
        self.txt_customer.blockSignals(False)
        self.selected_customer_cnic = customer_id if customer_id != "WALKIN" else None
        self.is_customer_verified = bool(self.selected_customer_cnic)
        self.lbl_cust_status.setText(customer_name or ("Registered customer" if self.selected_customer_cnic else "Walk-in customer"))
        self.cust_table.hide()
        self.refresh_cart_display()

    def _set_checkout_notice(self, text="", tone="warning", *, previous_sale=False, shortfall=None):
        self._notice_for_previous_sale = previous_sale
        self._notice_shortfall = shortfall
        self.lbl_checkout_state.setText(text)
        self.lbl_checkout_state.setVisible(bool(text))
        set_tone(self.lbl_checkout_state, tone, "semibold")

    def _set_checkout_locked(self, locked):
        for control in (self.txt_search, self.txt_customer, self.cart_table,
                        self.spn_discount, self.cmb_pay_method, self.chk_exact_cash,
                        self.btn_clear, self.btn_hold, self.btn_recall,
                        self.btn_customer_focus, self.btn_add_customer,
                        *self.payment_choice_buttons):
            control.setEnabled(not locked)
        self.spn_cash_received.setEnabled(not locked and self.cmb_pay_method.currentData() == "Cash"
                                          and not self.chk_exact_cash.isChecked())
        self.sc_f3.setEnabled(not locked)
        self.sc_f4.setEnabled(not locked)
        self.sc_f5.setEnabled(not locked)
        self.sc_f6.setEnabled(not locked)

    def _restore_pending_checkout(self):
        pending = self.session.pending_checkout
        if not pending or self._checkout_in_progress:
            return
        self._set_checkout_locked(True)
        if pending.get("recovery_error"):
            self.btn_checkout.setEnabled(False)
            self._set_checkout_notice("We could not read this bill. Ask the owner to check the last saved sale before making another bill.", "danger")
            return
        self._restore_draft(pending["draft"])
        self.btn_checkout.setText("Check This Bill")
        self._pending_retry_ready = False
        self._set_checkout_notice("We need to check whether this bill was saved. Choose Check This Bill before taking payment again.")

    def on_hold_sale(self):
        if self.session.pending_checkout or self._checkout_in_progress:
            return
        if not self.session.active_cart:
            self.toast.show_message(
                "Add at least one item before holding the sale.", ToastType.WARNING
            )
            return

        self._hold_current_draft()

    def _hold_current_draft(self, after=None):
        if self._product_submit_active or self._submitted_terms:
            self._set_checkout_notice("Wait for the scanned products to finish loading before holding this bill.")
            return
        employee_id = self._current_employee_id()
        if employee_id is None:
            self._set_checkout_notice("Sign in again before completing the sale.", "danger")
            return
        draft = self._draft_snapshot()
        self._checkout_in_progress = True
        self._set_checkout_locked(True)
        self.btn_checkout.setEnabled(False)
        def complete(payload):
            self._checkout_in_progress = False
            self._set_checkout_locked(False)
            self.btn_checkout.setEnabled(True)
            if self._current_employee_id() != employee_id:
                return
            ok, result = payload
            if ok:
                self.on_clear_cart()
                self.toast.show_message("Sale held for later.", ToastType.SUCCESS)
                if after:
                    after()
            else:
                self.toast.show_message(f"Could not hold sale: {result}", ToastType.ERROR)
        self._tasks.run(
            lambda: _POS_CONTROLLER.hold_sale(draft["customer_id"], employee_id, draft["cart"], draft=draft),
            complete, lambda _details: complete((False, "Try again. The current bill has been kept.")),
        )

    def on_recall_sale(self):
        if self.session.pending_checkout or self._checkout_in_progress:
            return
        if self._product_submit_active or self._submitted_terms:
            self._set_checkout_notice("Wait for the scanned products to finish loading before resuming another bill.")
            return
        if self.session.active_cart:
            reply = QMessageBox.question(
                self, "Keep Current Sale", "Hold the current bill before resuming another sale?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._hold_current_draft(after=self._load_held_sales)
            return
        self._load_held_sales()

    def _load_held_sales(self):
        employee_id = self._current_employee_id()
        self._tasks.run(lambda: _POS_CONTROLLER.held_sales(employee_id), self._choose_held_sale,
                        lambda _details: self.toast.show_message("Could not load held sales. Try again.", ToastType.ERROR))

    def _choose_held_sale(self, held):
        if not held:
            self.toast.show_message("There are no held sales to resume.", ToastType.INFO)
            return

        if len(held) == 1 or not self.show_message_box:
            hold_id = held[-1][0]
        else:
            dialog = RecallSaleDialog(held, parent=self)
            if dialog.exec() != QDialog.Accepted or dialog.selected_hold_id is None:
                return
            hold_id = dialog.selected_hold_id

        self._checkout_in_progress = True
        self._set_checkout_locked(True)
        self.btn_checkout.setEnabled(False)
        employee_id = self._current_employee_id()
        def complete(payload):
            self._checkout_in_progress = False
            self._set_checkout_locked(False)
            self.btn_checkout.setEnabled(True)
            if self._current_employee_id() != employee_id:
                return
            ok, result = payload
            if ok and isinstance(result, dict) and "cart" in result:
                draft = copy.deepcopy(result.get("draft") or {})
                draft.update(cart=result["cart"], customer_id=result.get("customer_id", "WALKIN"), held_sale_id=hold_id)
                self._reset_cart_state()
                self._restore_draft(draft)
                self.toast.show_message("Held sale resumed. Check its quantities before completing.", ToastType.SUCCESS)
            else:
                self.toast.show_message(f"Could not resume sale: {result}", ToastType.ERROR)
            self.txt_search.setFocus()
        self._tasks.run(lambda: _POS_CONTROLLER.recall_sale(hold_id, employee_id), complete,
                        lambda _details: complete((False, "Try again.")))

    def on_checkout(self):
        if self._checkout_in_progress:
            return
        if self.session.pending_checkout:
            if self._pending_retry_ready:
                self._submit_pending_checkout()
            else:
                self._check_pending_checkout()
            return
        if self._product_submit_active or self._submitted_terms:
            self._set_checkout_notice("Wait for the scanned products to finish loading.")
            return
        if not self.session.active_cart:
            self.toast.show_message("Add at least one item before completing the sale.", ToastType.WARNING)
            return
        if not self._tax_ready:
            self._refresh_shift_state()
            self._set_checkout_notice("Checking tax settings. Try Complete Sale when the total is ready.")
            return
        employee_id = self._current_employee_id()
        if employee_id is None:
            self._set_checkout_notice("Sign in again before completing the sale.", "danger")
            return
        payment_method = self.cmb_pay_method.currentData() or "Cash"
        if payment_method == "Cash" and not self._cash_shift_open:
            if self.show_message_box:
                self._start_shift_from_pos()
            return
        discount = self.session.discount_amount
        subtotal = self.session.get_cart_subtotal()
        if discount > subtotal:
            self._set_checkout_notice("Discount cannot be greater than the sale subtotal.", "danger")
            return
        if payment_method == "Khatoo Credit" and not (self.selected_customer_cnic and self.is_customer_verified):
            self._set_checkout_notice("Choose a credit customer from the results or add a new customer.", "danger")
            self.txt_customer.setFocus()
            return
        cash_received = None
        if payment_method == "Cash" and not self.chk_exact_cash.isChecked():
            cash_received = self.spn_cash_received.value()
            amount_due = self._displayed_total
            if round(cash_received, 2) < round(amount_due, 2):
                if self.is_customer_verified and self.selected_customer_cnic and cash_received > 0:
                    answer = QMessageBox.question(self, "Add to customer dues",
                        f"Receive Rs. {cash_received:,.2f} cash and add Rs. {amount_due-cash_received:,.2f} to this customer’s dues?",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if answer != QMessageBox.Yes:
                        return
                    payment_method = "Cash + Khatoo"
                else:
                    self._set_checkout_notice(f"Cash is short by Rs. {amount_due-cash_received:,.2f}. Enter the cash received or use Exact Cash.",
                                              "danger", shortfall=round(amount_due - cash_received, 2))
                    self.spn_cash_received.setFocus()
                    return
        approval_token = None
        discount = self.spn_discount.value()
        user = SessionState.get_instance().current_user or {}
        owner = str(user.get("occupation") or "").strip().lower() in {"admin", "administrator"}
        # The checkout itself re-checks the role from the database; this only skips the dialog.
        if not owner and subtotal > 0 and discount / subtotal * 100 > _POS_CONTROLLER.discount_threshold_pct:
            from ui.widgets.manager_auth_modal import ManagerAuthModal
            dialog = ManagerAuthModal(discount, subtotal, parent=self, employee_id=employee_id)
            if dialog.exec() != QDialog.Accepted or not dialog.approval_token:
                self._set_checkout_notice("Manager approval is required for this discount.", "danger")
                return
            approval_token = dialog.approval_token
        draft = self._draft_snapshot()
        try:
            request = _POS_CONTROLLER.checkout_request(
                customer_id=self.selected_customer_cnic or "WALKIN", employee_id=employee_id,
                cart=copy.deepcopy(self.session.active_cart), discount=self.spn_discount.value(),
                payment_method=payment_method, total=self.session.get_cart_total(),
                cash_received=cash_received, held_sale_id=self.session.held_sale_id,
                manager_approval_token=approval_token,
                expected_total=self._displayed_total,
            )
            self.session.save_pending_checkout(request, draft)
        except Exception:
            self._set_checkout_notice("Could not save this bill safely. No checkout was submitted. Check available disk space and try again.", "danger")
            return
        self._submit_pending_checkout()

    def _submit_pending_checkout(self):
        pending = self.session.pending_checkout
        if not pending or pending.get("recovery_error"):
            return
        # The saved request is the only source for submission/retry. Edits to
        # widgets or a new login can never change the work already submitted.
        try:
            request = _POS_CONTROLLER.checkout_request(**copy.deepcopy(pending["request"]))
        except (TypeError, ValueError):
            self._set_checkout_notice("The saved bill could not be loaded. Ask the owner to check its sale status before continuing.", "danger")
            return
        self._checkout_in_progress = True
        self._pending_retry_ready = False
        self._set_checkout_locked(True)
        self.btn_checkout.setEnabled(False)
        self.btn_checkout.setText("Completing Sale…")
        self._set_checkout_notice("Saving this sale. Wait for its result before taking another payment.")
        self._tasks.run(
            lambda: _POS_CONTROLLER.process_checkout(request),
            lambda result: self._checkout_finished(request, result),
            lambda _details: self._checkout_unknown(request),
        )

    def _pending_is_current(self, request):
        current = (self.session.pending_checkout or {}).get("request", {})
        return (self._current_employee_id() == int(request.employee_id)
                and current.get("checkout_token") == request.checkout_token)

    def _checkout_finished(self, request, result):
        self._checkout_in_progress = False
        if not self._pending_is_current(request):
            return
        self.btn_checkout.setEnabled(True)
        if result.success:
            try:
                self.session.clear_pending_checkout(request.employee_id, request.checkout_token)
            except (OSError, ValueError):
                self._checkout_unknown(request)
                self._set_checkout_notice("The bill is saved, but the last step did not finish. Choose Check This Bill before making another bill.", "danger")
                return
            self._last_sale_id = result.purchase_id
            self.session.last_completed_sale = result.purchase_id
            self.btn_toolbar_reprint.setEnabled(True)
            total = float(getattr(result, "total", 0) or request.total * (1 + self._tax_rate))
            tender = request.payment_method if request.payment_method == "Cash + Khatoo" else (getattr(result, "payment_method", None) or request.payment_method)
            tender_label = {"Cash + Khatoo": "Cash + customer dues", "Khatoo Credit": "Pay Later"}.get(tender, tender)
            change = float(getattr(result, "change_due", 0) or 0)
            self.lbl_last_sale.setText(f"Previous receipt #{result.purchase_id} • Rs. {total:,.2f}\n{tender_label}" +
                                       (f" • Change: Rs. {change:,.2f}" if tender == "Cash" else ""))
            self.last_sale_frame.show()
            self._set_checkout_locked(False)
            self.on_clear_cart()
            self.btn_checkout.setText("Complete Sale (F12)")
            self._set_checkout_notice("Sale saved. Use Reprint Last Receipt if the printer needs another copy.", "success", previous_sale=True)
            self._load_last_receipt_status(result.purchase_id)
            if getattr(result,'receipt_status','SAVED')=='PRINT_PENDING':
                self._set_checkout_notice(f'Sale #{result.purchase_id} saved. Receipt not printed: check this printer and use Reprint Last Receipt.','warning', previous_sale=True)
            self._refresh_shift_state()
        elif getattr(result, "outcome", "unknown") in {"rejected", "failed", "cancelled"}:
            try:
                self.session.clear_pending_checkout(request.employee_id, request.checkout_token)
            except (OSError, ValueError):
                self._checkout_unknown(request)
                return
            self._set_checkout_locked(False)
            self.btn_checkout.setText("Complete Sale (F12)")
            self._set_checkout_notice(f"Sale was not saved: {result.message}", "danger")
        else:
            self._checkout_unknown(request)
        self.txt_search.setFocus()

    def _checkout_unknown(self, request):
        self._checkout_in_progress = False
        if not self._pending_is_current(request):
            return
        self._pending_retry_ready = False
        self._set_checkout_locked(True)
        self.btn_checkout.setEnabled(True)
        self.btn_checkout.setText("Check This Bill")
        self._set_checkout_notice("We could not confirm whether the bill was saved. Choose Check This Bill. Do not take payment again yet.", "danger")

    def _check_pending_checkout(self):
        pending = self.session.pending_checkout
        if not pending or pending.get("recovery_error"):
            return
        request = SimpleNamespace(**copy.deepcopy(pending["request"]))
        self._checkout_in_progress = True
        self.btn_checkout.setEnabled(False)
        self.btn_checkout.setText("Checking Sale…")
        def complete(result):
            self._checkout_in_progress = False
            if not self._pending_is_current(request):
                return
            if result is not None:
                self._checkout_finished(request, result)
            else:
                self._pending_retry_ready = True
                self.btn_checkout.setEnabled(True)
                self.btn_checkout.setText("Try This Bill Again")
                self._set_checkout_notice("This bill has not been saved. Choose Try This Bill Again to finish it.")
        self._tasks.run(lambda: _POS_CONTROLLER.lookup_checkout_result(request.checkout_token, request.employee_id),
                        complete, lambda _details: self._checkout_unknown(request))

    def _reprint_last_sale(self):
        if not self._last_sale_id:
            return
        purchase_id = self._last_sale_id
        self.btn_reprint.setEnabled(False)
        self.btn_toolbar_reprint.setEnabled(False)
        self.btn_reprint.setText("Printing…")
        def complete(payload):
            self.btn_reprint.setEnabled(True)
            self.btn_toolbar_reprint.setEnabled(True)
            self.btn_reprint.setText("Reprint Last Receipt")
            ok, message = payload
            self._set_checkout_notice(f"Sale #{purchase_id}: {message}", "success" if ok else "warning")
        self._tasks.run(lambda: _POS_CONTROLLER.reprint_receipt(purchase_id), complete,
                        lambda _details: complete((False, "Receipt could not be printed. The sale is already saved; retry printing.")))

    def _send_whatsapp_receipt(self, phone=None):
        """Open the shop's WhatsApp with the receipt; only on the cashier's click."""
        purchase_id = self._last_sale_id
        if not purchase_id:
            return
        self.btn_whatsapp.setEnabled(False)
        self.btn_whatsapp.setText("Preparing…")
        def done():
            self.btn_whatsapp.setEnabled(True)
            self.btn_whatsapp.setText("Send on WhatsApp")
        def complete(link):
            done()
            if self._last_sale_id != purchase_id:
                return
            if link.get("url"):
                QDesktopServices.openUrl(QUrl(link["url"]))
                self._set_checkout_notice(f"Sale #{purchase_id}: {link['reason']}", "success", previous_sale=True)
                return
            prompt = "Customer's mobile number, e.g. 0300 1234567:"
            if phone:
                prompt = "That is not a mobile number. " + prompt
            typed, ok = QInputDialog.getText(self, "Send on WhatsApp", prompt)
            if ok and typed.strip():
                self._send_whatsapp_receipt(typed.strip())
        def failed(_details):
            done()
            self._set_checkout_notice(f"Sale #{purchase_id}: the WhatsApp message could not be prepared. Try again.", "warning", previous_sale=True)
        self._tasks.run(lambda: _POS_CONTROLLER.whatsapp_receipt(purchase_id, phone), complete, failed)

    def _load_last_receipt_status(self, purchase_id):
        def complete(saved):
            if self._last_sale_id != purchase_id or self.session.active_cart:
                return
            if saved is None:
                self._set_checkout_notice(f"Previous receipt #{purchase_id}: print status unavailable.", previous_sale=True)
            elif saved.get("print_status") == "PRINT_PENDING":
                self._set_checkout_notice(f"Sale #{purchase_id} saved. Receipt not printed: check the printer and use Reprint Last Receipt.", previous_sale=True)
            elif saved.get("print_status") == "SENT_TO_PRINTER":
                self._set_checkout_notice(f"Sale #{purchase_id} saved. Receipt sent to the printer.", "success", previous_sale=True)
        self._tasks.run(lambda: _POS_CONTROLLER.receipt_for_sale(purchase_id), complete,
                        lambda _details: complete(None))
