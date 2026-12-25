"""Failures must stay visible and be retried: transcription, mails, replies during a run, names from shared folders."""
import contextlib
import io
import json
import smtplib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import check_new_recordings as scan
import problems
import project_docs
import questions
import report_mail
import search
import sources
from storage import index_lock


class NothingLostTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cache = self.root / "cache"
        self.enterContext(mock.patch.multiple(scan, CACHE_DIR=self.cache, DOWNLOAD_DIR=self.root / "downloads",
                                              RECORDINGS_DIR="", PROJECT_DIR=""))
        self.notify = self.enterContext(mock.patch.object(scan, "notify_macos"))

    def process(self, attempts, **describe):
        audio = self.root / "a.wav"
        audio.write_bytes(b"x")
        with mock.patch.object(scan, "describe", **(describe or {"side_effect": lambda *a: {"_script": None}})):
            return scan.process_new(None, [{"id": "a", "name": "a.wav", "path": audio}], [], set(), attempts)

    def test_failed_transcription_is_retried_then_indexed_without_text(self):
        broken = self.root / "python"
        broken.write_text("#!/bin/sh\nexit 1\n")
        broken.chmod(0o755)
        attempts = {}
        with mock.patch.object(scan, "WHISPER_VENV_PYTHON", broken):
            self.assertEqual([len(self.process(attempts)) for _ in range(3)], [0, 0, 1])
        self.notify.assert_called_once()
        self.assertEqual(attempts, {})
        with mock.patch.object(scan, "WHISPER_VENV_PYTHON", self.root / "missing"):  # transcription is optional
            self.assertEqual(len(self.process({})), 1)

    def test_update_mail_has_one_line_about_trouble(self):
        self.assertEqual(report_mail.unread_text(0, 0), "")
        self.assertEqual(report_mail.unread_text(2, 0, "de"),
                         "2 Aufnahmen konnte ich nicht lesen, ich versuche es beim nächsten Lauf wieder.")
        done = [{"file": {"id": "a", "name": "a.wav"}, "report": {"file": "a.wav"}, "no_text": True}]
        with mock.patch.object(scan, "session_text", return_value="A new memo."), \
                mock.patch.object(scan, "send_or_keep") as send:
            scan.notify_new_recordings(done, unread=1)
        self.assertEqual(send.call_args.args[1].count(report_mail.unread_text(1, 1)), 1)

    def test_warning_names_the_cause_on_stderr_only(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(project_docs.read_text(self.root / "gone.txt"), "")
            problems.warn("tool failed", subprocess.CalledProcessError(1, "x", stderr=b"no\nspace"))
        self.assertIn("gone.txt (FileNotFoundError", err.getvalue())
        self.assertIn("(CalledProcessError: no space)", err.getvalue())
        self.assertEqual(out.getvalue(), "")

    def test_drive_that_does_not_answer_never_gets_a_new_identity(self):
        with mock.patch.object(sources.subprocess, "run", side_effect=subprocess.TimeoutExpired("diskutil", 20)):
            with self.assertRaises(subprocess.TimeoutExpired):
                sources.volume_uuid(Path("/Volumes/A"))

    def test_file_that_disappears_stays_open(self):
        def unplug(path, *args):
            path.unlink()
            return {"_script": None}
        attempts = {}
        with mock.patch.object(scan, "transcribe_with_segments", return_value=[]):
            self.assertEqual(self.process(attempts, side_effect=unplug), [])
            self.assertEqual(len(self.process(attempts)), 1)

    def test_unsent_mail_goes_out_on_the_next_run_once(self):
        with mock.patch.multiple(scan, EMAIL_SENDER="a@example.com", EMAIL_PASSWORD="x", EMAIL_RECEIVER="b@example.com"), \
                mock.patch.object(scan.smtplib, "SMTP_SSL") as smtp:
            send = smtp.return_value.__enter__.return_value.send_message
            send.side_effect = [smtplib.SMTPServerDisconnected(), {"c@example.com": (550, b"unknown")}]
            scan.send_or_keep("[audiomap] New", "body", b"png", "<img src='cid:timeline'>")
            scan.resend_mails()
            scan.resend_mails()
        first, second = (c.args[0] for c in send.call_args_list)
        self.assertEqual(first["Subject"], second["Subject"])
        self.assertIn(b"png", [p.get_payload(decode=True) for p in second.walk()])
        with mock.patch.object(scan, "EMAIL_PASSWORD", ""):  # mail not set up: nothing to keep
            scan.send_or_keep("x", "y")
        self.assertFalse(list((self.cache / "mail-outbox").glob("*")))

    def test_names_from_a_shared_folder_stay_in_downloads(self):
        def download(service, file_id, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("text")
            return dest
        files = [{"id": "1", "name": "../../../out.txt", "folder": "../", "mimeType": "text/plain"}]
        script = {"id": "2", "name": str(self.root / "script.txt"), "mimeType": "text/plain"}
        with mock.patch.object(scan, "download_file", download), mock.patch.object(scan, "walk", return_value=files), \
                mock.patch.object(scan, "transcribe_with_segments", return_value=[]):
            index = scan.load_project_index(None)
            self.process({}, side_effect=lambda *a: {"_script": script})
        self.assertEqual(index["documents"][0]["name"], "../../../../out.txt")  # the label keeps the real name
        written = [p for p in self.root.rglob("*.txt")]
        self.assertEqual(len(written), 1)  # the script. Of a document only the text is kept, under a made-up name
        self.assertTrue(all(p.is_relative_to(self.root / "downloads") for p in written))

    def test_reply_during_a_run_waits_and_then_uses_the_new_index(self):
        self.cache.mkdir()
        q = {"code": "who", "original": "/a.wav", "files": ["/a.wav"], "rep": {}}
        questions.save(self.cache, {"next": 7, "open": {"Q7": q}})
        before = (self.cache / "questions.json").read_text()
        old = {"/a.wav": {"display_name": "a", "unassigned": True}}
        with index_lock(self.cache):
            with self.assertRaises(search.Busy):
                search.learned(old, "Q7 that's Person C", "", self.cache)
            self.assertIsNone(search.learned(old, "where is the car memo", "", self.cache))  # searches still work
        self.assertEqual((self.cache / "questions.json").read_text(), before)
        self.assertTrue(old["/a.wav"]["unassigned"])
        index = self.cache / "archive_index.json"
        index.write_text(json.dumps({**old, "/new.wav": {"display_name": "new"}}))  # the run added a recording
        self.assertIn("Person C", search.learned(old, "Q7 that's Person C", "", self.cache))
        self.assertIn("/new.wav", json.loads(index.read_text()))


if __name__ == "__main__":
    unittest.main()
