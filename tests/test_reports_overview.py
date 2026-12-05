"""The owner overview on Reports."""


def test_overview_shows_dues_outstanding(owner, admin_emp_id, qtbot):
    from core import pos_service
    from core.customer_service import create_customer
    from ui.screens.reports_screen import ReportsScreen
    created = create_customer('Dues customer')
    assert created[0]
    ok, message = pos_service.confirm_sale(
        created[2], admin_emp_id,
        [{"prod_id": 1, "name": "TestMed", "price": 15.0, "qty": 10}],
        payment_method="Khatoo Credit",
    )
    assert ok, message

    screen = ReportsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    assert screen.card_dues in screen._kpi_cards
    qtbot.waitUntil(lambda: screen.card_dues.val_label.text() == "Rs. 150.00", timeout=10000)


def test_dues_total_is_exact_decimal(seeded_shop):
    from decimal import Decimal
    from controllers.reports_controller import ReportsController
    assert ReportsController().open_dues_total() == Decimal("0.00")
