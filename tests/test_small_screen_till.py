"""The till fits common small laptop screens without scrolling to pay.

Field test (v2.5.1) at 1280x720 (a 1080p laptop at 150%), 1366x768 at 125%
text and 1024x768: Sign Out was hidden below the sidebar, payment buttons were
cut in half, and the cash-received box sat below the fold of a small scrolling
panel, so a cashier had to scroll to type the cash handed over.
"""
import pytest
from PySide6.QtCore import QPoint, QRect, QThreadPool
from PySide6.QtWidgets import QScrollArea
from tests.test_recording_review import owner  # noqa: F401  (fixture)


@pytest.fixture
def styled(qapp):
    from ui.theme.theme_manager import ThemeManager
    yield ThemeManager
    ThemeManager.set_font_scale(1, save=False)
    ThemeManager.set_theme('light', save=False)
    qapp.setStyleSheet('')


def _inside(widget, container):
    top_left = widget.mapTo(container, QPoint(0, 0))
    return container.rect().contains(QRect(top_left, widget.size()))


@pytest.mark.parametrize('width,height,scale', [(1280, 720, 1.0), (1366, 768, 1.25), (1024, 768, 1.0)])
def test_checkout_controls_and_sign_out_stay_on_screen(owner, admin_emp_id, qtbot, qapp, styled, width, height, scale):  # noqa: F811
    from core.cash_session_service import open_session
    from ui.app.main_window import MainWindow
    from ui.screens.pos_screen import POSScreen
    assert open_session(admin_emp_id, 0)[0]  # a selling counter has an open shift
    styled.set_font_scale(scale, save=False)
    qapp.setStyleSheet(styled.build_qss('light', scale))
    window = MainWindow()
    qtbot.addWidget(window)
    pos = POSScreen(show_message_box=False)
    window.router.register_screen("pos", pos, domains=("cash",), data_is_current=True)
    window.resize(width, height)
    window.show()
    window.on_nav_clicked("pos")
    pos._select_payment_method(0)
    pos.chk_exact_cash.setChecked(False)
    qtbot.waitUntil(lambda: not pos.shift_banner.isVisible(), timeout=10000)
    for _ in range(3):
        qapp.processEvents()

    # Sign Out and Shop Tools are pinned below the scrolling navigation.
    for button in (window.btn_logout, window.btn_tools):
        assert button.isVisible() and _inside(button, window)
        assert not window.sidebar_scroll.isAncestorOf(button)

    # Cash received, Total and Complete Sale never live in the scrolling panel.
    summary = pos.findChild(QScrollArea, "paymentSummaryScroll")
    for control in (pos.spn_cash_received, pos.lbl_total, pos.btn_checkout, pos.btn_clear):
        assert control.isVisible() and _inside(control, pos)
        assert not summary.isAncestorOf(control)

    # Every tender button is fully visible without scrolling the summary.
    for tile in pos.payment_choice_buttons:
        assert tile.is_compact()
        assert _inside(tile, summary.viewport()), tile.text()

    # An empty results card does not take rows from the cart.
    assert not pos.results_card.isVisible()
    window.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


def test_large_screen_keeps_full_size_layout(owner, qtbot, qapp, styled):  # noqa: F811
    from ui.screens.pos_screen import POSScreen
    qapp.setStyleSheet(styled.build_qss('light', 1.0))
    pos = POSScreen(show_message_box=False)
    qtbot.addWidget(pos)
    pos.resize(1690, 1000)
    pos.show()
    for _ in range(3):
        qapp.processEvents()
    assert not any(tile.is_compact() for tile in pos.payment_choice_buttons)
    assert pos.results_card.isVisible() and pos.lbl_summary_title.isVisible()
    assert pos.btn_clear.text() == "Clear Sale"
    assert not pos.cart_table.isColumnHidden(2)
    pos.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)


@pytest.mark.parametrize('width,height,scale', [(1280, 720, 1.0), (1366, 768, 1.25), (1024, 768, 1.0)])
def test_return_buttons_stay_on_screen(owner, qtbot, qapp, styled, width, height, scale):  # noqa: F811
    """Field test (v2.5.1): Clear and Process Return were cut off at the bottom
    of the scrolling return summary on 720-768 px screens."""
    from ui.app.main_window import MainWindow
    from ui.screens.returns_screen import ReturnsScreen
    styled.set_font_scale(scale, save=False)
    qapp.setStyleSheet(styled.build_qss('light', scale))
    window = MainWindow()
    qtbot.addWidget(window)
    screen = ReturnsScreen(show_message_box=False)
    window.router.register_screen("returns", screen, domains=("returns", "sales"), data_is_current=True)
    window.resize(width, height)
    window.show()
    window.on_nav_clicked("returns")
    for _ in range(3):
        qapp.processEvents()
    for button in (screen.btn_clear, screen.btn_process):
        assert button.isVisible() and _inside(button, window), button.text()
        assert not screen.action_scroll.isAncestorOf(button)
    assert screen.lbl_refund_preview.isVisible()
    window.hide()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
