"""Interactive setup, read-only validation and scheduled publication."""
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from zipfile import BadZipFile
from http.client import HTTPException

import hosting
import snapshot

CONFIG = Path('/etc/snom-config/source.json')
STATE = Path('/var/lib/snom-config-server')
ERRORS = (OSError, ValueError, BadZipFile, ET.ParseError, HTTPException, KeyError)


def save(path, data):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        json.dump(data, out)
    Path(out.name).replace(path)


def prompt(label, default):
    return input(f'{label} [{default}]: ').strip() or default


def read_token():
    value = getpass.getpass('GitHub-Token oder @/absoluter/Dateipfad: ').strip()
    if value.startswith('@/'):
        value = Path(value[1:]).read_text().strip()
    if not re.fullmatch('[a-zA-Z0-9_]+', value):
        raise ValueError('Token fehlt oder enthält unerwartete Zeichen.')
    return value


def decrypt_users(folder):
    encrypted = folder / 'vpn/vpn-users.json.age'
    if not encrypted.is_file():
        return
    target = encrypted.with_suffix('')
    if target.exists():
        raise ValueError('Nur eine Version von vpn-users.json hinterlegen.')
    identity = CONFIG.with_name('vpn-users.agekey')
    if not identity.is_file() or identity.stat().st_mode & 0o077:
        raise ValueError('Private age-Identität fehlt oder hat zu offene Rechte (0600).')
    try:
        result = subprocess.run(
            ['age', '--decrypt', '-i', str(identity), str(encrypted)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError('age konnte nicht ausgeführt werden.') from None
    if result.returncode:
        raise ValueError('vpn-users.json.age konnte nicht entschlüsselt werden.')
    target.write_bytes(result.stdout)


def prepare(source, sha, folder, *, vpn=False):
    data = snapshot.download(source['repo'], sha, source['token'])
    snapshot.stage(data, folder, vpn=vpn)
    if vpn:
        decrypt_users(folder)
    files = hosting.configuration(folder)
    if vpn:
        count = sum(group.startswith('vpn') for group, _ in files)
        passwords = sum(group == 'vpn/pass' for group, _ in files)
        print(f'Git-Quelle: {count} VPN-Dateien, davon {passwords} MAC-Passwortdateien.')
        for name in ('vpn.cnf', 'ca.crt', 'ta.key', 'client.crt', 'client.key'):
            if not (folder / 'vpn' / name).is_file():
                print(f'Fehlt in Git unter config/vpn/: {name}')
        registry = folder / 'vpn/vpn-users.json'
        if registry.is_file():
            users = hosting.vpn_users(registry)
            active = sum(entry.get('enabled', True) for entry in users.values())
            print(f'vpn-users.json: {len(users)} Geräte, davon {active} aktiv.')
        elif not passwords:
            print('Keine VPN-Passwortdateien in Git erkannt.')
    path = folder / 'global-settings/default.xml'
    tree = ET.parse(path)
    for node in tree.iter():
        key = node.tag.rsplit('}', 1)[-1]
        if key in ('http_user', 'http_pass'):
            node.text = source[key]
    tree.write(path, encoding='utf-8', xml_declaration=True)
    ET.parse(path)
    print(f'{sha[:12]} geprüft, {len(files)} Dateien.')


def head(source):
    return snapshot.revision(source['repo'], source['branch'], source['token'])


def configure():
    repo = prompt('GitHub-Repository', 'dataklo/lbs-snom-config')
    repo = repo.removeprefix('https://github.com/').removeprefix('git@github.com:').removesuffix('.git')
    branch = prompt('Branch', 'main')
    while True:
        try:
            token = read_token()
            sha = snapshot.revision(repo, branch, token)
            print('Branch lesbar.')
            break
        except (ValueError, OSError) as exc:
            print(exc)
            if prompt('Token erneut eingeben?', 'ja') != 'ja':
                raise SystemExit(1)
    user = prompt('Telefon-HTTP-Benutzer', 'root')
    password = getpass.getpass('Telefon-HTTP-Passwort: ')
    if not password:
        raise ValueError('Telefonpasswort fehlt.')
    source = dict(repo=repo, branch=branch, token=token, http_user=user,
                  http_pass=password, generation=secrets.token_hex(16))
    with tempfile.TemporaryDirectory() as tmp:
        prepare(source, sha, Path(tmp))
    save(CONFIG, source)
    print('Quelle geprüft und gespeichert.')


def sync(mode):
    source = json.loads(CONFIG.read_text())
    sha = head(source)
    marker = STATE / 'published.json'
    vpn = mode == 'check-vpn' or CONFIG.with_name('sync-vpn').is_file()
    current = [sha, source['generation'], hosting.SETTINGS.stat().st_mtime_ns, vpn]
    if mode == 'run' and marker.exists() and json.loads(marker.read_text()) == current:
        print(f'{sha[:12]} bereits veröffentlicht.')
        return
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(source, sha, folder, vpn=vpn)
        if mode in ('check', 'check-vpn'):
            return
        # A partial upload must force a retry even if the branch is reverted.
        marker.unlink(missing_ok=True)
        hosting.publish(json.loads(hosting.SETTINGS.read_text()), folder)
        save(marker, current)
        print(f'{sha[:12]} über FTPS veröffentlicht.')


def main(mode):
    os.umask(0o077)
    with (STATE / 'sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if mode == 'setup':
            configure()
        elif mode in ('run', 'check', 'check-vpn', 'force'):
            sync(mode)
        else:
            raise SystemExit('Aufruf: sync.py setup|check|check-vpn|run|force')


if __name__ == '__main__':
    try:
        main(sys.argv[1] if len(sys.argv) == 2 else '')
    except ERRORS as exc:
        sys.exit(f'Synchronisation fehlgeschlagen: {exc}')
