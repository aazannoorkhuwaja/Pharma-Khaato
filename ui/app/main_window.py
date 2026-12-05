"""Pharma-Khaato responsive desktop application shell."""

import os

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QPushButton,
    QLabel, QFrame, QStatusBar, QMessageBox, QDialog, QScrollArea, QLayout, QMenu
)
from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QShortcut, QKeySequence

from config import ApplicationSettings
from ui.widgets.reference_icons import icon, PharmacyMark
from ui.app.router import AppRouter
from ui.app.async_tasks import AsyncTaskRunner
from ui.theme.tokens import ThemeTokens
from ui.theme.theme_manager import ThemeManager
from ui.theme.layout import LayoutMetrics
from ui.app.state.session_state import SessionState
from ui.ux_copy import NAV_ITEMS, NAV_BY_KEY, role_label
from controllers.cash_session_controller import CashSessionController
from controllers.shop_clock import shop_now, clock_zone_warning

_CASH_CONTROLLER = CashSessionController()


def _read_shop_name():
    from controllers.auth_controller import AuthController
    return AuthController().sign_in_overview().get("shop_name") or ""


def _qt_button_text(text: str) -> str:
    return str(text).replace("&", "&&")


class MainWindow(QMainWindow):
    """Primary shell with adaptive navigation for 900px through 4K desktops."""

    def __init__(self, parent=None, enforce_session: bool = True):
        super().__init__(parent)
        if enforce_session and not SessionState.get_instance().current_user:
            raise PermissionError(
                "Access Denied: Unauthenticated attempt to instantiate MainWindow without an active login session."
            )

        self.setWindowTitle(ApplicationSettings.DISPLAY_NAME)
        self.resize(1366, 768)
        self.setMinimumSize(LayoutMetrics.SHELL_MIN_WIDTH, LayoutMetrics.SHELL_MIN_HEIGHT)
        self.current_user = SessionState.get_instance().current_user
        self._sidebar_mode = None

        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebarFrame")
        sidebar_outer = QVBoxLayout(self.sidebar)
        sidebar_outer.setContentsMargins(0, 0, 0, 0)
        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setObjectName("sidebarScroll")
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sidebar_body = QWidget()
        sidebar_body.setObjectName("sidebarBody")
        self.sidebar_scroll.setWidget(sidebar_body)
        sidebar_outer.addWidget(self.sidebar_scroll)
        sidebar_layout = QVBoxLayout(sidebar_body)
        sidebar_layout.setSizeConstraint(QLayout.SetDefaultConstraint)
        sidebar_layout.setContentsMargins(12, 16, 12, 16)
        sidebar_layout.setSpacing(8)

        self.brand_label = QLabel("Pharma Khaato")
        self.brand_label.setObjectName("sidebarBrand")
        self.brand_label.setWordWrap(True)
        self.sub_brand = QLabel("Pharmacy Billing & Stock")
        self.sub_brand.setObjectName("sidebarCaption")
        self.sub_brand.setWordWrap(True)
        brand_row = QHBoxLayout()
        from ui.theme.brand import brand_pixmap
        self.brand_cross = QLabel()
        self.brand_cross.setObjectName("brandMark")
        self.brand_cross.setAlignment(Qt.AlignCenter)
        self.brand_cross.setFixedSize(36, 36)
        self.brand_cross.setPixmap(brand_pixmap(36, self.devicePixelRatioF()))
        self.brand_cross.setAccessibleName("Pharma Khaato")
        brand_row.addWidget(self.brand_cross)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(2)
        brand_text.addWidget(self.brand_label)
        brand_text.addWidget(self.sub_brand)
        brand_row.addLayout(brand_text, 1)
        sidebar_layout.addLayout(brand_row)

        self.lbl_clock = QLabel()
        self.lbl_clock.setObjectName("sidebarCaption")
        sidebar_layout.addWidget(self.lbl_clock)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(1000)
        sidebar_layout.addSpacing(8)

        self.nav_buttons = {}
        self.shortcuts = {}
        self._nav_items = [(item.key, item.label, item.compact_label, item.shortcut) for item in NAV_ITEMS]
        for key, text, short_text, shortcut_key in self._nav_items:
            btn = QPushButton()
            btn.setObjectName("navButton")
            btn.setIcon(icon(key, "#E4EBF4"))
            btn.setIconSize(QSize(22, 22))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"{text} ({shortcut_key}) — {NAV_BY_KEY[key].help_text}")
            btn.setAccessibleName(text)
            btn.clicked.connect(lambda checked=False, k=key: self.on_nav_clicked(k))
            sidebar_layout.addWidget(btn)
            self.nav_buttons[key] = btn

            shortcut = QShortcut(QKeySequence(shortcut_key), self)
            shortcut.activated.connect(lambda k=key: self.on_nav_clicked(k))
            self.shortcuts[key] = shortcut

        sidebar_layout.addStretch()
        self.pharmacy_mark = PharmacyMark()
        sidebar_layout.addWidget(self.pharmacy_mark)
        self.user_badge = QLabel("User: Signed Out")
        self.user_badge.setObjectName("sidebarCaption")
        self.user_badge.setWordWrap(True)
        self.user_badge.setStyleSheet("font-weight: 700;")
        sidebar_layout.addWidget(self.user_badge)

        self.lbl_version = QLabel(f"Version {ApplicationSettings.APP_VERSION}")
        self.lbl_version.setObjectName("sidebarCaption")
        self.lbl_version.setToolTip("Installed Pharma Khaato version")
        sidebar_layout.addWidget(self.lbl_version)

        self.btn_printer_setup = QPushButton("Printer Setup")
        self.btn_printer_setup.setObjectName("sidebarUtilityButton")
        self.btn_printer_setup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_printer_setup.setToolTip("Choose and test the thermal receipt printer")
        self.btn_printer_setup.clicked.connect(self.show_printer_setup)
        sidebar_layout.addWidget(self.btn_printer_setup)
        self.btn_shop_computers = QPushButton('Shop Computers')
        self.btn_shop_computers.setObjectName('sidebarUtilityButton')
        self.btn_shop_computers.clicked.connect(self.configure_shop_computers)
        sidebar_layout.addWidget(self.btn_shop_computers)

        self.btn_getting_started = QPushButton("Prepare Your Shop")
        self.btn_getting_started.setObjectName("sidebarUtilityButton")
        self.btn_getting_started.clicked.connect(self.show_getting_started)
        sidebar_layout.addWidget(self.btn_getting_started)

        self.btn_about = QPushButton("About Pharma Khaato")
        self.btn_about.setObjectName("sidebarUtilityButton")
        self.btn_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about.clicked.connect(self.show_about)
        sidebar_layout.addWidget(self.btn_about)
        from ui.dialogs.update_dialog import UpdateNotifier
        self._updates = UpdateNotifier(self)

        self.btn_theme_toggle = QPushButton()
        self.btn_theme_toggle.setObjectName("sidebarUtilityButton")
        self.btn_theme_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_toggle.clicked.connect(self.on_toggle_theme)
        sidebar_layout.addWidget(self.btn_theme_toggle)

        self.btn_logout = QPushButton("Sign Out")
        self.btn_logout.setObjectName("sidebarLogoutButton")
        self.btn_logout.setCursor(Qt.CursorShape.PointingHandCursor)
        # QPushButton.clicked emits a checked(bool) argument. Do not wire it
        # directly to on_logout(confirm_fn=None), otherwise that bool is bound
        # to confirm_fn and later called as a function.
        self.btn_logout.clicked.connect(lambda _checked=False: self.on_logout())

        # Secondary utilities remain available without crowding navigation.
        self.utility_menu = QMenu(self)
        self.utility_actions = {}
        for button in (self.btn_printer_setup, self.btn_shop_computers,
                       self.btn_getting_started, self.btn_about, self.btn_theme_toggle):
            action = self.utility_menu.addAction(button.text() or "Switch light / dark theme")
            self.utility_actions[button] = action
            action.triggered.connect(lambda _checked=False, target=button: target.click())
            button.hide()
        self.btn_tools = QPushButton("Shop Tools")
        self.btn_tools.setObjectName("sidebarUtilityButton")
        self.btn_tools.setMenu(self.utility_menu)
        # Tools and Sign Out stay pinned below the scrolling navigation, so a
        # short window (a 1080p laptop at 150% shows 1280x720) never hides them.
        self.sidebar_footer = QWidget()
        self.sidebar_footer.setObjectName("sidebarFooter")
        footer_layout = QVBoxLayout(self.sidebar_footer)
        footer_layout.setContentsMargins(12, 6, 12, 12)
        footer_layout.setSpacing(8)
        footer_layout.addWidget(self.btn_tools)
        footer_layout.addWidget(self.btn_logout)
        sidebar_outer.addWidget(self.sidebar_footer)

        # Persistent task header. The existing lazy screen router remains intact.
        self.router = AppRouter()
        workspace = QWidget()
        workspace.setObjectName("workspace")
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)

        self.workspace_header = QFrame()
        self.workspace_header.setObjectName("workspaceHeader")
        header_layout = QHBoxLayout(self.workspace_header)
        header_layout.setContentsMargins(16, 8, 16, 8)
        header_layout.setSpacing(12)
        self.lbl_workspace_title = QLabel("Billing / New Sale")
        self.lbl_workspace_title.setObjectName("workspaceTitle")
        header_layout.addWidget(self.lbl_workspace_title)
        header_layout.addSpacing(14)
        self.lbl_workspace_user = QLabel("")
        self.lbl_workspace_user.setObjectName("workspaceMeta")
        header_layout.addWidget(self.lbl_workspace_user)
        self.lbl_workspace_shift = QLabel("Checking shift")
        self.lbl_workspace_shift.setObjectName("workspaceShift")
        header_layout.addWidget(self.lbl_workspace_shift)
        header_layout.addStretch(1)
        self.lbl_header_clock = QLabel("")
        self.lbl_header_clock.setObjectName("workspaceMeta")
        header_layout.addWidget(self.lbl_header_clock)
        workspace_layout.addWidget(self.workspace_header)
        workspace_layout.addWidget(self.router, 1)
        main_layout.addWidget(self.sidebar)
        main_layout.addWidget(workspace, 1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.lbl_shift_status = QLabel("Shift: Offline")
        self.lbl_shift_status.setStyleSheet(f"color: {ThemeTokens.WARNING}; font-weight: 700; padding: 0 8px;")
        self.status_bar.addPermanentWidget(self.lbl_shift_status)
        self.hint_label = QLabel()
        self.hint_label.setObjectName("caption")
        self.hint_label.setVisible(False)
        self.status_bar.addPermanentWidget(self.hint_label)

        self._shift_tasks = AsyncTaskRunner(self)
        self._shift_tasks.run(_read_shop_name, self._apply_shop_name, lambda _details: None)
        SessionState.get_instance().cash_session_changed.connect(self._show_shift_status)
        if self.current_user:
            self.set_active_user(self.current_user)
        else:
            self.status_bar.showMessage("Ready")
        self._apply_sidebar_density(self.width(), force=True)
        self.update_clock()
        ThemeManager.events.changed.connect(self.refresh_theme_toggle_label)


    def _apply_shop_name(self, name):
        from shiboken6 import isValid
        if isValid(self) and name:
            self.setWindowTitle(f"{ApplicationSettings.DISPLAY_NAME} — {name}")

    def resizeEvent(self, event):
        self._apply_sidebar_density(event.size().width())
        self._fit_sidebar_height()
        super().resizeEvent(event)

    def _fit_sidebar_height(self):
        # The decorative mark is the first thing to give up on short windows.
        self.pharmacy_mark.setVisible(self._sidebar_mode == "full" and self.height() >= LayoutMetrics.SIDEBAR_MARK_MIN_HEIGHT)

    def _apply_sidebar_density(self, width: int, force: bool = False):
        scale = ThemeManager.get_font_scale()
        if width >= LayoutMetrics.SIDEBAR_FULL_AT and scale < 1.2:
            mode, sidebar_width = "full", LayoutMetrics.SIDEBAR_FULL
        elif width >= LayoutMetrics.SIDEBAR_COMPACT_AT and scale <= 1.25:
            mode, sidebar_width = "compact", LayoutMetrics.SIDEBAR_COMPACT
        else:
            mode, sidebar_width = "mini", LayoutMetrics.SIDEBAR_MINI
        if not force and mode == self._sidebar_mode:
            return
        self._sidebar_mode = mode
        self.sidebar.setFixedWidth(sidebar_width)
        for key, text, short_text, shortcut_key in self._nav_items:
            label = text if mode == "full" else short_text if mode == "compact" else ""
            self.nav_buttons[key].setText(_qt_button_text(label))
        self.brand_label.setText("" if mode == "mini" else "Pharma Khaato")
        self.brand_label.setVisible(mode != "mini")
        self._fit_sidebar_height()
        self.btn_tools.setText("Tools" if mode == "mini" else "Shop Tools")
        self.sub_brand.setVisible(mode == "full")
        self.lbl_clock.setVisible(False)
        self.user_badge.setVisible(mode != "mini")
        self.lbl_version.setVisible(mode != "mini")
        self.btn_printer_setup.setText("PRN" if mode == "mini" else "Printer Setup")
        self.btn_shop_computers.setText("LAN" if mode == "mini" else "Shop Computers")
        self.btn_about.setText("INF" if mode == "mini" else "About Pharma Khaato")
        self.btn_getting_started.setText("HLP" if mode == "mini" else "Prepare Your Shop")
        for button, help_text in (
            (self.btn_printer_setup, "Printer Setup"),
            (self.btn_shop_computers, "Shop Computers"),
            (self.btn_about, "About Pharma Khaato"),
            (self.btn_getting_started, "Prepare Your Shop"),
            (self.btn_theme_toggle, "Toggle Light / Dark Theme"),
            (self.btn_logout, "Sign Out"),
        ):
            button.setAccessibleName(help_text)
            button.setToolTip(help_text)
        if mode == "mini":
            self.btn_theme_toggle.setText("THM")
            self.btn_logout.setText("OUT")
        else:
            self.refresh_theme_toggle_label(update_density=False)
            self.btn_logout.setText("Sign Out")
        self.update_clock()

    def update_clock(self):
        now = shop_now()
        self.lbl_header_clock.setText(now.strftime("%d %b %Y  •  %I:%M %p"))
        self.lbl_header_clock.setVisible(
            self.width() >= LayoutMetrics.SIDEBAR_FULL_AT
            and ThemeManager.get_font_scale() < 1.3
        )
        self.lbl_workspace_user.setVisible(
            self.width() >= LayoutMetrics.SIDEBAR_COMPACT_AT
            and ThemeManager.get_font_scale() <= 1.25
        )
        if self._sidebar_mode == "mini":
            self.lbl_clock.setText(now.strftime("%H:%M"))
            self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        elif self._sidebar_mode == "compact":
            self.lbl_clock.setText(now.strftime("%a %d %b  %H:%M"))
            self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignLeft)
        else:
            self.lbl_clock.setText(now.strftime("%a, %b %d • %I:%M %p"))
            self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignLeft)

    def on_nav_clicked(self, screen_key: str):
        allowed = self.get_allowed_screens()
        if screen_key not in allowed:
            item = NAV_BY_KEY.get(screen_key)
            label = item.label if item else screen_key
            self.status_bar.showMessage(f"You do not have permission to open {label}. Ask an administrator if you need access.")
            return
        for key, btn in self.nav_buttons.items():
            btn.setChecked(key == screen_key)
        if self.router.navigate_to(screen_key):
            title = NAV_BY_KEY[screen_key].label
            self.lbl_workspace_title.setText(
                "Billing / New Sale" if screen_key == "pos" else title
            )

    def get_allowed_screens(self):
        """Screens the signed-in role may open. Without a signed-in user, none."""
        if not self.current_user or not isinstance(self.current_user, dict):
            return []
        base = ["pos", "customers", "khatoo", "cash_session"]
        role = str(self.current_user.get("occupation") or "").lower()
        if "admin" in role or "manager" in role:
            return base + ["inventory", "reports", "returns", "settings"]
        if "pharm" in role:
            return base + ["inventory", "reports", "returns"]
        return base

    def show_printer_setup(self):
        if "settings" not in self.get_allowed_screens():
            self.status_bar.showMessage("Printer setup is available to administrators and managers.")
            return
        from ui.widgets.printer_setup_dialog import PrinterSetupDialog

        PrinterSetupDialog(self).exec()

    def configure_shop_computers(self):
        if 'settings' not in self.get_allowed_screens():
            self.status_bar.showMessage('Ask the owner to set up shop computers.')
            return
        from ui.app.state.session_state import SessionState
        if SessionState.get_instance().active_cart or SessionState.get_instance().checkout_token:
            QMessageBox.information(self,'Finish This Sale','Finish or hold this sale before changing shop computers.')
            return
        from ui.dialogs.counter_connection_dialog import configure_shop_connection
        if configure_shop_connection(self):
            QMessageBox.information(self,'Restart Pharma Khaato','The connection is saved. Close and reopen Pharma Khaato to use it.')
            self.close()

    def show_getting_started(self):
        if 'inventory' in self.get_allowed_screens():
            from ui.dialogs.getting_started import GettingStartedDialog
            GettingStartedDialog(self).exec()

    def show_about(self):
        from ui.dialogs.about_dialog import AboutDialog
        AboutDialog(self._updates, self).exec()

    def on_toggle_theme(self):
        ThemeManager.toggle_theme(save=True)
        self.refresh_theme_toggle_label()

    def refresh_theme_toggle_label(self, update_density: bool = True):
        mode = ThemeManager.get_theme_mode()
        if self._sidebar_mode == "mini":
            self.btn_theme_toggle.setText("THM")
        else:
            self.btn_theme_toggle.setText("Use Light Mode" if mode == "dark" else "Use Dark Mode")
        if update_density:
            self._apply_sidebar_density(self.width(), force=True)

    def _show_shift_status(self, session):
        self._shift_tasks.invalidate("shift")
        self.lbl_shift_status.setText("Shift Open" if session else "Shift Closed")
        self.lbl_workspace_shift.setText("Shift Open" if session else "Shift Closed")
        self.lbl_workspace_shift.setProperty("shiftOpen", bool(session))
        self.lbl_workspace_shift.style().unpolish(self.lbl_workspace_shift)
        self.lbl_workspace_shift.style().polish(self.lbl_workspace_shift)
        color = ThemeTokens.SUCCESS if session else ThemeTokens.WARNING
        self.lbl_shift_status.setStyleSheet(f"color: {color}; font-weight: 700; padding: 0 8px;")

    def _shift_status_unavailable(self):
        # Unknown is never displayed as 'Closed' or 'Open'.
        self.lbl_shift_status.setText("Shift unavailable")
        self.lbl_workspace_shift.setText("Shift unavailable")
        self.lbl_workspace_shift.setProperty("shiftOpen", False)
        self.lbl_workspace_shift.style().unpolish(self.lbl_workspace_shift)
        self.lbl_workspace_shift.style().polish(self.lbl_workspace_shift)

    def set_active_user(self, user_dict):
        self.current_user = user_dict
        uname = user_dict.get("username", "Cashier") if isinstance(user_dict, dict) else str(user_dict)
        role = role_label(user_dict.get("occupation", "Staff")) if isinstance(user_dict, dict) else "Staff"
        emp_id = user_dict.get("id") if isinstance(user_dict, dict) else None
        self.user_badge.setText(f"{uname}\n{role}")
        self.lbl_workspace_user.setText(f"{role}: {uname}")
        self.lbl_shift_status.setText("Checking Shift")
        self.lbl_workspace_shift.setText("Checking shift")
        self.lbl_workspace_shift.setProperty("shiftOpen", False)
        self._shift_tasks.run_latest("shift", lambda: _CASH_CONTROLLER.active_session(emp_id),
                                    self._show_shift_status,
                                    lambda _e: self._shift_status_unavailable())
        allowed = self.get_allowed_screens()
        for key, btn in self.nav_buttons.items():
            btn.setVisible(key in allowed)
        for button, permitted in ((self.btn_getting_started, "inventory" in allowed),
                                  (self.btn_printer_setup, "settings" in allowed),
                                  (self.btn_shop_computers, "settings" in allowed)):
            self.utility_actions[button].setVisible(permitted)
            button.hide()
        if "pos" in allowed:
            self.on_nav_clicked("pos")
        zone_warning = clock_zone_warning()
        self.lbl_header_clock.setToolTip("Shop time" + (f"\n{zone_warning}" if zone_warning else ""))
        self.status_bar.showMessage(f"Signed in: {uname} • " + (
            "This PC's time zone differs from shop time; dates follow shop time" if zone_warning else "Ready"))

    def on_logout(self, confirm_fn=None):
        uname = self.current_user.get("username", "") if isinstance(self.current_user, dict) else ""
        if SessionState.get_instance().pending_checkout:
            QMessageBox.warning(self, "Check Pending Bill", "Confirm the pending bill on the sale screen before signing out. This prevents a bill being submitted under another cashier.")
            return
        cart = SessionState.get_instance().active_cart
        cart_warning = (
            f"\n\nWarning: there are {len(cart)} unsaved item(s) in the active cart. They will be lost unless you hold the sale first."
            if cart else ""
        )
        name_part = f" for {uname}" if uname else ""
        if confirm_fn is not None:
            reply = confirm_fn(
                self, "Sign Out", f"Sign out{name_part}?{cart_warning}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
        elif os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            reply = QMessageBox.StandardButton.Yes
        else:
            reply = QMessageBox.question(
                self, "Sign Out", f"Sign out{name_part}?{cart_warning}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
        if reply != QMessageBox.StandardButton.Yes:
            return
        from controllers.application_controller import ApplicationController
        ApplicationController.sign_out()
        SessionState.get_instance().clear_user()
        self.current_user = None
        self.user_badge.setText("User: Signed Out")
        self.status_bar.showMessage("Signed Out")
        self.hide()
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            from ui.screens.login_screen import LoginDialog
            login_dlg = LoginDialog()
            if login_dlg.exec() == QDialog.DialogCode.Accepted and SessionState.get_instance().current_user:
                self.set_active_user(SessionState.get_instance().current_user)
                self.show()
            else:
                self.close()
        else:
            self.close()
