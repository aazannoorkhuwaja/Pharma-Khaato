"""Sign-in screen: shop panel facts, narrow layout, password aids, other pharmacy."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent


def _labels(widget):
    from PySide6.QtWidgets import QLabel
    return [label.text() for label in widget.findChildren(QLabel)]


def _close(dialog, qapp):
    dialog.deleteLater()
    qapp.processEvents()


def test_overview_reads_shop_backup_and_open_shift(seeded_shop, admin_emp_id):
    from core.cash_session_service import open_session
    from core.settings_service import SettingsService
    from core.sign_in_overview import sign_in_overview
    assert sign_in_overview()["shop_name"] == ""  # the seeded placeholder is not a shop name
    assert SettingsService.set_setting("pharmacy_name", "Al-Shifa Pharmacy", actor_id=admin_emp_id)
    assert SettingsService.set_setting("address", "Main Boulevard, Lahore", actor_id=admin_emp_id)
    assert open_session(admin_emp_id, 0)[0]
    overview = sign_in_overview()
    assert overview["role"] == "standalone"
    assert overview["shop_name"] == "Al-Shifa Pharmacy"
    assert overview["address"] == "Main Boulevard, Lahore"
    assert [shift["name"] for shift in overview["open_shifts"]] == ["Test Admin"]
    assert overview["open_shifts"][0]["since"].startswith("today at ")


def test_counter_overview_does_not_read_local_records(fresh_db, monkeypatch):
    from core import sign_in_overview as module
    monkeypatch.setattr("core.lan_config.load_counter_config",
                        lambda: {"terminal_id": "Counter 2", "server_url": "http://192.168.1.10:8765"})
    monkeypatch.setattr(module, "_open_shifts", lambda *a: (_ for _ in ()).throw(AssertionError("read local DB")))
    overview = module.sign_in_overview()
    assert overview == {**overview, "role": "counter", "counter_name": "Counter 2", "main_computer": "192.168.1.10"}
    assert overview["open_shifts"] == []


def test_panel_shows_overview_and_narrow_window_names_the_shop(qapp, seeded_shop, qtbot, monkeypatch):
    from ui.screens.login_screen import LoginDialog
    overview = {"role": "main", "shop_name": "Al-Shifa Pharmacy", "address": "Lahore",
                "last_backup": "today at 6:18 PM", "backup_age_hours": 2.0,
                "open_shifts": [{"name": "Sara Khan", "since": "today at 9:02 AM", "counter": "Counter 1"}]}
    monkeypatch.setattr(LoginDialog, "_read_overview", staticmethod(lambda: overview))
    dialog = LoginDialog()
    try:
        assert "Al-Shifa Pharmacy" not in _labels(dialog.panel)  # read in a worker, not during construction
        qtbot.waitUntil(lambda: "Al-Shifa Pharmacy" in _labels(dialog.panel), timeout=10000)
        text = _labels(dialog.panel)
        assert "Al-Shifa Pharmacy" in text and "Main shop computer" in text
        assert "Last backup today at 6:18 PM" in text
        assert "Sara Khan’s shift is open" in text
        assert "since today at 9:02 AM, Counter 1" in text
        dialog.show()
        dialog.resize(1000, 600)
        qapp.processEvents()
        assert not dialog.panel.isHidden() and dialog.lbl_title.text() == "Sign in"
        dialog.resize(500, 600)
        qapp.processEvents()
        assert dialog.panel.isHidden()
        assert dialog.lbl_title.text() == "Sign in to Al-Shifa Pharmacy"
    finally:
        _close(dialog, qapp)


def test_missing_backup_is_flagged(qapp, seeded_shop, qtbot):
    from ui.screens.login_screen import LoginDialog
    dialog = LoginDialog()
    try:  # the seeded test shop has no backup yet
        qtbot.waitUntil(lambda: "No backup yet" in _labels(dialog.panel), timeout=10000)
    finally:
        _close(dialog, qapp)


def test_show_password_and_caps_lock_hint(qapp, seeded_shop):
    from PySide6.QtWidgets import QLineEdit
    from ui.screens.login_screen import LoginDialog
    dialog = LoginDialog()
    try:
        dialog.btn_show_password.click()
        assert dialog.txt_password.echoMode() == QLineEdit.Normal
        assert dialog.btn_show_password.text() == "Hide"
        dialog.btn_show_password.click()
        assert dialog.txt_password.echoMode() == QLineEdit.Password
        qapp.sendEvent(dialog.txt_password, QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.NoModifier, "A"))
        assert not dialog.lbl_caps.isHidden()
        qapp.sendEvent(dialog.txt_password, QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.NoModifier, "a"))
        assert dialog.lbl_caps.isHidden()
        qapp.sendEvent(dialog.txt_password, QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.ShiftModifier, "A"))
        assert dialog.lbl_caps.isHidden()
    finally:
        _close(dialog, qapp)


def test_sign_in_runs_in_worker_and_accepts(qapp, seeded_shop, qtbot):
    from ui.screens.login_screen import LoginDialog
    dialog = LoginDialog()
    try:
        dialog.txt_username.setText("admin")
        dialog.txt_password.setText("secret123")
        dialog.handle_login()
        assert dialog.btn_submit.text() == "Signing in…"
        qtbot.waitUntil(lambda: dialog.user_data is not None, timeout=10000)
        assert dialog.user_data["username"] == "admin"
    finally:
        _close(dialog, qapp)


def test_setting_up_another_pharmacy_asks_first_and_cancel_starts_nothing(qapp, seeded_shop, monkeypatch, tmp_path):
    from ui.screens import login_screen
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    started, shown = [], []
    monkeypatch.setattr(login_screen.subprocess, "Popen", lambda *a, **k: started.append(a[0]))

    def answer(label):
        def exec_box(box):
            shown.append([b.text() for b in box.buttons()])
            for button in box.buttons():
                if button.text() == label:
                    button.click()
            return 0
        return exec_box

    dialog = login_screen.LoginDialog()
    try:
        monkeypatch.setattr(login_screen.QMessageBox, "exec", answer("Cancel"))
        dialog.btn_new_practice.click()
        assert started == [] and "Set up pharmacy" in shown[-1]

        monkeypatch.setattr(login_screen.QMessageBox, "exec", answer("Set up pharmacy"))
        dialog.btn_new_practice.click()
        assert started[-1][-2:] == ["--practice", "--new"]

        shop = tmp_path / "Pharma-Khaato-Practice"
        (shop / ("a" * 32) / "data").mkdir(parents=True)
        (shop / ("a" * 32) / "data" / "pharmacy_db.sqlite").write_bytes(b"")
        (shop / "current").write_text("a" * 32, encoding="ascii")
        monkeypatch.setattr(login_screen.QMessageBox, "exec", answer("Open existing pharmacy"))
        dialog.btn_new_practice.click()
        assert "Set up a new one" in shown[-1]
        assert started[-1][-1] == "--practice"
    finally:
        _close(dialog, qapp)


def test_sign_in_text_grows_with_text_size(qapp, seeded_shop, styled):
    from ui.screens.login_screen import LoginDialog

    def sizes():
        dialog = LoginDialog()
        try:
            dialog.show()
            qapp.processEvents()
            return dialog.lbl_title.fontInfo().pixelSize(), dialog.txt_username.fontInfo().pixelSize()
        finally:
            _close(dialog, qapp)

    styled.set_font_scale(1, save=False)
    title, field = sizes()
    styled.set_font_scale(1.25, save=False)
    big_title, big_field = sizes()
    assert big_title >= title * 1.2 and big_field >= field * 1.2
