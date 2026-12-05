"""The main window names the pharmacy, never 'Practice shop'."""


def test_title_shows_shop_name(owner, admin_emp_id, qtbot):
    from core.settings_service import SettingsService
    from ui.app.main_window import MainWindow
    assert SettingsService.set_setting("pharmacy_name", "Al-Shifa Pharmacy", actor_id=admin_emp_id)
    window = MainWindow()
    try:
        qtbot.waitUntil(lambda: window.windowTitle() == "Pharma Khaato — Al-Shifa Pharmacy", timeout=10000)
    finally:
        window.deleteLater()


def test_title_without_name_never_says_practice_shop(owner, qtbot, monkeypatch):
    from PySide6.QtCore import QThreadPool
    from ui.app.main_window import MainWindow
    monkeypatch.setenv("PHARMA_KHAATO_PRACTICE", "1")
    window = MainWindow()
    try:
        qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=10000)
        assert window.windowTitle() == "Pharma Khaato"
    finally:
        window.deleteLater()
