"""Closing the app destroys its windows before Python's exit cleanup.

2.5.2 on Ubuntu Wayland ended with a segmentation fault inside PySide's
destroyQCoreApplication after a normal exit, because windows were still alive
when the interpreter shut down.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QMainWindow  # noqa: E402
from shiboken6 import isValid  # noqa: E402

from ui.app.application import dispose_top_level_windows  # noqa: E402


def test_dispose_destroys_every_top_level_window():
    app = QApplication.instance() or QApplication([])
    window = QMainWindow()
    dialog = QDialog(window)
    hidden = QDialog()  # closed dialogs are only hidden and stay alive
    hidden.show()
    hidden.close()
    window.show()
    dialog.show()
    # Python callbacks often keep windows referenced until interpreter exit.
    window.destroyed.connect(lambda *_: None)

    dispose_top_level_windows(app, worker_wait_ms=1000)

    assert not isValid(window)
    assert not isValid(dialog)
    assert not isValid(hidden)
    assert [w for w in app.topLevelWidgets() if w in (window, dialog, hidden)] == []


def test_run_app_disposes_windows_after_the_event_loop():
    import inspect
    import ui.app.application as application

    source = inspect.getsource(application.run_app)
    assert "result = app.exec()" in source
    assert source.index("result = app.exec()") < source.index("dispose_top_level_windows(app)")
