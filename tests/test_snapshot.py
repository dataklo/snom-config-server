import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request
from zipfile import ZipFile, ZipInfo

import hosting
import snapshot
import sync


def fixture(extra=None):
    data = io.BytesIO()
    with ZipFile(data, 'w') as archive:
        for path in Path('example-config-repo/Config').rglob('*'):
            if path.is_file():
                archive.write(path, 'repo-123/' + str(path.relative_to('example-config-repo')))
        if extra:
            archive.writestr(extra, 'bad')
    return data.getvalue()


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for obj, attr, value in [(sync, 'STATE', self.root), (sync, 'CONFIG', self.root / 'source.json'),
                                 (hosting, 'SETTINGS', self.root / 'hosting.json')]:
            self.enterContext(patch.object(obj, attr, value))
        hosting.SETTINGS.write_text('{}')

    def test_optional_sip_settings(self):
        folder = self.root / 'config'
        snapshot.stage(fixture(), folder)
        sip = folder / 'sip-settings/default.xml'
        self.assertIn(('sip-settings', sip), hosting.configuration(folder))
        sip.rename(sip.with_name('office.xml'))
        with self.assertRaisesRegex(ValueError, 'sip-settings/default'):
            hosting.configuration(folder)
        sip.parent.rename(self.root / 'unused')
        self.assertNotIn('sip-settings', dict(hosting.configuration(folder)))

    def test_api_errors(self):
        for status in (401, 403, 404, 429, 502):
            with patch('snapshot.build_opener') as opener:
                opener.return_value.open.side_effect = HTTPError('', status, '', {}, None)
                with self.assertRaisesRegex(ValueError, str(status)):
                    snapshot.revision('a/b', 'main', 'dummy')

    def test_redirect(self):
        req = Request('https://api.github.com/repos/a/b/zipball/123')
        req.add_unredirected_header('Authorization', 'Bearer dummy')
        redirect = snapshot.ArchiveRedirect()
        target = redirect.redirect_request(req, None, 302, '', {}, 'https://codeload.github.com/a/b')
        self.assertFalse(target.has_header('Authorization'))
        with self.assertRaises(ValueError):
            redirect.redirect_request(req, None, 302, '', {}, 'https://example.org/a')

    def test_unsafe(self):
        link = ZipInfo('repo-123/Config/fkey/link.xml')
        link.external_attr = 0o120777 << 16
        for extra in [link, 'repo-123/Config/../bad', 'repo-123/config/fkey/a.xml']:
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    snapshot.stage(fixture(extra), Path(tmp))

    def test_setup_retry_and_sync(self):
        token = self.root / 'token'
        token.write_text('dummy_token\r\n')
        sha = 'a' * 40
        with patch('snapshot.fetch', return_value=json.dumps({'commit': {'sha': sha}})) as fetch, \
                patch('snapshot.download', return_value=fixture()) as download, \
                patch('builtins.input', side_effect=['', '', '', '']), \
                patch('getpass.getpass', side_effect=['bad token', '@' + str(token), 'a&b']), \
                patch('hosting.publish') as publish:
            sync.configure()
            self.assertEqual(sync.CONFIG.stat().st_mode & 0o777, 0o600)
            self.assertEqual(fetch.call_args.args[1], 'dummy_token')
            sync.sync('check')
            publish.assert_not_called()
            publish.side_effect = OSError('FTPS')
            with self.assertRaises(OSError):
                sync.sync('run')
            publish.side_effect = None
            sync.sync('run')
            sync.sync('run')
            self.assertEqual(publish.call_count, 2)
            self.assertEqual(download.call_count, 4)
            self.assertEqual(download.call_args.args[1], sha)
            download.return_value = fixture('repo-123/Config/fkey/broken.xml')
            with self.assertRaises(sync.ET.ParseError):
                sync.sync('force')
            self.assertEqual(publish.call_count, 2)


if __name__ == '__main__':
    unittest.main()
