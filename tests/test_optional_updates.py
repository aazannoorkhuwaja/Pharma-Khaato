"""Offline-first, release authenticity and non-disruptive update notices."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture(autouse=True)
def windows_release_platform(monkeypatch):
    from core import version_service
    monkeypatch.setattr(version_service.platform, 'system', lambda: 'Windows')


def release(version='99.0.0', **changes):
    tag = 'v' + version
    name = f'Pharma-Khaato-{version}-Setup-Windows-x64.exe'
    return {'tag_name':tag, 'draft':False, 'prerelease':False, 'body':'Fixes stock counting and receipt layout.',
            'assets':[{'name':name}, {'name':name+'.sha256'}], **changes}


class Response:
    def __init__(self, value):
        self.value = value
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def read(self, size):
        return json.dumps(self.value).encode()[:size]


def test_update_uses_installed_version_and_official_page(fresh_db, monkeypatch):
    from core import version_service as service
    from config import ApplicationSettings
    calls = []
    def request(req, timeout):
        calls.append(req)
        assert timeout == 3.0
        return Response(release(html_url='https://malicious.invalid/install.exe'))
    monkeypatch.setattr(service.urllib.request, 'urlopen', request)
    info = service.check_update_status()['update']
    assert info['current_version'] == ApplicationSettings.APP_VERSION
    assert info['release_notes'].startswith('Fixes stock')
    assert info['download_url'] == 'https://github.com/aazannoorkhuwaja/Pharma-Khaato/releases/tag/v99.0.0'
    assert calls[0].data is None
    assert service.check_update_status()['status'] == 'deferred'
    assert len(calls) == 1
    assert service.check_update_status(force=True)['status'] == 'available'


@pytest.mark.parametrize('tag', ['v99.0.0-beta', 'v99.0.0/evil', '99', 'v99.0.0<script>', ''])
def test_invalid_and_prerelease_tags_are_not_updates(tag):
    from core.version_service import _release_info
    assert _release_info(release(tag_name=tag)) is None


@pytest.mark.parametrize('changes', [{'draft':True}, {'prerelease':True}, {'assets':[]}])
def test_draft_or_incomplete_windows_release_is_not_offered(changes):
    from core.version_service import _release_info
    assert _release_info(release(**changes)) is None


def test_current_version_is_not_an_update():
    from config import ApplicationSettings
    from core.version_service import _release_info
    assert _release_info(release(ApplicationSettings.APP_VERSION)) is None


def test_offline_check_never_blocks_later_reconnection(fresh_db, monkeypatch):
    from core import version_service as service
    def offline(*args, **kwargs):
        raise OSError('No internet')
    monkeypatch.setattr(service.urllib.request, 'urlopen', offline)
    assert service.check_update_status() == {'status':'offline'}
    assert not service._state_path().exists()
    monkeypatch.setattr(service.urllib.request, 'urlopen', lambda *a, **k:Response(release()))
    assert service.check_update_status()['status'] == 'available'
    assert service._state_path().exists()


def test_oversized_response_is_ignored(fresh_db, monkeypatch):
    from core import version_service as service
    monkeypatch.setattr(service, 'MAX_RESPONSE_BYTES', 20)
    monkeypatch.setattr(service.urllib.request, 'urlopen', lambda *a, **k:Response(release()))
    assert service.check_update_status()['status'] == 'offline'


def test_update_notice_waits_for_cart_and_pending_checkout(qapp, fresh_db, monkeypatch):
    from ui.dialogs import update_dialog as ui
    from ui.app.state.session_state import SessionState
    from PySide6.QtWidgets import QWidget
    from core.version_service import _release_info
    window = QWidget()
    window.current_user = {'id':1}
    window.show()
    notifier = ui.UpdateNotifier(window)
    state = SessionState.get_instance()
    previous = state.active_cart, state.pending_checkout
    created = []
    class Dialog:
        def __init__(self, info, parent):
            created.append(info)
        def setModal(self, value):
            pass
        def show(self):
            pass
        def isVisible(self):
            return True
    monkeypatch.setattr(ui, 'UpdateDialog', Dialog)
    try:
        state.active_cart = [{'name':'Medicine'}]
        state.pending_checkout = None
        notifier.pending = _release_info(release())
        notifier.offer()
        assert not created
        state.active_cart = []
        state.pending_checkout = {'token':'pending'}
        notifier.offer()
        assert not created
        state.pending_checkout = None
        notifier.offer()
        assert len(created) == 1 and notifier.pending is None
        assert not notifier.timer.isActive()  # headless smoke never phones home
    finally:
        state.active_cart, state.pending_checkout = previous
        window.close()


def test_notes_are_plain_text_and_later_does_not_open_browser(qapp, fresh_db, monkeypatch):
    from ui.dialogs import update_dialog as ui
    from core.version_service import _release_info
    info = _release_info(release(body='<script>evil()</script> Fixes stock.'))
    opened = Mock(return_value=True)
    monkeypatch.setattr(ui.QDesktopServices, 'openUrl', opened)
    dialog = ui.UpdateDialog(info)
    assert dialog.notes.toPlainText() == info['release_notes']
    dialog.reject()
    opened.assert_not_called()
    dialog.download(info['download_url'])
    opened.assert_called_once()


def test_automatic_checks_can_be_disabled_and_manual_check_still_works(qapp, fresh_db, monkeypatch):
    from controllers.update_controller import UpdateController
    from ui.dialogs.update_dialog import UpdateNotifier
    from PySide6.QtWidgets import QWidget
    assert UpdateController.set_enabled(False)
    assert not UpdateController.enabled()
    window = QWidget()
    window.current_user = {'id':1}
    notifier = UpdateNotifier(window)
    submitted = []
    notifier.tasks = SimpleNamespace(run=lambda *args:submitted.append(args))
    notifier.poll()
    assert not submitted
    notifier.poll(manual=True)
    assert len(submitted) == 1
    window.close()


def test_about_dialog_names_match_license(qapp, fresh_db):
    from config import ApplicationSettings
    from ui.dialogs.about_dialog import AboutDialog
    from PySide6.QtWidgets import QLabel
    from pathlib import Path
    license_text = (Path(__file__).resolve().parents[1] / 'LICENSE').read_text()
    dialog = AboutDialog(SimpleNamespace(poll=lambda **kwargs:None))
    text = ' '.join(label.text() for label in dialog.findChildren(QLabel))
    for builder in ApplicationSettings.BUILDERS:
        assert builder in license_text and builder in text
    dialog.close()


def test_linux_updates_require_linux_download_and_checksum(monkeypatch):
    from core import version_service as service
    monkeypatch.setattr(service.platform, 'system', lambda: 'Linux')
    assert service._release_info(release()) is None
    name = 'Pharma-Khaato-99.0.0-linux-x86_64.tar.gz'
    assert service._release_info(release(assets=[{'name':name}])) is None
    assert service._release_info(release(assets=[{'name':name}, {'name':name+'.sha256'}]))['latest_version'] == '99.0.0'


@pytest.mark.parametrize('corrupt', [False, True])
def test_direct_download_verifies_package_before_handoff(monkeypatch, tmp_path, corrupt):
    import hashlib
    import io
    from pathlib import Path
    from core import update_download as service

    name = 'Pharma-Khaato-99.0.0-linux-amd64.deb'
    payload = b'package fixture'
    checksum = hashlib.sha256(payload).hexdigest()
    base = f'https://github.com/{service.REPOSITORY}/releases/download/v99.0.0/{name}'
    responses = {base: b'changed' if corrupt else payload,
                 base + '.sha256': f'{checksum}  {name}\n'.encode()}
    monkeypatch.setattr(service.urllib.request, 'urlopen', lambda url, timeout: io.BytesIO(responses[url]))
    monkeypatch.setattr(service.tempfile, 'tempdir', str(tmp_path))
    info = dict(latest_version='99.0.0', tag='v99.0.0', package_name=name)
    if corrupt:
        with pytest.raises(ValueError, match='checksum'):
            service.download_package(info)
        assert not list(tmp_path.iterdir())
    else:
        assert Path(service.download_package(info)).read_bytes() == payload


def test_verified_update_requires_second_click_and_clear_checkout(qtbot, fresh_db, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt
    from ui.dialogs import update_dialog as ui
    from core.version_service import _release_info

    state = ui.SessionState.get_instance()
    monkeypatch.setattr(state, 'active_cart', [])
    monkeypatch.setattr(state, 'pending_checkout', None)
    installer = tmp_path / 'Setup.exe'
    installer.write_bytes(b'test fixture')
    download = Mock(return_value=str(installer))
    open_file = Mock(return_value=True)
    monkeypatch.setattr(ui.UpdateController, 'download', download)
    monkeypatch.setattr(ui.QDesktopServices, 'openUrl', open_file)
    monkeypatch.setattr(ui.QMessageBox, 'information', Mock())

    info = _release_info(release())
    dialog = ui.UpdateDialog(info)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.mouseClick(dialog.install_button, Qt.LeftButton)
    qtbot.waitUntil(lambda: dialog.install_button.text() == 'Start Installer')
    download.assert_called_once_with(info)
    open_file.assert_not_called()

    state.pending_checkout = {'token': 'unconfirmed-sale'}
    qtbot.mouseClick(dialog.install_button, Qt.LeftButton)
    open_file.assert_not_called()
    state.pending_checkout = None
    qtbot.mouseClick(dialog.install_button, Qt.LeftButton)
    open_file.assert_called_once()
    assert Path(open_file.call_args.args[0].toLocalFile()) == installer


def test_linux_update_is_saved_where_app_center_and_the_shop_can_find_it(monkeypatch, tmp_path):
    """2.5.2 saved the package in a private /tmp folder that the App Center snap cannot read."""
    import hashlib
    import io
    from core import update_download as service

    name = 'Pharma-Khaato-99.0.0-linux-amd64.deb'
    payload = b'package fixture'
    base = f'https://github.com/{service.REPOSITORY}/releases/download/v99.0.0/{name}'
    responses = {base: payload, base + '.sha256': f'{hashlib.sha256(payload).hexdigest()}  {name}\n'.encode()}
    monkeypatch.setattr(service.urllib.request, 'urlopen', lambda url, timeout: io.BytesIO(responses[url]))
    monkeypatch.setattr(service.platform, 'system', lambda: 'Linux')
    # Path.home() ignores HOME on Windows, where CI also runs this test.
    monkeypatch.setattr(service.Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('XDG_CONFIG_HOME', raising=False)
    (tmp_path / 'Downloads').mkdir()
    info = dict(latest_version='99.0.0', tag='v99.0.0', package_name=name)
    first = Path(service.download_package(info))
    assert first == tmp_path / 'Downloads' / name and first.read_bytes() == payload
    # A second download of the same update replaces the earlier copy instead of failing.
    assert Path(service.download_package(info)) == first
    assert sorted(p.name for p in first.parent.iterdir()) == [name]


@pytest.mark.parametrize('name', ['Pharma-Khaato-99.0.0-linux-amd64.deb', 'Pharma-Khaato-99.0.0-linux-x86_64.tar.gz'])
def test_linux_install_command_closes_installs_and_reopens(tmp_path, name):
    import shlex
    from core.update_download import linux_install_command

    path = tmp_path / "Owner's Downloads" / name
    command = linux_install_command(str(path))
    assert '\n' not in command
    assert shlex.quote(str(path)) in command
    assert "pkill -x 'pharma[-_]khaato'" in command
    assert 'setsid -f' in command
    if name.endswith('.deb'):
        # Ask for the password before closing the app, so a cancelled prompt leaves it running.
        assert command.startswith('sudo -v && ')
        assert 'sudo apt install -y ' in command
    else:
        assert 'sudo' not in command
        assert '/install.sh' in command


def test_linux_update_shows_one_command_instead_of_opening_app_center(qtbot, fresh_db, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from ui.dialogs import update_dialog as ui
    from core.update_download import linux_install_command

    state = ui.SessionState.get_instance()
    monkeypatch.setattr(state, 'active_cart', [])
    monkeypatch.setattr(state, 'pending_checkout', None)
    package = tmp_path / 'Pharma-Khaato-99.0.0-linux-amd64.deb'
    package.write_bytes(b'test fixture')
    monkeypatch.setattr(ui.UpdateController, 'download', Mock(return_value=str(package)))
    open_file = Mock(return_value=True)
    monkeypatch.setattr(ui.QDesktopServices, 'openUrl', open_file)
    shown = []
    monkeypatch.setattr(ui.LinuxInstallDialog, 'exec', lambda self: shown.append(self) or 0)

    dialog = ui.UpdateDialog(dict(release_notes='notes', latest_version='99.0.0', current_version='2.5.2',
                                  download_url='https://example.invalid', package_name=package.name))
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.mouseClick(dialog.install_button, Qt.LeftButton)
    qtbot.waitUntil(lambda: dialog.install_button.text() == 'Show Install Command')
    qtbot.mouseClick(dialog.install_button, Qt.LeftButton)
    open_file.assert_not_called()
    assert len(shown) == 1
    assert shown[0].command.text() == linux_install_command(str(package))
    assert shown[0].command.isReadOnly()
    qtbot.mouseClick(shown[0].copy_button, Qt.LeftButton)
    assert QApplication.clipboard().text() == linux_install_command(str(package))
