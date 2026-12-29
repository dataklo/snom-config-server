import json
from urllib.parse import urlsplit
"""Simulate trusted TLS and client address server variables on isolated loopback PHP servers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.client import HTTPConnection
from io import BytesIO
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET

A, B = '00041393D982', '000413ABCDEF'


def server(stack, site, user, secure=True):
    router = site / f'{user}-{secure}.php'
    router.write_text(f"""<?php
    $_SERVER['HTTPS'] = '{"on" if secure else "off"}';
    $_SERVER['REMOTE_ADDR'] = '{"192.0.2.1" if user == A else "192.0.2.2" if user == B else "192.0.2.3"}';
    return false;
    """)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    proc = stack.enter_context(subprocess.Popen(
        ['php', '-d', f'error_log={site}/php.log', '-S', f'127.0.0.1:{port}', '-t', site / 'www', router],
        env=dict(os.environ, TMPDIR=str(site / 'tmp')), stderr=subprocess.DEVNULL))
    stack.callback(proc.terminate)
    for _ in range(100):
        try:
            with socket.create_connection(('127.0.0.1', port)):
                return port
        except OSError:
            time.sleep(.02)
    raise RuntimeError('PHP did not start')


def get(port, endpoint, token, status=200, method='GET', headers=None):
    if endpoint == 'download' and status == 200 and len(token) == 12:
        token = get(port, 'settings', token).split('token=', 1)[1]
    conn = HTTPConnection('127.0.0.1', port, timeout=5)
    conn.request(method, f'/vpn-{endpoint}.php?token={token}', headers=headers or {})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    assert 'WWW-Authenticate' not in response.headers
    assert response.status == status, (endpoint, response.status, status)
    assert 'no-store' in response.headers['Cache-Control']
    if status != 200:
        assert data == b'<error>VPN unavailable</error>' or method == 'HEAD'
        return
    if endpoint == 'settings':
        assert response.headers['Content-Type'] == 'application/xml; charset=UTF-8'
        root = ET.fromstring(data)
        assert root.tag == 'phone-settings' and root.findtext('vpn_on') == 'on'
        assert root.find('vpn_on').get('perm') == 'R'
        assert root.find('vpn_tarball_url').get('perm') == 'RW'
        assert '&' not in root.findtext('vpn_tarball_url')
        return root.findtext('vpn_tarball_url')
    assert response.headers['Content-Type'] == 'application/x-tar'
    token = token.split('.')[0]
    assert response.headers['Content-Disposition'] == f'attachment; filename="vpnclient-{token}.tar"'
    assert int(response.headers['Content-Length']) == len(data)
    with tarfile.open(fileobj=BytesIO(data), mode='r:') as archive:
        assert archive.getnames() == ['vpn.cnf', 'ca.crt', 'client.crt', 'client.key', 'ta.key', 'pass.txt']
        assert all(item.isfile() and item.mode == 0o600 for item in archive)
        return {name: archive.extractfile(name).read() for name in archive.getnames()}


with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
    site = Path(tmp)
    shutil.copytree('public', site / 'www')
    (site / 'tmp').mkdir()
    base = site / 'config/vpn'
    (base / 'pass').mkdir(parents=True)
    (base / 'state').mkdir()
    client = base / 'clients' / B
    client.mkdir(parents=True)
    for mac in (A, B):
        (base / 'pass' / f'{mac}.txt').write_bytes(mac.encode() + b'\n' + os.urandom(16).hex().encode() + b'\n')
    for name in ['ca.crt', 'client.crt', 'client.key', 'ta.key']:
        (base / name).write_bytes(os.urandom(512))
    for name in ['client.crt', 'client.key']:
        (client / name).write_bytes(os.urandom(513))
    shutil.copy('config/vpn/vpn.cnf', base)
    a, b = server(stack, site, A), server(stack, site, B)
    anonymous = server(stack, site, '')
    http = server(stack, site, A, False)
    conn = HTTPConnection("127.0.0.1", a, timeout=5)
    conn.request("GET", f"/config/vpn/pass/{A}.txt")
    assert conn.getresponse().status == 404
    conn.close()
    assert get(anonymous, 'settings', A)
    assert get(anonymous, 'download', A)['pass.txt'] == (base / 'pass' / f'{A}.txt').read_bytes()
    (base / 'state' / A).write_text('legacy')
    for endpoint in ['settings', 'download']:
        get(http, endpoint, A, 403)
        for bad in ['', '../' + A, '%2e%2e%2f', 'G' * 12, A[:-1], A + '0', A + '%00']:
            get(a, endpoint, bad, 400)
    get(a, 'download', A, 405, 'HEAD')
    cred = base / 'pass' / (A + '.txt')
    original = cred.read_bytes()
    cred.unlink()
    get(a, 'settings', A, 404)
    cred.symlink_to(B + '.txt')
    get(a, 'download', A, 404)
    cred.unlink()
    cred.write_bytes(b'bad')
    get(a, 'download', A, 503)
    cred.write_bytes(original)
    (base / 'ca.crt').unlink()
    get(a, 'download', A, 503)
    (base / 'ca.crt').write_bytes(os.urandom(512))
    url = get(a, 'settings', A)
    assert url.startswith(f'https://snom.dataklo.de/vpn-download.php?token={A}.')
    signed = urlsplit(url).query.removeprefix('token=')
    get(a, 'download', A, 403)
    get(a, 'download', signed.split('.')[0] + '.invalid', 403)
    get(a, 'download', signed[:-1], 403)
    get(a, 'download', signed.replace(A, B), 403)
    for token in [A, A.lower(), '00:04:13:93:d9:82', '00-04-13-93-D9-82']:
        assert get(a, 'settings', token) == url
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(get, port, 'download', mac) for port, mac in [(a, A), (b, B)]]
        for mac, job in zip((A, B), jobs):
            for name, value in job.result().items():
                path = base / name
                if name == 'pass.txt':
                    path = base / 'pass' / (mac + '.txt')
                elif mac == B and name.startswith('client.'):
                    path = client / name
                assert value == path.read_bytes()
    assert cred.read_bytes() == original
    assert get(a, 'settings', A) == url
    forced = A + '&force=1'
    assert get(a, 'settings', forced, headers={'X-snom-vpn': 'available'}) == url
    for suffix in ['', '&force=0', '&force=true', '&force[]=1']:
        assert get(a, 'settings', A + suffix) == url
    get(http, 'settings', forced, 403)
    get(a, 'download', A, headers={'X-snom-vpn': 'AVAILABLE', 'Authorization': 'Bearer secret-test'})
    get(a, 'settings', A, headers={'X-snom-vpn': 'secret-test'})
    get(a, 'settings', A)
    log = (site / 'php.log').read_text()
    assert 'available=1 force=1 result=url_offered' in log
    assert 'available=0 force=0 result=url_offered' in log
    assert 'available=1 force=0 result=tar_sent' in log
    assert 'status=503 available=0 force=0 result=failed' in log
    assert all(value not in log for value in (A, B, 'secret-test', 'token=', original.splitlines()[1].decode()))
    cred.write_bytes(original.replace(b'\n', b'\r\n'))
    changed = get(a, 'settings', A)
    assert changed and changed != url and get(b, 'settings', B)
    get(a, 'download', signed, 403)
    get(a, 'download', A)
    marker = base / 'state' / A
    assert get(a, 'settings', A) == changed
    marker.unlink()
    assert get(a, "settings", A)
    (client / "client.key").unlink()
    get(b, "download", B, 503)
    (client / "client.key").write_bytes(os.urandom(513))
    assert get(b, "settings", B)
    get(b, "download", B)
    (base / 'vpn.cnf').write_bytes(b'changed')
    assert get(b, 'settings', B)
    registry = base / 'vpn-users.json'
    entries = json.loads(Path('vpn-users.example.json').read_text())
    first = entries.pop(A)
    entries['00:04:13:93:d9:82'] = first
    registry.write_text(json.dumps(entries))
    get(b, 'settings', B, 404)
    get(b, 'download', B, 404)
    assert get(a, 'download', A)['pass.txt'] == b'snom-zentrale\nPASSWORT_1\n'
    cred.unlink()
    entries[B]['enabled'] = True
    registry.write_text(json.dumps(entries))
    before = get(a, 'settings', A)
    other = get(b, 'settings', B)
    first['name'] = 'Zentrale neu'
    registry.write_text(json.dumps(entries))
    assert get(a, 'settings', A) == before
    first['password'] = 'TEST-Ä!#'
    registry.write_text(json.dumps(entries))
    assert get(a, 'settings', A) != before
    assert get(b, 'settings', B) == other
    get(a, 'download', before.split('token=')[1], 403)
    assert get(a, 'download', A)['pass.txt'] == 'snom-zentrale\nTEST-Ä!#\n'.encode()
    del entries[B]
    registry.write_text(json.dumps(entries))
    assert get(b, 'download', B)['pass.txt'] == (base / 'pass' / f'{B}.txt').read_bytes()
    registry.write_text('{')
    get(b, 'settings', B, 503)
    assert 'snom-zentrale' not in (site / 'php.log').read_text()
    assert not list((site / 'tmp').iterdir()) and not list(site.rglob('*.tar'))
    print('VPN XML, HTTPS, TAR, isolation and updates OK')
