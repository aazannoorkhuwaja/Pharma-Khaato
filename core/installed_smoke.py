"""Installed-build verification in a disposable shop, never the operator's data."""

def _progress(stage):
    """Record only stage names, never shop data, outside the disposable folder."""
    import json
    import os
    from pathlib import Path
    target = os.environ.get('PHARMA_KHAATO_SMOKE_PROGRESS')
    if target:
        with Path(target).open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'stage': stage}) + '\n')


def _close_temporary_log_handlers(directory):
    """Release only this check's files so Windows can remove its test folder."""
    import logging
    from pathlib import Path
    root = Path(directory).resolve()
    loggers = [logging.getLogger()] + [value for value in logging.Logger.manager.loggerDict.values()
                                     if isinstance(value, logging.Logger)]
    for logger in loggers:
        for handler in list(logger.handlers):
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).resolve().is_relative_to(root):
                logger.removeHandler(handler)
                handler.close()


def _dispose_windows(app, widgets):
    """Destroy owned windows before Qt's interpreter-exit cleanup runs.

    close() only hides a QWidget. Python signal callbacks can retain hidden
    windows until interpreter shutdown, when native Qt teardown order is unsafe.
    """
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from shiboken6 import isValid
    # Finish workers before disposing their result receivers.
    if not QThreadPool.globalInstance().waitForDone(15000):
        raise RuntimeError("Background screen checks did not finish before window cleanup.")
    app.processEvents()
    for widget in widgets:
        if isValid(widget):
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    widgets.clear()


