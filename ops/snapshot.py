"""Fetch one immutable GitHub snapshot without a local Git checkout."""
import io
import json
import re
import stat
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile

LIMIT = 32 * 1024 * 1024


class ArchiveRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != 'https' or dest.netloc != 'codeload.github.com':
            raise ValueError('Unerwartete GitHub-Weiterleitung.')
        # Signed download URL. Never forward the API token.
        return Request(newurl, headers={'User-Agent': 'Snom-Sync'})


def fetch(path, token, step, limit=1024 * 1024):
    req = Request('https://api.github.com' + path, headers={
        'User-Agent': 'Snom-Sync', 'Accept': 'application/vnd.github+json'})
    if token:
        req.add_unredirected_header('Authorization', 'Bearer ' + token)
    try:
        with build_opener(ArchiveRedirect()).open(req, timeout=45) as response:
            data = response.read(limit + 1)
    except HTTPError as exc:
        reason = {
            401: 'GitHub lehnt den Token ab. Wert und Ablauf prüfen.',
            403: 'Zugriff verweigert. Freigabe und API-Limit prüfen.',
            404: 'Repository oder Branch fehlt oder Token hat keinen Zugriff.',
            429: 'API-Limit erreicht. Später erneut versuchen.',
        }.get(exc.code, 'Anfrage fehlgeschlagen.')
        raise ValueError(f'{step} – HTTP {exc.code}. {reason}') from None
    except (URLError, OSError):
        raise ValueError(f'{step} – HTTPS-Verbindung fehlgeschlagen. DNS, TLS und Netzwerk prüfen.') from None
    if len(data) > limit:
        raise ValueError(f'{step} überschreitet das Größenlimit.')
    return data


def revision(repo, branch, token):
    if not re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+', repo) or repo.split('/')[1] in ('.', '..'):
        raise ValueError('Repository als Eigentümer/Name eingeben.')
    if not branch or '..' in branch or branch.startswith('/'):
        raise ValueError('Ungültiger Branch.')
    info = json.loads(fetch(f'/repos/{repo}/branches/{quote(branch, safe="")}', token, 'Branch'))
    sha = info.get('commit', {}).get('sha', '')
    if not re.fullmatch('[0-9a-f]{40}', sha):
        raise ValueError('GitHub liefert keine gültige Commit-ID.')
    return sha


def download(repo, sha, token):
    return fetch(f'/repos/{repo}/zipball/{sha}', token, 'Archiv', LIMIT)


VPN_PATH = re.compile(
    r'vpn/(?:vpn-users\.json|vpn\.cnf|ca\.crt|ta\.key|client\.(?:crt|key)|'
    r'pass/[0-9A-Fa-f]{12}\.txt|clients/[0-9A-Fa-f]{12}/client\.(?:crt|key))'
)


def stage(data, target, prefix='', *, vpn=False):
    """Copy only regular configuration files, never extract arbitrary paths."""
    total = 0
    roots = set()
    with ZipFile(io.BytesIO(data)) as archive:
        for item in archive.infolist():
            parts = item.filename.split('/')
            if any(p in ('.', '..') for p in parts) or not parts[0] or '\\' in item.filename:
                raise ValueError('Unsicherer Archivpfad.')
            if item.is_dir():
                continue
            relative = '/'.join(parts[1:])
            if not relative.startswith(prefix):
                continue
            folder, _, name = relative[len(prefix):].partition('/')
            if folder not in ('Config', 'config'):
                continue
            if stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError('Verknüpfungen in config sind unzulässig.')
            if vpn and (VPN_PATH.fullmatch(name) or name == 'vpn/vpn-users.json.age'):
                if not 0 < item.file_size <= 262144:
                    raise ValueError('VPN-Datei leer oder größer als 256 KiB.')
                vpn_parts = name.split('/')
                if vpn_parts[1] == 'pass':
                    name = 'vpn/pass/' + vpn_parts[2][:12].upper() + '.txt'
                elif vpn_parts[1] == 'clients':
                    name = 'vpn/clients/' + vpn_parts[2].upper() + '/' + vpn_parts[3]
            elif name not in ('mac.json', 'macs.json') and not re.fullmatch(
                    r'(fkey|global-settings|sip-settings)/[A-Za-z0-9_-][A-Za-z0-9._-]*\.xml', name):
                if name.endswith('.xml'):
                    raise ValueError('Ungültiger XML-Pfad in config.')
                continue
            roots.add((parts[0], folder))
            total += item.file_size
            if total > LIMIT or len(roots) != 1:
                raise ValueError('Konfiguration zu groß oder mehrfach vorhanden.')
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as out:
                out.write(archive.read(item))
    if not roots:
        raise ValueError('Ordner config oder Config mit XML-Dateien fehlt.')
    if (target / 'mac.json').exists() and (target / 'macs.json').exists():
        raise ValueError('Nur eine MAC-Datei verwenden.')
