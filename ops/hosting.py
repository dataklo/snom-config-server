import ftplib
import getpass
import json
from pathlib import Path
import re
import secrets
import ssl
import sys
import tempfile
import xml.etree.ElementTree as ET

SETTINGS = Path('/etc/snom-config/hosting.json')
PUBLIC = Path(__file__).resolve().parents[1] / 'public'
GROUPS = ('fkey', 'global-settings')


def enter(ftp, name):
    try:
        ftp.cwd(name)
    except ftplib.error_perm as exc:
        if not str(exc).startswith('550'):
            raise
        ftp.mkd(name)
        ftp.cwd(name)


def upload(ftp, path):
    tmp = '.snom-' + secrets.token_hex(12) + path.suffix
    try:
        with path.open('rb') as src:
            ftp.storbinary('STOR ' + tmp, src)
        if ftp.size(tmp) != path.stat().st_size:
            raise OSError('Dateigröße stimmt nicht überein.')
        ftp.rename(tmp, path.name)
    except Exception:
        try:
            ftp.delete(tmp)
        except ftplib.all_errors:
            pass
        raise


def configuration(source):
    files = []
    for group in GROUPS:
        folder = source / group
        if not (folder / 'default.xml').is_file():
            raise ValueError(f'{group}/default.xml fehlt.')
        for path in sorted(folder.glob('*.xml')):
            if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]*\.xml', path.name):
                raise ValueError('Ungültiger XML-Dateiname.')
            ET.parse(path)
            files.append((group, path))
    mac = next((source / n for n in ('mac.json', 'macs.json') if (source / n).is_file()), None)
    if mac is None or not isinstance(json.loads(mac.read_text()), dict):
        raise ValueError('MAC-Zuordnung fehlt oder ist ungültig.')
    return files + [('', mac)]


def publish(settings, source=None):
    files = configuration(source) if source else []
    with ftplib.FTP_TLS(context=ssl.create_default_context(), timeout=45) as ftp:
        ftp.connect(settings['host'], settings['port'])
        ftp.login(settings['user'], settings['password'])
        ftp.prot_p()
        for part in Path(settings['root']).parts:
            enter(ftp, part)
        base = ftp.pwd()
        enter(ftp, 'www')
        if not source:
            for path in sorted(PUBLIC.glob('*.php')):
                upload(ftp, path)
        ftp.cwd(base)
        enter(ftp, 'config')
        private = ftp.pwd()
        for group in GROUPS:
            enter(ftp, group)
            ftp.cwd(private)
        for group, path in files:
            ftp.cwd(private)
            if group:
                ftp.cwd(group)
            upload(ftp, path)


def setup():
    host = input('FTP-Server (Hostname für FTPS): ').strip()
    user = input('FTP-Benutzer: ').strip()
    password = getpass.getpass('FTP-Passwort: ')
    port = int(input('FTPS-Port [21]: ') or '21')
    root = input('Zielordner ab FTP-Login [snom]: ').strip() or 'snom'
    if not host or not user or not password or not 1 <= port <= 65535:
        raise ValueError('Unvollständige Zugangsdaten oder ungültiger Port.')
    if root != '.' and not re.fullmatch(r'[\w-][\w.-]*(/[\w-][\w.-]*)*', root):
        raise ValueError('Relativen Ordner oder . für das Login-Verzeichnis angeben.')
    print(f'Ziel: {host}/{root}/www und config. Gleichnamige Projektdateien werden ersetzt.')
    if input('Ziel exklusiv reserviert und config vor Webzugriff geschützt [ja/Nein]? ') != 'ja':
        raise SystemExit('Einrichtung vor dem Upload abgebrochen.')
    settings = dict(host=host, user=user, password=password, port=port, root=root)
    publish(settings)
    SETTINGS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=SETTINGS.parent, delete=False) as out:
        json.dump(settings, out)
    Path(out.name).replace(SETTINGS)
    print('FTPS bereit. Verzeichnisse und PHP-Dateien eingerichtet.')


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['setup']:
            setup()
        else:
            publish(json.loads(SETTINGS.read_text()), Path(sys.argv[1]))
    except ftplib.all_errors + (ValueError, ET.ParseError) as exc:
        sys.exit(f'FTPS/Konfiguration: {exc}')
