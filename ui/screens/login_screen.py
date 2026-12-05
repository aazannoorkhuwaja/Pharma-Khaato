"""Pharma Khaato sign-in dialog.

Left: the shop panel — which pharmacy this is and what staff should know before
signing in (this computer's role, the last backup, open shifts). Right: the
sign-in form with one main action. The panel's facts are read in a worker so a
slow disk or shop network never delays typing.
"""

import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from config import ApplicationSettings
from controllers.auth_controller import AuthController
from ui.app.async_tasks import AsyncTaskRunner
from ui.app.state.session_state import SessionState
from ui.theme.brand import brand_pixmap
from ui.theme.tokens import ThemeTokens
from ui.widgets.responsive import configure_dialog

_AUTH_CONTROLLER = AuthController()

PANEL_BG = "#152843"
PANEL_TEXT = "#FFFFFF"
PANEL_MUTED = "#B9C7D9"
PANEL_GOOD = "#5EE0A9"
PANEL_ATTENTION = "#F5B85C"
# Below this width the shop panel folds away and the form names the shop itself.
PANEL_MIN_DIALOG_WIDTH = 700
BACKUP_ATTENTION_HOURS = 24

HELP_TEXT = (
    "Staff: ask the shop owner to reset your password in Settings → Staff Access.\n\n"
    "Owner: reset your password with the recovery code you saved. "
    "If you never created one, contact support.\n\n"
    "There is no default password. Reinstalling keeps that account and the shop records. "
    "Do not delete the shop data folder to fix a sign-in problem: that erases the records, "
    "not the password."
)


def _practice_root():
    if os.name == "nt":
        parent = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    else:
        parent = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return parent / "Pharma-Khaato-Practice"


def separate_pharmacy_exists():
    """True when this computer already has a pharmacy opened from this screen."""
    try:
        current = (_practice_root() / "current").read_text(encoding="ascii").strip()
    except OSError:
        return False
    return len(current) == 32 and (_practice_root() / current / "data" / "pharmacy_db.sqlite").exists()


