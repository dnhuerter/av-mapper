"""Google sign-in of the Mac app's own user, with nothing but Python's standard library.

google_login.py            sign in through the browser, prints {"refresh_token": ...} for the app's keychain
google_login.py --revoke   withdraw the sign-in at Google, refresh token on stdin
Tokens only travel through pipes: never as an argument, never into a file.
"""
import base64
import hashlib
import json
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

# Names and folders only, all the app reads today. File contents would need drive.readonly and a new consent.
SCOPE = 'https://www.googleapis.com/auth/drive.metadata.readonly'
CLIENT = Path(__file__).resolve().parents[1] / 'google_client.json'  # put there by build.sh
FILES = 'https://www.googleapis.com/drive/v3/files'
WAIT = 300


class LoginError(Exception):
    pass


class SignedOut(LoginError):
    pass


def client():
    data = json.loads(CLIENT.read_text())['installed']
    # Google hands desktop apps a "secret" that it does not treat as one: https://developers.google.com/identity/protocols/oauth2
    return {k: data[k] for k in ('client_id', 'client_secret') if data.get(k)}


def post(url, **fields):
    with urlopen(Request(url, urlencode(fields).encode()), timeout=18) as answer:
        return json.loads(answer.read() or b'{}')


def login():
    app, state, verifier = client(), secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    answer = {}

    class Callback(BaseHTTPRequestHandler):
        timeout = 5  # a browser's idle spare connection must not block the real answer

        def do_GET(self):
            query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            ours = secrets.compare_digest(query.get('state', '').encode(), state.encode())
            if ours:
                answer.update(query)
            self.send_response(200 if ours else 404)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.end_headers()
            self.wfile.write(b'Done. You can close this tab and return to audiomap.' if ours else b'Not found.')

        def log_message(self, *_):  # the request line carries the code
            pass

    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        redirect = f'http://127.0.0.1:{server.server_port}'
        webbrowser.open('https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(dict(
            client_id=app['client_id'], redirect_uri=redirect, response_type='code', scope=SCOPE, state=state,
            code_challenge=challenge, code_challenge_method='S256', prompt='consent select_account')))
        server.timeout, end = 1, time.monotonic() + WAIT
        while not answer and time.monotonic() < end:
            server.handle_request()
    if 'code' not in answer:
        raise LoginError('Google sign-in was cancelled.' if answer else 'Google sign-in took too long. Please try again.')
    token = post('https://oauth2.googleapis.com/token', **app, code=answer['code'], code_verifier=verifier,
                 grant_type='authorization_code', redirect_uri=redirect)
    if SCOPE not in token.get('scope', '').split() or not token.get('refresh_token'):
        raise LoginError('audiomap needs permission to see your Drive folders. Please try again.')
    return token['refresh_token']


def revoke(refresh_token):
    try:
        post('https://oauth2.googleapis.com/revoke', token=refresh_token)
    except HTTPError as exc:
        if exc.code != 400:  # 400: already withdrawn or expired
            raise


class Call:
    def __init__(self, token, url, params):
        query = urlencode({k: str(v).lower() if isinstance(v, bool) else v for k, v in params.items() if v is not None})
        self.request = Request(url + '?' + query, headers={'Authorization': 'Bearer ' + token})

    def execute(self, num_retries=0):
        for attempt in range(num_retries + 1):
            try:
                with urlopen(self.request, timeout=18) as answer:
                    return json.load(answer)
            except OSError as exc:  # HTTPError included
                if attempt == num_retries or getattr(exc, 'code', 500) not in (429, 500, 502, 503, 504):
                    raise
                time.sleep(1)


class Files:
    """The two read calls of the Drive client that drive_preview.py uses."""

    def __init__(self, refresh_token):
        try:
            self.token = post('https://oauth2.googleapis.com/token', **client(), refresh_token=refresh_token,
                              grant_type='refresh_token')['access_token']
        except HTTPError as exc:
            if exc.code == 400 and json.loads(exc.read() or b'{}').get('error') == 'invalid_grant':
                raise SignedOut('Your Google sign-in has ended. Connect Google again.') from exc
            raise

    def get(self, fileId, **params):
        return Call(self.token, f'{FILES}/{fileId}', params)

    def list(self, **params):
        return Call(self.token, FILES, params)


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['--revoke']:
            revoke(sys.stdin.read())
            print(json.dumps(dict(revoked=True)))
        else:
            print(json.dumps(dict(refresh_token=login())))
    except LoginError as exc:
        print(json.dumps(dict(error=str(exc))))
    except (OSError, ValueError, KeyError):
        print(json.dumps(dict(error='Google could not be reached. Please try again.')))
