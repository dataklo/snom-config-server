import subprocess
import getpass
import json
from pathlib import Path
import re
import secrets
import sys
import tempfile
import xml.etree.ElementTree as ET

SETTINGS = Path('/etc/snom-config/hosting.json')
PUBLIC = Path(__file__).resolve().parents[1] / 'public'
GROUPS = ('fkey', 'global-settings', 'sip-settings')


def vpn_users(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Doppelter JSON-Schlüssel.')
        return obj

    try:
        users = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)
        if not isinstance(users, dict):
            raise ValueError
        normalized = {}
        for address, entry in users.items():
            mac = address.replace(':', '').replace('-', '').upper()
            if not re.fullmatch('[0-9A-F]{12}', mac) or mac in normalized:
                raise ValueError
            if not isinstance(entry, dict) or type(entry.get('enabled', True)) is not bool:
                raise ValueError
            if entry.keys() - {'name', 'username', 'password', 'enabled'}:
                raise ValueError
            for field in ('name', 'username', 'password'):
                value = entry.get(field)
                if not isinstance(value, str) or not re.fullmatch(r'[^\r\n\x00]+', value):
                    raise ValueError
                value.encode('utf-8')
            normalized[mac] = entry
        return normalized
    except (ValueError, RecursionError):
        raise ValueError('vpn-users.json ungültig. MAC, doppelte Schlüssel und Felder prüfen.') from None


def configuration(source):
    files = []
    for group in GROUPS:
        folder = source / group
        if group == 'sip-settings' and not folder.exists():
            continue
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
    files.append(('', mac))
    vpn = source / 'vpn'
    if vpn.is_dir():
        from snapshot import VPN_PATH

        for path in sorted(vpn.rglob('*')):
            relative = path.relative_to(source)
            if not VPN_PATH.fullmatch(relative.as_posix()):
                continue
            if path.resolve() != source.resolve() / relative or not path.is_file():
                raise ValueError('Unsicherer VPN-Pfad.')
            if not 0 < path.stat().st_size <= 262144:
                raise ValueError('Ungültige VPN-Dateigröße.')
            if path.name == 'vpn-users.json':
                vpn_users(path)
            if path.parent.name == 'pass' and not re.fullmatch(
                    rb'[^\r\n\x00]+\r?\n[^\r\n\x00]+(?:\r?\n)?', path.read_bytes()):
                raise ValueError('VPN-Zugangsdaten müssen genau zwei Zeilen enthalten.')
            files.append((relative.parent.as_posix(), path))
    return files


def request(settings, directory, step, *args, name=''):
    host = settings['host']
    if not re.fullmatch(r'[A-Za-z0-9.-]+', host):
        raise ValueError('Nur den FTP-Hostnamen angeben.')
    login = settings['user'] + ':' + settings['password']
    if '\n' in login or '\r' in login or ':' in settings['user']:
        raise ValueError('Ungültige FTP-Zugangsdaten.')
    # Read credentials from stdin, keeping them out of argv and logs.
    escaped = login.replace('\\', '\\\\').replace('"', '\\"')
    url = f"ftp://{host}:{settings['port']}/{directory}{name}"
    result = subprocess.run(
        ['curl', '-q', '--ssl-reqd', '--config', '-', '--silent', '--show-error',
         '--connect-timeout', '20', '--max-time', '120', '--globoff', *args, url],
        input=f'user = "{escaped}"\n'.encode(), capture_output=True)
    if result.returncode:
        if result.returncode == 67:
            raise PermissionError(f'{step}: FTP-Anmeldung abgelehnt (curl 67).')
        raise OSError(f'{step}: curl {result.returncode}: '
                      + result.stderr.decode(errors='replace').strip())
    return result.stdout


