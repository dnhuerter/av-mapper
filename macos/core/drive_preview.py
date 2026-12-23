"""Read-only Google Drive folder metadata for the Mac preview."""
import json
import os
import re
from pathlib import Path

import google_login

FOLDER = 'application/vnd.google-apps.folder'
DOCUMENT = 'application/vnd.google-apps.document'
METADATA = 'https://www.googleapis.com/auth/drive.metadata.readonly'


class DriveError(Exception):
    pass


class SignedOut(DriveError):
    pass


def service(root):
    try:
        from google.oauth2.service_account import Credentials
        from googleapiclient.discovery import build
        from google_auth_httplib2 import AuthorizedHttp
        from httplib2 import Http
    except ImportError as exc:
        raise DriveError('Install the avmapper Google Drive dependencies for Python 3.11.') from exc
    config = root / 'avmapper.local.json'
    settings = json.loads(config.read_text()) if config.is_file() else {}
    names = ('AVMAPPER_KEY_FILE', 'PODCAST_HELPER_KEY_FILE')
    path = next((src[k] for src in (os.environ, settings) for k in names if src.get(k)), None)
    if path:
        key = root / Path(path).expanduser()
    else:
        key = next((p for p in sorted((root / 'Credentials').glob('*.json')) if not p.name.startswith('oauth_')), None)
    if not key or not key.is_file():
        raise DriveError('Connect your avmapper archive to use its Drive account.')
    creds = Credentials.from_service_account_file(str(key), scopes=[METADATA])
    http = AuthorizedHttp(creds, http=Http(timeout=18))
    client = build('drive', 'v3', http=http, cache_discovery=False, static_discovery=True)
    return client.files(), creds.service_account_email


def inventory(api, folder_id, docs, audio, on_page=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,256}', folder_id):
        raise DriveError('Use a Google Drive folder link.')
    folder = api.get(fileId=folder_id, fields='name,mimeType,trashed', supportsAllDrives=True).execute()
    if folder.get('trashed') or folder.get('mimeType') != FOLDER:
        raise DriveError('Select a folder in Drive and copy its link.')
    names, tracks, links = [], [], {}
    pending = [(folder_id, '')]
    visited = set()
    while pending:
        parent, prefix = pending.pop()
        if parent in visited:
            continue
        visited.add(parent)
        token = None
        while True:
            result = api.list(q=f"'{parent}' in parents and trashed = false",
                              fields='nextPageToken,incompleteSearch,files(id,name,mimeType)',
                              pageToken=token, pageSize=1000, supportsAllDrives=True,
                              includeItemsFromAllDrives=True).execute(num_retries=1)
            if result.get('incompleteSearch'):
                raise DriveError('Drive returned an incomplete folder. Please retry.')
            for item in result.get('files', []):
                name = item['name'].replace('/', '∕')
                kind = item['mimeType']
                suffix = Path(name).suffix.lower()
                if kind == FOLDER:
                    pending.append((item['id'], prefix + name + '/'))
                elif kind == 'application/vnd.google-apps.shortcut':
                    continue
                elif kind == DOCUMENT or suffix in docs:
                    names.append(prefix + name)
                    links[prefix + name] = item['id']
                elif suffix in audio:
                    tracks.append((item['id'], prefix+name, parent))
            if on_page:
                on_page(len(names)+len(tracks))
            token = result.get('nextPageToken')
            if not token:
                break
    return folder['name'], names, tracks, links


def read_folder(folder_id, docs, audio, on_page=None, refresh_token=None):
    base = os.environ.get('AVMAPPER_PREVIEW_ROOT')
    if not (base or refresh_token):
        raise DriveError('Connect Google first. Click the link symbol next to your documents.')
    email = None
    try:
        if refresh_token:  # the user's own Google account
            api = google_login.Files(refresh_token)
        else:
            api, email = service(Path(base))
        return inventory(api, folder_id, docs, audio, on_page)
    except DriveError:
        raise
    except google_login.SignedOut as exc:
        raise SignedOut(str(exc)) from exc
    except Exception as exc:
        status = getattr(getattr(exc, 'resp', None), 'status', None) or getattr(exc, 'code', None)
        if status in (403, 404) and refresh_token:
            raise DriveError('Your Google account cannot open this folder. Check the link or connect another account.') from exc
        if status in (403, 404):
            raise DriveError(f'Check the folder link and give {email} Viewer access in Google Drive.') from exc
        raise DriveError('Could not read Drive. Check the connection and your avmapper account.') from exc
