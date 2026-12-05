"""Stage an official release package for the native installer."""
import hashlib
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import tempfile
import urllib.request

from core.version_service import REPOSITORY, _parse_version

MAX_PACKAGE_BYTES = 512 * 1024 * 1024


def _linux_downloads_folder():
    """The user's Downloads folder, which App Center and the owner can both see.

    A private /tmp folder is invisible to sandboxed (snap) apps and is emptied on restart.
    """
    home = Path.home()
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'user-dirs.dirs'
    folder = home / 'Downloads'
    try:
        for line in config.read_text(encoding='utf-8').splitlines():
            if line.startswith('XDG_DOWNLOAD_DIR='):
                value = line.split('=', 1)[1].strip().strip('"').replace('$HOME', str(home))
                if value.startswith('/') and Path(value) != home:
                    folder = Path(value)
    except (OSError, UnicodeDecodeError):
        pass
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        folder = home
    return folder


def linux_install_command(path):
    """One Terminal command that closes Pharma Khaato, installs the verified package and reopens it."""
    package = shlex.quote(str(path))
    # Launched from the menu the process is named pharma-khaato (the symlink); directly, pharma_khaato.
    close = "pkill -x 'pharma[-_]khaato'; sleep 1"
    reopen = 'setsid -f pharma-khaato >/dev/null 2>&1'
    if str(path).endswith('.deb'):
        # Ask for the password first: a cancelled prompt must leave the app running.
        return f'sudo -v && {{ {close}; sudo apt install -y {package} && {reopen}; }}'
    return (f'{close}; D=$(mktemp -d) && tar -xzf {package} -C "$D" && sh "$D"/*/install.sh '
            f'&& rm -rf "$D" && setsid -f "$HOME/.local/bin/pharma-khaato" >/dev/null 2>&1')


def download_package(info):
    version = info['latest_version']
    tag = info['tag']
    name = info['package_name']
    if not _parse_version(version) or tag not in (version, 'v' + version):
        raise ValueError('Invalid release version.')
    if name not in {f'Pharma-Khaato-{version}-{suffix}' for suffix in
                    ('Setup-Windows-x64.exe', 'linux-amd64.deb', 'linux-x86_64.tar.gz')}:
        raise ValueError('Invalid installer name.')
    url = f'https://github.com/{REPOSITORY}/releases/download/{tag}/{name}'
    with urllib.request.urlopen(url + '.sha256', timeout=15) as response:
        checksum = response.read(1025)
    match = re.fullmatch(rb'([0-9a-fA-F]{64})\s+\*?' + re.escape(name.encode()) + rb'\s*', checksum)
    if not match or len(checksum) > 1024:
        raise ValueError('Invalid installer checksum file.')
    linux = platform.system() == 'Linux'
    directory = _linux_downloads_folder() if linux else Path(tempfile.mkdtemp(prefix='pharma-update-'))
    target = directory / name
    partial = directory / (name + '.part')
    try:
        digest = hashlib.sha256()
        total = 0
        partial.unlink(missing_ok=True)
        with urllib.request.urlopen(url, timeout=30) as response, partial.open('xb') as dest:
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > MAX_PACKAGE_BYTES:
                    raise ValueError('Installer exceeds the download limit.')
                dest.write(block)
                digest.update(block)
        if not total or digest.hexdigest() != match[1].decode().lower():
            raise ValueError('Installer checksum did not match.')
        os.replace(partial, target)
        if name.endswith('.exe'):
            powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
            subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command',
                            "if ((Get-AuthenticodeSignature -LiteralPath $env:PHARMA_UPDATE_FILE).Status -ne 'Valid') {exit 1}"],
                           env=dict(os.environ, PHARMA_UPDATE_FILE=str(target)), check=True, timeout=45)
        return str(target)
    except Exception:
        partial.unlink(missing_ok=True)
        if not linux:
            shutil.rmtree(directory, ignore_errors=True)
        raise