def publish(settings, source=None, *, vpn_only=False):
    if vpn_only:
        files = [('www', PUBLIC / name) for name in
                 ('vpn.php', 'vpn-settings.php', 'vpn-download.php')]
        if source is not None or not all(path.is_file() for _, path in files):
            raise ValueError('VPN-Update aus dem vollständigen Checkout starten.')
    elif source:
        files = configuration(source)
    else:
        files = [('www', p) for p in sorted(PUBLIC.glob('*.php'))]
    root = settings['root']
    base = '' if root == '.' else root + '/'
    request(settings, '', 'Anmeldung und Verzeichnisliste')
    if not source:
        folders = ['www', 'config/vpn/pass', 'config/vpn/state', 'config/vpn/clients']
        if not vpn_only:
            folders.extend(f'config/{g}' for g in GROUPS)
        for folder in folders:
            request(settings, base + folder + '/', 'Ordner ' + folder, '--ftp-create-dirs')
        vpn = base + 'config/vpn/'
        listing = request(settings, vpn, 'VPN-Verzeichnis prüfen', '--list-only')
        names = {line.rstrip(b'/').split(b'/')[-1] for line in listing.splitlines()}
        if not {b'clients', b'pass', b'state'} <= names:
            raise OSError('VPN-Verzeichnisliste unvollständig. Bitte FTPS-Rechte prüfen.')
        if vpn_only:
            print('FTPS-Ziel ab Login:', vpn)
            for name in ('ca.crt', 'ta.key', 'client.crt', 'client.key'):
                if name.encode() not in names:
                    print('Fehlt im VPN-Hauptordner:', name)
            print('Alternativ für client.crt und client.key: clients/MAC/')
        if b'vpn.cnf' in names:
            print(vpn + 'vpn.cnf vorhanden, bleibt unverändert.')
        else:
            template = PUBLIC.parent / 'config/vpn/vpn.cnf'
            if not template.is_file() or template.is_symlink():
                raise ValueError('Vorlage config/vpn/vpn.cnf fehlt im Checkout.')
            files.insert(0, ('config/vpn', template))
    for group, path in files:
        directory = base + ('config/' if source else '') + (group + '/' if group else '')
        tmp = '.snom-' + secrets.token_hex(12) + path.suffix
        step = directory + path.name
        try:
            request(settings, directory, 'Upload ' + step, '--ftp-create-dirs',
                    '--upload-file', str(path), name=tmp)
            headers = request(settings, directory, 'Größe ' + step, '--head', name=tmp)
            size = re.search(rb'(?im)^Content-Length: (\d+)', headers)
            if not size or int(size[1]) != path.stat().st_size:
                raise OSError('Dateigröße stimmt nicht überein: ' + step)
            request(settings, directory, 'Umbenennen ' + step,
                    '--quote', '-RNFR ' + tmp, '--quote', '-RNTO ' + path.name)
            if group == 'config/vpn':
                print(step + ' neu angelegt.')
        except OSError:
            try:
                request(settings, directory, 'Aufräumen', '--quote', '-DELE ' + tmp)
            except OSError:
                pass
            raise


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
    while True:
        try:
            publish(settings)
            break
        except PermissionError as exc:
            print(exc)
            if input('Anmeldung erneut versuchen [ja/Nein]? ') != 'ja':
                raise SystemExit('Einrichtung abgebrochen.')
            settings['user'] = input('FTP-Benutzer: ').strip() or settings['user']
            settings['password'] = getpass.getpass('FTP-Passwort: ')
    SETTINGS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=SETTINGS.parent, delete=False) as out:
        json.dump(settings, out)
    Path(out.name).replace(SETTINGS)
    print('FTPS bereit. Verzeichnisse und PHP-Dateien eingerichtet.')


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['setup']:
            setup()
        elif sys.argv[1:] == ['--vpn-update']:
            publish(json.loads(SETTINGS.read_text()), vpn_only=True)
            print('VPN-Update erfolgreich: 3 PHP-Dateien per FTPS hochgeladen.')
        elif len(sys.argv) != 2 or sys.argv[1].startswith('-'):
            sys.exit('Aufruf: hosting.py setup | --vpn-update | KONFIGURATIONSORDNER')
        else:
            publish(json.loads(SETTINGS.read_text()), Path(sys.argv[1]))
    except (OSError, ValueError, ET.ParseError) as exc:
        sys.exit(f'FTPS/Konfiguration: {exc}')