class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{ApplicationSettings.DISPLAY_NAME} — Sign In")
        configure_dialog(self, 880, 560, minimum_width=420, minimum_height=470)
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        self.user_data = None
        self._tasks = AsyncTaskRunner(self)
        self._signing_in = False
        self._shop_name = ""

        from ui.theme.theme_manager import ThemeManager
        scale = ThemeManager.get_font_scale() or 1.0
        def px(size):
            return round(size * scale)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {ThemeTokens.SURFACE_BASE}; color: {ThemeTokens.TEXT_PRIMARY};
                       font-family: {ThemeTokens.FONT_FAMILY}; }}
            QDialog QLabel, QDialog QLineEdit, QDialog QPushButton {{ font-size: {px(ThemeTokens.FONT_SIZE_BODY)}px; }}
            QFrame#signInPanel {{ background-color: {PANEL_BG}; }}
            QFrame#signInPanel QLabel {{ color: {PANEL_TEXT}; background: transparent; }}
            QLabel#panelMuted {{ color: {PANEL_MUTED}; }}
            QLabel#panelShop {{ font-size: {px(ThemeTokens.FONT_SIZE_H2 * 1.6)}px; font-weight: 700; }}
            QLabel#panelBrand {{ font-size: {px(ThemeTokens.FONT_SIZE_H2)}px; font-weight: 700; }}
            QLabel#signInTitle {{ font-size: {px(ThemeTokens.FONT_SIZE_H2 * 1.6)}px; font-weight: 700; }}
            QLabel#fieldLabel {{ font-weight: 600; color: {ThemeTokens.TEXT_PRIMARY}; }}
            QLineEdit {{ background-color: {ThemeTokens.SURFACE_BASE}; color: {ThemeTokens.TEXT_PRIMARY};
                        border: 1px solid {ThemeTokens.BORDER_STRONG}; border-radius: {ThemeTokens.RADIUS_SM}px;
                        padding: 4px 12px; min-height: 34px; }}
            QLineEdit:focus {{ border: 2px solid {ThemeTokens.BORDER_FOCUS}; }}
            QPushButton#linkButton {{ border: 0; background: transparent; color: {ThemeTokens.ACCENT};
                                     font-weight: 600; padding: 4px 0; text-align: left; }}
            QPushButton#linkButton:hover {{ text-decoration: underline; }}
            QPushButton#linkButton:focus {{ text-decoration: underline; }}
            QPushButton#primaryButton {{ background-color: {ThemeTokens.ACCENT}; color: #FFFFFF; border: none;
                                        border-radius: {ThemeTokens.RADIUS_SM}px; font-weight: 700; padding: 0 16px; }}
            QPushButton#primaryButton:hover, QPushButton#primaryButton:focus {{ background-color: {ThemeTokens.ACCENT_HOVER}; }}
            QPushButton#primaryButton:disabled {{ background-color: {ThemeTokens.ACCENT_HOVER}; color: #E5F7EB; }}
            QPushButton#showPassword {{ min-height: 34px; padding: 4px 14px; font-weight: 600; }}
            QLabel#capsLock {{ color: {ThemeTokens.WARNING}; font-weight: 600; }}
            QLabel#signInError {{ color: {ThemeTokens.DANGER}; font-weight: 600; }}
            QFrame#footerRule {{ background: {ThemeTokens.BORDER_SUBTLE}; max-height: 1px; min-height: 1px; }}
        """)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_panel())
        root.addWidget(self._build_form(), 1)
        self._update_layout_for_width()

        self._tasks.run(self._read_overview, self._apply_overview, lambda _details: None)

    # ---- shop panel -------------------------------------------------------
    def _build_panel(self):
        self.panel = QFrame()
        self.panel.setObjectName("signInPanel")
        self.panel.setMinimumWidth(300)
        self.panel.setMaximumWidth(360)
        self.panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(32, 36, 32, 24)
        layout.setSpacing(18)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(brand_pixmap(36, self.devicePixelRatioF()))
        mark.setAccessibleName(ApplicationSettings.DISPLAY_NAME)
        name = QLabel(ApplicationSettings.DISPLAY_NAME)
        name.setObjectName("panelBrand")
        brand.addWidget(mark)
        brand.addWidget(name, 1)
        layout.addLayout(brand)
        layout.addSpacing(8)

        self.lbl_shop_name = QLabel("Your pharmacy")
        self.lbl_shop_name.setObjectName("panelShop")
        self.lbl_shop_name.setWordWrap(True)
        self.lbl_shop_address = QLabel("")
        self.lbl_shop_address.setObjectName("panelMuted")
        self.lbl_shop_address.setWordWrap(True)
        self.lbl_shop_address.hide()
        layout.addWidget(self.lbl_shop_name)
        layout.addWidget(self.lbl_shop_address)

        self.facts = QVBoxLayout()
        self.facts.setSpacing(12)
        layout.addLayout(self.facts)
        layout.addStretch(1)

        footer = QLabel(f"Version {ApplicationSettings.APP_VERSION}\nRecords are stored on this computer")
        footer.setObjectName("panelMuted")
        footer.setWordWrap(True)
        layout.addWidget(footer)
        return self.panel

    def _add_fact(self, text, detail="", attention=False):
        row = QHBoxLayout()
        row.setSpacing(10)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {PANEL_ATTENTION if attention else PANEL_GOOD};")
        dot.setAccessibleName("Needs attention" if attention else "")
        dot_box = QVBoxLayout()
        dot_box.addWidget(dot)
        dot_box.addStretch(1)
        words = QVBoxLayout()
        words.setSpacing(1)
        main = QLabel(text)
        main.setWordWrap(True)
        words.addWidget(main)
        if detail:
            sub = QLabel(detail)
            sub.setObjectName("panelMuted")
            sub.setWordWrap(True)
            words.addWidget(sub)
        row.addLayout(dot_box)
        row.addLayout(words, 1)
        self.facts.addLayout(row)

    @staticmethod
    def _read_overview():
        return _AUTH_CONTROLLER.sign_in_overview()

    def _apply_overview(self, overview):
        from shiboken6 import isValid
        if not isValid(self) or not isinstance(overview, dict):
            return
        self._shop_name = overview.get("shop_name") or ""
        if self._shop_name:
            self.lbl_shop_name.setText(self._shop_name)
        address = overview.get("address") or ""
        self.lbl_shop_address.setText(address)
        self.lbl_shop_address.setVisible(bool(address))

        role = overview.get("role")
        if role == "counter":
            counter = overview.get("counter_name") or "This counter"
            main = overview.get("main_computer") or ""
            self._add_fact(f"{counter} at this shop", f"Connects to the main shop computer{f' ({main})' if main else ''}")
        else:
            self._add_fact("Main shop computer" if role == "main" else "This computer keeps the shop's records",
                           "Other counters connect to it" if role == "main" else "")
            backup = overview.get("last_backup") or ""
            age = overview.get("backup_age_hours")
            if backup:
                self._add_fact(f"Last backup {backup}", attention=age is not None and age > BACKUP_ATTENTION_HOURS)
            else:
                self._add_fact("No backup yet", "Make one in Settings → System & Recovery", attention=True)
            shifts = overview.get("open_shifts") or []
            if len(shifts) == 1:
                shift = shifts[0]
                where = f", {shift['counter']}" if shift.get("counter") else ""
                self._add_fact(f"{shift['name']}’s shift is open", f"since {shift['since']}{where}" if shift.get("since") else "")
            elif shifts:
                self._add_fact(f"{len(shifts)} shifts are open", ", ".join(s["name"] for s in shifts))
        self._update_layout_for_width()

    # ---- sign-in form -----------------------------------------------------
    def _build_form(self):
        form = QWidget()
        layout = QVBoxLayout(form)
        layout.setContentsMargins(44, 40, 44, 22)
        layout.setSpacing(8)

        self.lbl_title = QLabel("Sign in")
        self.lbl_title.setObjectName("signInTitle")
        self.lbl_title.setWordWrap(True)
        layout.addWidget(self.lbl_title)
        layout.addSpacing(14)

        lbl_user = QLabel("Username")
        lbl_user.setObjectName("fieldLabel")
        self.txt_username = QLineEdit()
        self.txt_username.setAccessibleName("Username")
        lbl_user.setBuddy(self.txt_username)
        layout.addWidget(lbl_user)
        layout.addWidget(self.txt_username)
        layout.addSpacing(8)

        lbl_pass = QLabel("Password")
        lbl_pass.setObjectName("fieldLabel")
        self.txt_password = QLineEdit()
        self.txt_password.setEchoMode(QLineEdit.Password)
        self.txt_password.setAccessibleName("Password")
        self.txt_password.returnPressed.connect(self.handle_login)
        self.txt_password.installEventFilter(self)
        lbl_pass.setBuddy(self.txt_password)
        self.btn_show_password = QPushButton("Show")
        self.btn_show_password.setObjectName("showPassword")
        self.btn_show_password.setCheckable(True)
        self.btn_show_password.setAutoDefault(False)
        self.btn_show_password.setAccessibleName("Show password")
        self.btn_show_password.toggled.connect(self._toggle_password)
        password_row = QHBoxLayout()
        password_row.setSpacing(8)
        password_row.addWidget(self.txt_password, 1)
        password_row.addWidget(self.btn_show_password)
        layout.addWidget(lbl_pass)
        layout.addLayout(password_row)

        self.lbl_caps = QLabel("Caps Lock is on")
        self.lbl_caps.setObjectName("capsLock")
        self.lbl_caps.hide()
        layout.addWidget(self.lbl_caps)

        self.lbl_error = QLabel("")
        self.lbl_error.setObjectName("signInError")
        self.lbl_error.setWordWrap(True)
        layout.addWidget(self.lbl_error)

        self.btn_submit = QPushButton("Sign in")
        self.btn_submit.setObjectName("primaryButton")
        self.btn_submit.setDefault(True)
        self.btn_submit.setCursor(Qt.PointingHandCursor)
        self.btn_submit.setMinimumHeight(46)
        self.btn_submit.clicked.connect(self.handle_login)
        layout.addWidget(self.btn_submit)

        self.btn_forgot = QPushButton("Forgot password?")
        self.btn_forgot.setObjectName("linkButton")
        self.btn_forgot.setAutoDefault(False)
        self.btn_forgot.setCursor(Qt.PointingHandCursor)
        self.btn_forgot.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.btn_forgot.clicked.connect(self.show_sign_in_help)
        self.btn_sign_in_help = self.btn_forgot  # kept for scripts that drive the old name
        layout.addWidget(self.btn_forgot)
        layout.addStretch(1)

        rule = QFrame()
        rule.setObjectName("footerRule")
        layout.addWidget(rule)
        footer = QHBoxLayout()
        not_this = QLabel("Not this pharmacy?")
        not_this.setStyleSheet(f"color: {ThemeTokens.TEXT_SECONDARY};")
        self.btn_new_practice = QPushButton("Set up another pharmacy")
        self.btn_new_practice.setObjectName("linkButton")
        self.btn_new_practice.setAutoDefault(False)
        self.btn_new_practice.setCursor(Qt.PointingHandCursor)
        self.btn_new_practice.clicked.connect(self.create_practice_shop)
        footer.addWidget(not_this)
        footer.addStretch(1)
        footer.addWidget(self.btn_new_practice)
        layout.addLayout(footer)
        return form

    def _toggle_password(self, shown):
        self.txt_password.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        self.btn_show_password.setText("Hide" if shown else "Show")
        self.btn_show_password.setAccessibleName("Hide password" if shown else "Show password")

    def eventFilter(self, watched, event):
        if watched is self.txt_password and event.type() == QEvent.KeyPress:
            text = event.text()
            if len(text) == 1 and text.isalpha():
                shift = bool(event.modifiers() & Qt.ShiftModifier)
                self.lbl_caps.setVisible(text.isupper() != shift)
        return super().eventFilter(watched, event)

    def _update_layout_for_width(self):
        wide = self.width() >= PANEL_MIN_DIALOG_WIDTH
        self.panel.setVisible(wide)
        if wide or not self._shop_name:
            self.lbl_title.setText("Sign in")
        else:
            self.lbl_title.setText(f"Sign in to {self._shop_name}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_layout_for_width()

    # ---- other pharmacy, recovery, help -----------------------------------
    def create_practice_shop(self):
        shop = self._shop_name or "This pharmacy"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Set up another pharmacy")
        box.setText(f"Another pharmacy opens in its own window, with its own stock, sales, staff and backups. "
                    f"{shop} is not changed.")
        open_existing = None
        if separate_pharmacy_exists():
            box.setInformativeText("This computer already has another pharmacy set up here. Open it to carry on. "
                                   "Setting up a new one replaces it on this button; its records stay on this computer.")
            open_existing = box.addButton("Open existing pharmacy", QMessageBox.AcceptRole)
            set_up = box.addButton("Set up a new one", QMessageBox.DestructiveRole)
            box.setDefaultButton(open_existing)
        else:
            set_up = box.addButton("Set up pharmacy", QMessageBox.AcceptRole)
            box.setDefaultButton(set_up)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked not in (open_existing, set_up) or clicked is None:
            return
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command.append(str(Path(__file__).resolve().parents[2] / "main.py"))
        command.append("--practice")
        if clicked is set_up:
            command.append("--new")
        try:
            subprocess.Popen(command, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
        except OSError:
            QMessageBox.warning(self, "Set up another pharmacy", "The pharmacy window could not open. Try again.")

    def owner_recovery(self, action=None):
        from PySide6.QtWidgets import QInputDialog
        username = self.txt_username.text().strip()
        if not username:
            self.lbl_error.setText("Enter the owner username first, then choose Forgot password? again.")
            self.txt_username.setFocus()
            return
        if action is None:
            action, ok = QInputDialog.getItem(self, "Owner access", "Choose an action",
                ["Reset password using a saved code", "Create a new offline recovery code"], 0, False)
            if not ok:
                return
        enroll = action.startswith("Create")
        secret, ok = QInputDialog.getText(self, "Owner access",
            "Current owner password" if enroll else "Saved recovery code", QLineEdit.Password)
        if not ok or not secret:
            return
        if enroll:
            work = lambda: _AUTH_CONTROLLER.enroll_owner_recovery(username, secret)
        else:
            password, ok = QInputDialog.getText(self, "Owner access", "New password", QLineEdit.Password)
            if not ok or not password:
                return
            work = lambda: _AUTH_CONTROLLER.recover_owner_access(username, secret, password)
        self.btn_forgot.setEnabled(False)
        def complete(result):
            self.btn_forgot.setEnabled(True)
            success, value = result
            if success and enroll:
                QMessageBox.information(self, "Store this code offline", f"Write down this single-use code and keep it private.\n\n{value}")
            else:
                self.lbl_error.setText(value)
        self._tasks.run(work, complete, lambda _: complete((False, "Could not complete recovery. Try again on the shop computer.")))

    def show_sign_in_help(self):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Forgot password?")
        box.setText(HELP_TEXT)
        use_code = box.addButton("Use recovery code…", QMessageBox.ActionRole)
        create_code = box.addButton("Create a recovery code…", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is use_code:
            self.owner_recovery("Reset password using a saved code")
        elif box.clickedButton() is create_code:
            self.owner_recovery("Create a new offline recovery code")

    # ---- sign in ----------------------------------------------------------
    def handle_login(self):
        if self._signing_in:
            return
        username = self.txt_username.text().strip()
        password = self.txt_password.text()

        if not username or not password:
            self.lbl_error.setText("Enter your username and password.")
            return

        self._signing_in = True
        self.btn_submit.setEnabled(False)
        self.btn_submit.setText("Signing in…")
        self.lbl_error.setText("")
        self.txt_username.setEnabled(False)
        self.txt_password.setEnabled(False)
        def authenticate():
            try:
                return _AUTH_CONTROLLER.login(username, password), None
            except PermissionError as exc:
                return None, str(exc)
        def complete(result):
            self._signing_in = False
            self.btn_submit.setEnabled(True)
            self.btn_submit.setText("Sign in")
            self.txt_username.setEnabled(True)
            self.txt_password.setEnabled(True)
            res, error = result
            if res:
                emp_id, fname, lname, occupation = res
                self.user_data = {
                    "emp_id": emp_id,
                    "id": emp_id,
                    "username": username,
                    "first_name": fname,
                    "last_name": lname,
                    "occupation": occupation,
                }
                SessionState.get_instance().set_user(self.user_data)
                self.accept()
            else:
                self.lbl_error.setText(error or "Username or password is incorrect.")
                self.txt_password.clear()
                self.txt_password.setFocus()
        def failed(_details):
            complete((None, "The shop could not be reached. Check the connection and sign in again."))
        self._tasks.run(authenticate, complete, failed)

    def reject(self):
        if not self._signing_in:
            super().reject()
