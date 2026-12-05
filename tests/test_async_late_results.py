"""A background result that arrives after its screen was closed must be dropped.

Found by the every-key sweep: Customer Credit's list load finished after the
screen was deleted (as on sign-out or window close) and wrote to a deleted
QLineEdit, raising inside Qt's event delivery.
"""
import threading

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QWidget

from ui.app.async_tasks import AsyncTaskRunner


def test_result_for_a_closed_screen_is_not_delivered(qapp, qtbot):
    screen = QWidget()
    runner = AsyncTaskRunner(screen)
    release, delivered = threading.Event(), []
    runner.run(lambda: release.wait(5) and "late", delivered.append, delivered.append)
    screen.deleteLater()
    qapp.processEvents()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    release.set()
    qtbot.waitUntil(lambda: QThreadPool.globalInstance().activeThreadCount() == 0, timeout=5000)
    qapp.processEvents()
    assert delivered == []


def test_result_for_an_open_screen_is_still_delivered(qapp, qtbot):
    screen = QWidget()
    qtbot.addWidget(screen)
    delivered = []
    AsyncTaskRunner(screen).run(lambda: "ready", delivered.append)
    qtbot.waitUntil(lambda: delivered == ["ready"], timeout=5000)
