import io
import json
import sys
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "macos" / "core")]
import drive_preview  # noqa: E402
import google_login as g  # noqa: E402

GRANT = {"refresh_token": "r", "scope": g.SCOPE}


def refused(code, body=b"{}"):
    return HTTPError("https://example.com", code, "", {}, io.BytesIO(body))


class LoginTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(g, "client", return_value={"client_id": "app"}))

    def login(self, answer, grant=GRANT):
        """Runs the sign-in with a browser that first sends a forged answer, then the given one."""
        self.pages = []

        def browser(url):
            ask = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            self.ask = ask

            def visit():
                for query in ("?code=forged&state=wrong", "?" + answer + "&state=" + ask["state"]):
                    try:
                        self.pages.append(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask["redirect_uri"] + query).status)
                    except HTTPError as exc:
                        self.pages.append(exc.code)
            self.thread = threading.Thread(target=visit)
            self.thread.start()
        with mock.patch.object(g.webbrowser, "open", browser), mock.patch.object(g, "post", return_value=grant) as post:
            try:
                return g.login()
            finally:
                self.thread.join()
                self.post = post

    def test_only_our_own_answer_counts(self):
        self.assertEqual(self.login("code=real"), "r")
        self.assertEqual(self.pages, [404, 200])
        sent = self.post.call_args.kwargs
        self.assertEqual(sent["code"], "real")
        self.assertEqual(sent["redirect_uri"], self.ask["redirect_uri"])
        self.assertEqual(self.ask["scope"], g.SCOPE)
        challenge = g.base64.urlsafe_b64encode(g.hashlib.sha256(sent["code_verifier"].encode()).digest())
        self.assertEqual(challenge.decode().rstrip("="), self.ask["code_challenge"])

    def test_cancelled_or_without_permission(self):
        with self.assertRaisesRegex(g.LoginError, "cancelled"):
            self.login("error=access_denied")
        with self.assertRaisesRegex(g.LoginError, "permission"):
            self.login("code=real", {"refresh_token": "r", "scope": "openid"})

    def test_nobody_answers(self):
        with mock.patch.object(g, "WAIT", 0), mock.patch.object(g.webbrowser, "open"), \
                self.assertRaisesRegex(g.LoginError, "too long"):
            g.login()

    def test_revoke_accepts_an_ended_sign_in(self):
        with mock.patch.object(g, "post", side_effect=refused(400)):
            g.revoke("r")
        with mock.patch.object(g, "post", side_effect=refused(503)), self.assertRaises(HTTPError):
            g.revoke("r")


class DriveTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(g, "client", return_value={"client_id": "app"}))

    def read(self, *answers):
        replies = [a if isinstance(a, Exception) else io.BytesIO(json.dumps(a).encode()) for a in answers]
        with mock.patch.object(g, "urlopen", side_effect=replies) as self.calls, mock.patch.object(g.time, "sleep"):
            return drive_preview.read_folder("SampleFolder123", {".txt"}, {".wav"}, refresh_token="r")

    def test_reads_the_folder_and_retries_a_hiccup(self):
        name, docs, tracks, _ = self.read(
            {"access_token": "a"}, {"name": "Show", "mimeType": drive_preview.FOLDER}, refused(503),
            {"files": [{"id": "1", "name": "Take.wav", "mimeType": "audio/wav"},
                       {"id": "2", "name": "Script.txt", "mimeType": "text/plain"}]})
        self.assertEqual((name, docs, len(tracks)), ("Show", ["Script.txt"], 1))
        request = self.calls.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer a")
        self.assertIn("supportsAllDrives=true", request.full_url)
        self.assertNotIn("pageToken", request.full_url)

    def test_ended_sign_in_and_missing_access_are_told_apart(self):
        with self.assertRaises(drive_preview.SignedOut):
            self.read(refused(400, b'{"error": "invalid_grant"}'))
        with self.assertRaisesRegex(drive_preview.DriveError, "cannot open this folder"):
            self.read({"access_token": "a"}, refused(404))


if __name__ == "__main__":
    unittest.main()
