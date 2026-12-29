import io
from zipfile import ZipFile
import logging
import sys
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
from unittest.mock import patch

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import TLS_FTPHandler
from pyftpdlib.servers import FTPServer
import hosting
import sync
import snapshot
from test_snapshot import fixture

logging.disable(logging.INFO)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    cert = root / 'cert.pem'
    key = root / 'key.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                    '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
                    '-keyout', key, '-out', cert], check=True, stderr=subprocess.DEVNULL)
    os.environ['CURL_CA_BUNDLE'] = str(cert)
    hosting.SETTINGS = root / 'hosting.json'
    password = secrets.token_hex() + chr(34) + chr(92) + ' :#ü'
    handler = TLS_FTPHandler
    handler.certfile = str(cert)
    handler.keyfile = str(key)
    handler.tls_control_required = handler.tls_data_required = True
    handler.authorizer = DummyAuthorizer()
    web = root / 'web'
    web.mkdir()
    handler.authorizer.add_user('test', password, str(web), perm='elradfmwMT')
    server = FTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for i in range(2):
            answers = ['localhost', 'test', str(server.socket.getsockname()[1]), '', 'ja']
            if i == 0:
                answers.extend(['ja', ''])
            passwords = ['incorrect', password] if i == 0 else [password]
            with patch('builtins.input', side_effect=answers), patch('getpass.getpass', side_effect=passwords):
                hosting.setup()
            assert hosting.SETTINGS.stat().st_mode & 0o777 == 0o600
            site = web / 'snom'
            for path in hosting.PUBLIC.glob('*.php'):
                assert (site / 'www' / path.name).read_bytes() == path.read_bytes()
            for group in hosting.GROUPS:
                assert (site / 'config' / group).is_dir()
            source = Path('example-config-repo/Config')
            hosting.publish(hosting.json.loads(hosting.SETTINGS.read_text()), source)
            for path in source.rglob('*'):
                if path.is_file():
                    assert (site / 'config' / path.relative_to(source)).read_bytes() == path.read_bytes()
        private = site / 'config/vpn'
        assert (private / 'state').is_dir()
        assert (private / 'clients').is_dir()
        assert not (site / 'conf').exists()
        (private / 'vpn.cnf').unlink()
        (private / 'pass/test.txt').write_text('keep')
        (site / 'www/fkey.php').write_text('keep')
        (site / 'www/vpn-download.php').unlink()
        cli = root / 'ops/hosting.py'
        cli.parent.mkdir()
        (root / 'public').symlink_to(hosting.PUBLIC, target_is_directory=True)
        (root / 'config').symlink_to(Path('config').resolve(), target_is_directory=True)
        cli.write_text(Path(hosting.__file__).read_text().replace(
            '/etc/snom-config/hosting.json', str(hosting.SETTINGS)))
        subprocess.run([sys.executable, cli, '--vpn-update'], cwd=root, check=True)
        assert (private / 'vpn.cnf').read_bytes() == Path('config/vpn/vpn.cnf').read_bytes()
        (private / 'vpn.cnf').write_text('keep')
        subprocess.run([sys.executable, cli, '--vpn-update'], cwd=root, check=True)
        assert (private / 'vpn.cnf').read_text() == 'keep'
        assert (site / 'www/vpn-download.php').is_file()
        assert (site / 'www/fkey.php').read_text() == 'keep'
        assert (private / 'pass/test.txt').read_text() == 'keep'
        sync.CONFIG = root / 'source.json'
        sync.STATE = root
        sync.save(sync.CONFIG, dict(repo='a/b', branch='main', token='test',
                                   http_user='admin', http_pass='A&B', generation='test'))
        with patch('snapshot.revision', return_value='a' * 40), patch('snapshot.download', return_value=fixture()):
            sync.main('run')
            body = (site / 'config/global-settings/default.xml').read_text()
            assert 'A&amp;B' in body
            assert 'admin' in body
            assert (private / 'vpn.cnf').read_text() == 'keep'
            assert (private / 'pass/test.txt').read_text() == 'keep'
            sync.main('run')
        archive = io.BytesIO(fixture())
        with ZipFile(archive, 'a') as z:
            for name in ('ca.crt', 'client.crt', 'client.key', 'ta.key', 'vpn.cnf',
                         'clients/000413abcdef/client.key', 'clients/000413abcdef/client.crt'):
                z.writestr('repo-123/Config/vpn/' + name, b'fixture')
            z.writestr('repo-123/Config/vpn/pass/000413abcdef.txt', b'user\nfixture\n')
            z.write('vpn-users.example.json', 'repo-123/Config/vpn/vpn-users.json')
            z.writestr('repo-123/Config/vpn/state/ignored', b'ignored')
        with patch('snapshot.revision', return_value='b' * 40), patch(
                'snapshot.download', return_value=archive.getvalue()):
            sync.main('run')
            sync.main('check-vpn')
            assert not (private / 'vpn-users.json').exists()
            assert not (private / 'client.key').exists()
            (root / 'sync-vpn').touch()
            sync.main('run')
            assert (private / 'vpn-users.json').read_bytes() == Path('vpn-users.example.json').read_bytes()
            assert (private / 'client.key').read_bytes() == b'fixture'
            assert (private / 'clients/000413ABCDEF/client.crt').read_bytes() == b'fixture'
            assert (private / 'pass/000413ABCDEF.txt').read_bytes() == b'user\nfixture\n'
            assert not (private / 'state/ignored').exists()
        if os.getenv('SNOM_TEST_PUBLIC') == '1':
            repo = 'dataklo/snom-config-server'
            sha = snapshot.revision(repo, 'main', None)
            folder = root / 'github'
            snapshot.stage(snapshot.download(repo, sha, None), folder, 'example-config-repo/')
            hosting.publish(hosting.json.loads(hosting.SETTINGS.read_text()), folder)
            for _, path in hosting.configuration(folder):
                assert path.read_bytes() == (site / 'config' / path.relative_to(folder)).read_bytes()
            print('GitHub → lokales FTPS erfolgreich', sha)
    finally:
        server.close_all()