def run():
    import os
    import tempfile
    import importlib
    from pathlib import Path
    from core.path_manager import PathManager
    from core import db_engine

    previous = os.environ.get('PHARMA_KHAATO_DATA_DIR')
    previous_server = os.environ.get('PHARMA_KHAATO_SHOP_SERVER')
    with tempfile.TemporaryDirectory(prefix='pharma-installed-check-') as directory:
        db_engine.close_all_connections()
        os.environ['PHARMA_KHAATO_DATA_DIR'] = directory
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        # Explicit environment-based counter routing must not reach a real shop.
        os.environ['PHARMA_KHAATO_SHOP_SERVER'] = '1'
        PathManager._BASE_DATA_DIR = None
        app = None
        widgets = []
        try:
            _progress('imports')
            from core.inventory_service import register_supplier, register_product, add_batch, search_products
            from core.cash_session_service import open_session
            from core.pos_service import CheckoutRequest, POSTransactionEngine
            from core.settings_service import SettingsService
            from core.receipt_service import receipt_for_sale
            from core.lan_service import ensure_shop_certificate
            from PySide6.QtWidgets import QApplication, QDialog
            from PySide6.QtTest import QTest
            from ui.app.state.session_state import SessionState

            def require(result):
                if not result[0]:
                    raise RuntimeError(str(result[1]))
                return result[1]

            _progress('owner_setup')
            from controllers.application_controller import ApplicationController
            from ui.screens.first_run_wizard import FirstRunWizardDialog
            app = QApplication.instance() or QApplication([])
            startup = ApplicationController()
            if not startup.needs_first_run_setup():
                raise RuntimeError('A fresh shop unexpectedly contains an account before setup.')
            setup = FirstRunWizardDialog(show_message_box=False)
            widgets.append(setup)
            for name, value in [('txt_name', 'Installed Check Pharmacy'), ('txt_address', 'Check Street'),
                                ('txt_phone', '03000000000'), ('txt_fname', 'Installed'),
                                ('txt_lname', 'Check'), ('txt_user', 'installed-check'),
                                ('txt_pass', 'CheckOnly-8472')]:
                getattr(setup, name).setText(value)
            setup.show()
            app.processEvents()
            setup.on_submit()
            if setup.result() != QDialog.Accepted or startup.needs_first_run_setup():
                raise RuntimeError('The owner setup screen did not create the first account.')
            _progress('login')
            from ui.screens.login_screen import LoginDialog
            import time
            sign_in = LoginDialog()
            widgets.append(sign_in)
            sign_in.txt_username.setText('installed-check')
            sign_in.txt_password.setText('CheckOnly-8472')
            sign_in.show()
            sign_in.handle_login()
            deadline = time.monotonic() + 15
            while sign_in._signing_in and time.monotonic() < deadline:
                QTest.qWait(25)
            if sign_in.result() != QDialog.Accepted or not sign_in.user_data:
                raise RuntimeError('The sign-in screen could not use the newly created owner account.')
            user = sign_in.user_data
            employee = user['id']
            assert SettingsService.update_settings({'default_tax_rate': '0', 'receipt_auto_print': '0'}, actor_id=employee)
            _progress('stock_and_cash')
            require(register_supplier('Check Supplier', '03000000000'))
            require(register_product('Check Medicine 500mg', 15, barcode='CHECK-001'))
            require(add_batch(1, 1, 20, '2099-12-31', employee_id=employee, sale_price=15))
            require(open_session(employee, 100))
            product = search_products('CHECK-001')[0]
            request = CheckoutRequest('WALKIN', employee, [{'prod_id':product[0], 'name':product[1], 'price':15, 'qty':2, 'batch_id':product[3], 'subtotal':30}], total=30, cash_received=50, checkout_token='installed-check-once')
            _progress('checkout_and_retry')
            sale = POSTransactionEngine.process_checkout(request)
            if not sale.success or sale.change_due != 20:
                raise RuntimeError(sale.message)
            repeated = POSTransactionEngine.process_checkout(request)
            assert repeated.purchase_id == sale.purchase_id and repeated.duplicate
            _progress('receipt')
            assert receipt_for_sale(sale.purchase_id)['receipt_text']
            _progress('release_2_5_3_services')
            from core.code128 import encode
            from core.label_service import label_data
            from core.product_search_service import same_salt_alternatives
            from core.profit_report import get_profit_report
            from core.report_export import write_csv
            from core.whatsapp_link import receipt_link
            profit = get_profit_report('2000-01-01', '2099-12-31')
            # The check batch has no cost entered, so the sale is listed as uncosted, not as profit.
            if 'Check Medicine 500mg' not in profit['uncosted_products'] or not profit['uncosted_revenue']:
                raise RuntimeError('The profit report did not include the installed check sale.')
            link = receipt_link(sale.purchase_id, '0300 1234567')
            assert str(link['url']).startswith('https://wa.me/923001234567?text=')
            label = label_data(product[0])
            assert label['barcode'] == 'CHECK-001' and encode(label['barcode'])
            assert isinstance(same_salt_alternatives('Check Medicine'), list)
            export = Path(directory) / 'installed-check-export.csv'
            write_csv(str(export), [('Check', ['Item', 'Value'], [['Total', '30']])])
            assert export.read_bytes().startswith(b'\xef\xbb\xbf')
            _progress('backup_and_legacy_history')
            from core.backup_service import backup_database, _validate_sqlite_database
            snapshot = require(backup_database('installed_check'))
            assert _validate_sqlite_database(snapshot)[0]
            # Historical shops may contain this redundant pre-renumbering name.
            # Exercise packaged SQL lookup, not just the fresh-store happy path.
            with db_engine.get_db(immediate=True) as (_, cursor):
                cursor.execute("INSERT INTO schema_migrations(version,applied_at) VALUES(%s,%s)",
                               ('014_ui_performance_indexes.sql', 'installed-fixture'))
            legacy_snapshot = require(backup_database('installed_legacy_check'))
            assert _validate_sqlite_database(legacy_snapshot)[0]
            _progress('certificate')
            ensure_shop_certificate(Path(directory) / 'tls', ['localhost'])
            _progress('qt_application')
            app = QApplication.instance() or QApplication([])
            SessionState.get_instance().set_user(user)
            screens = [
                ('pos_screen', 'POSScreen'), ('inventory_screen', 'InventoryScreen'),
                ('customer_screen', 'CustomerScreen'), ('khatoo_screen', 'KhatooScreen'),
                ('cash_session_screen', 'CashSessionScreen'), ('reports_screen', 'ReportsScreen'),
                ('returns_screen', 'ReturnsScreen'), ('settings_screen', 'SettingsScreen'),
            ]
            for module, name in screens:
                _progress('screen:' + module)
                widget = getattr(importlib.import_module('ui.screens.' + module), name)(show_message_box=False)
                widget.resize(1024, 768)
                widget.show()
                widgets.append(widget)
                QTest.qWait(100)
                app.processEvents()
            from types import SimpleNamespace
            from config import ApplicationSettings
            from ui.dialogs.about_dialog import AboutDialog
            from ui.dialogs.update_dialog import UpdateDialog
            _progress('brand_and_label_dialog')
            from ui.theme.brand import brand_pixmap
            from ui.widgets.label_print_dialog import LabelPrintDialog
            if brand_pixmap(64).isNull():
                raise RuntimeError('The Pharma Khaato logo did not load from the installed files.')
            labels = LabelPrintDialog(product[0])
            widgets.append(labels)
            labels.show()
            app.processEvents()
            labels.close()
            _progress('about_and_update_dialogs')
            about = AboutDialog(SimpleNamespace(poll=lambda **kwargs: None))
            widgets.append(about)
            notice = UpdateDialog({'latest_version': '99.0.0', 'current_version': ApplicationSettings.APP_VERSION,
                                  'release_notes': 'Installed dialog verification only.',
                                  'download_url': 'https://github.com/aazannoorkhuwaja/Pharma-Khaato/releases'})
            widgets.append(notice)
            for dialog in (about, notice):
                dialog.show()
                app.processEvents()
                dialog.close()
            from PySide6.QtCore import QThreadPool
            _progress('finish_workers')
            import time
            deadline = time.monotonic() + 15
            pool = QThreadPool.globalInstance()
            while True:
                app.processEvents()
                if pool.waitForDone(50):
                    app.processEvents()
                    if pool.activeThreadCount() == 0:
                        break
                if time.monotonic() >= deadline:
                    raise RuntimeError('Background screen checks did not finish within 15 seconds.')
            _dispose_windows(app, widgets)
            SessionState.get_instance().clear_user()
            print('PASS: installed migrations, first-use owner setup, login, stock, cash, checkout/retry, receipt, fresh/legacy backups, TLS certificate, eight screens, 2.5.3 profit/labels/WhatsApp/export/logo, credits and update dialogs')
            return 0
        finally:
            _progress('cleanup')
            if app is not None and widgets:
                _dispose_windows(app, widgets)
            db_engine.close_all_connections()
            from core.store_ownership import release_store
            release_store(Path(directory) / 'data' / 'pharmacy_db.sqlite')
            _close_temporary_log_handlers(directory)
            PathManager._BASE_DATA_DIR = None
            if previous_server is None:
                os.environ.pop('PHARMA_KHAATO_SHOP_SERVER', None)
            else:
                os.environ['PHARMA_KHAATO_SHOP_SERVER'] = previous_server
            if previous is None:
                os.environ.pop('PHARMA_KHAATO_DATA_DIR', None)
            else:
                os.environ['PHARMA_KHAATO_DATA_DIR'] = previous
