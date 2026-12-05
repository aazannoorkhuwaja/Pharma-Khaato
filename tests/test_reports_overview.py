"""The owner overview on Reports."""


def _settle(qtbot):
    from PySide6.QtCore import QThreadPool
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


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
    _settle(qtbot)


def test_dues_total_is_exact_decimal(seeded_shop):
    from decimal import Decimal
    from controllers.reports_controller import ReportsController
    assert ReportsController().open_dues_total() == Decimal("0.00")


def test_short_laptop_screen_scrolls_instead_of_crushing_cards(owner, qtbot, qapp, styled):
    """At 1024x768 the Reports area is about 940x700: cards keep their text and tables stay usable."""
    from ui.screens.reports_screen import ReportsScreen
    qapp.setStyleSheet(styled.build_qss('light', 1.0))
    screen = ReportsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    screen.resize(940, 700)
    screen.show()
    screen.tabs.setCurrentWidget(screen.profit_tab)
    qtbot.wait(50)
    assert screen.height() == 700, "the screen must fit a 768-pixel window and scroll inside"
    for card in screen._kpi_cards + screen._profit_cards:
        assert card.height() >= card.minimumSizeHint().height(), card.title_label.text()
    assert screen.tabs.height() >= 320
    assert screen.tbl_profit.height() >= 150
    assert screen._kpi_columns == 3
    _settle(qtbot)


def test_shortcut_labels_show_the_ampersand(owner, qtbot):
    from PySide6.QtWidgets import QPushButton
    from ui.screens.reports_screen import ReportsScreen
    screen = ReportsScreen(show_message_box=False)
    qtbot.addWidget(screen)
    names = {button.accessibleName(): button.text() for button in screen.findChildren(QPushButton)}
    assert names["Shift & Cash"] == "Shift && Cash"
    assert names["System & Backup"] == "System && Backup"
    _settle(qtbot)
