import email.message
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import search  # noqa: E402
import shares  # noqa: E402


def folder(fid, name, sharer=None, owner=None):
    f = {"id": fid, "name": name}
    if sharer:
        f["sharingUser"] = {"emailAddress": sharer}
    if owner:
        f["owners"] = [{"emailAddress": owner}]
    return f


def reply(sender, subject):
    msg = email.message.EmailMessage()
    msg["From"], msg["Subject"] = sender, subject
    msg.set_content("memo car")
    return msg


class DiscoverTest(unittest.TestCase):
    def test_new_share_becomes_project_with_sharer_as_receiver(self):
        projects = {}
        new = shares.discover([folder("A1", "Talk Show", sharer="Host@example.com", owner="boss@example.com"),
                               folder("B2", "Talk Show", owner="other@example.com"),
                               folder("C3", 'Doc "]x')], projects)
        self.assertEqual(new, ["A1", "B2", "C3"])
        self.assertEqual(projects["A1"]["recipients"], ["host@example.com"])  # who shared it, not the owner
        self.assertEqual(projects["B2"], {"name": "Talk Show 2", "recipients": ["other@example.com"],
                                          "welcomed": False, "active": True, "by": "other@example.com"})
        self.assertEqual(projects["C3"]["name"], "Doc x")  # safe in a mail subject
        self.assertEqual(projects["C3"]["recipients"], [])

    def test_unshared_folder_goes_inactive_and_known_ones_stay(self):
        projects = {"A1": {"name": "Talk Show", "recipients": ["edited@example.com"], "welcomed": True, "active": True}}
        self.assertEqual(shares.discover([folder("B2", "New")], projects), ["B2"])
        self.assertFalse(projects["A1"]["active"])
        self.assertEqual(shares.discover([folder("A1", "Talk Show", sharer="host@example.com")], projects), [])
        self.assertTrue(projects["A1"]["active"])
        self.assertEqual(projects["A1"]["recipients"], ["edited@example.com"])  # receivers stay as configured

    def test_folders_from_the_same_person_form_one_project(self):
        projects = {"A1": {"name": "Talk Show", "recipients": ["host@example.com"], "welcomed": True, "active": True}}
        new = shares.discover([folder("A1", "Talk Show", sharer="host@example.com"),
                               folder("B2", "Skripte Person A", sharer="Host@example.com"),
                               folder("C3", "Aufnahmen", owner="host@example.com"),  # created, not shared, by the same person
                               folder("D4", "Other Show", sharer="guest@example.com")], projects)
        self.assertEqual(new, ["D4"])
        self.assertEqual(projects["A1"]["folders"], ["A1", "B2", "C3"])
        self.assertEqual(shares.env_for("A1", projects["A1"], Path("/e"))["AVMAPPER_SHARED_FOLDER_ID"], "A1,B2,C3")
        shares.discover([folder("C3", "Aufnahmen", owner="host@example.com")], projects)
        self.assertTrue(projects["A1"]["active"])  # one of its folders is still shared

    def test_each_project_writes_only_to_its_own_folders(self):
        a = shares.env_for("A1", {"name": "One", "recipients": ["a@example.com"]}, Path("/edit"))
        b = shares.env_for("B2", {"name": "Two", "recipients": ["b@example.com", "c@example.com"]}, Path("/edit"))
        self.assertEqual(a["AVMAPPER_EMAIL_RECEIVER"], "a@example.com")
        self.assertEqual(b["AVMAPPER_EMAIL_RECEIVER"], "b@example.com, c@example.com")
        for key in ("AVMAPPER_CACHE_DIR", "AVMAPPER_STATE_FILE", "AVMAPPER_DOWNLOAD_DIR", "AVMAPPER_SCHNITT_DIR"):
            self.assertNotEqual(a[key], b[key])
        self.assertEqual(shares.cache_dir("../x"), shares.cache_dir("x"))  # no way out of .cache/projects


class WalkTest(unittest.TestCase):
    def test_recordings_in_subfolders_keep_their_folder(self):
        try:
            import check_new_recordings as c
        except ImportError:
            self.skipTest("Google API libraries not installed")
        tree = {"R": [{"id": "d", "name": "done", "mimeType": "application/vnd.google-apps.folder"},
                      {"id": "1", "name": "a.wav"}], "d": [{"id": "2", "name": "b.wav"}]}
        with mock.patch.object(c, "list_files", lambda _s, fid: tree.get(fid, [])):
            files = {f["name"]: f for f in c.walk(None, "R")}
        self.assertEqual(files["b.wav"]["folder"], "done/")
        self.assertNotIn("path", files["b.wav"])  # "path" means a local file to main()
        self.assertEqual(c.walk(None, ""), [])  # no recordings folder set


class RecallRoutingTest(unittest.TestCase):
    def test_reply_goes_to_its_own_project_only(self):
        r = reply("Host <host@example.com>", "Re: [audiomap · One] New recording: voice track")
        self.assertTrue(search.mine(r, "host@example.com", "One"))
        self.assertFalse(search.mine(r, "host@example.com", "Two"))
        self.assertFalse(search.mine(r, "host@example.com", None))  # never the local archive
        self.assertFalse(search.mine(reply("evilhost@example.com", r["Subject"]), "host@example.com", "One"))

    def test_replies_to_mails_from_before_the_rename_still_count(self):
        shared, local = (reply("me@example.com", f"Re: {tag} 3 new recordings") for tag in ("[avmapper · One]", "[avmapper]"))
        self.assertTrue(search.mine(shared, "me@example.com", "One"))
        self.assertFalse(search.mine(shared, "me@example.com", None))
        self.assertTrue(search.mine(local, "me@example.com", None))

    def test_local_archive_keeps_plain_replies(self):
        r = reply("me@example.com", "Re: [audiomap] 3 new recordings")
        self.assertTrue(search.mine(r, "me@example.com", None))
        self.assertFalse(search.mine(r, "me@example.com", "One"))

    def test_local_archive_with_own_tag(self):
        r = reply("me@example.com", "Re: [audiomap · Show] 3 new recordings")
        self.assertTrue(search.mine(r, "me@example.com", None, "Show"))
        self.assertFalse(search.mine(r, "me@example.com", None, "Other"))  # another project's tag stays out

    def test_local_archive_with_title_subject(self):
        r = reply("me@example.com", "Re: Show Title (ST): New recording: Person A, voice track")
        self.assertTrue(search.mine(r, "me@example.com", None, "ST"))
        self.assertFalse(search.mine(r, "me@example.com", None, "XY"))
        self.assertFalse(search.mine(r, "me@example.com", "ST"))  # shared projects keep their own tag

    def test_read_reply_from_own_account_is_answered_once(self):
        try:
            import check_new_recordings as c
        except ImportError:
            self.skipTest("Google API libraries not installed")
        raw = reply("me@example.com", "Re: [audiomap] 3 new recordings").as_bytes()
        imap = mock.MagicMock()
        imap.__enter__.return_value = imap
        imap.select.return_value = ("OK", [])
        imap.search.return_value = ("OK", [b"1"])
        imap.fetch.return_value = ("OK", [(b"1", raw)])
        with mock.patch.object(search.imaplib, "IMAP4_SSL", return_value=imap), \
             mock.patch.multiple(c, EMAIL_SENDER="me@example.com", EMAIL_PASSWORD="x", PROJECT_NAME=""), \
             mock.patch.object(c, "send_email", return_value=True) as sent, \
             tempfile.TemporaryDirectory() as d:
            self.assertEqual(search.answer_mail({}, ["me@example.com"], cache=Path(d)), 1)
        criteria = imap.search.call_args[0]
        self.assertIn("UNANSWERED", criteria)
        self.assertNotIn("UNSEEN", criteria)  # Gmail marks a reply to yourself read at once
        imap.store.assert_called_with(b"1", "+FLAGS", "(\\Seen \\Answered)")
        sent.assert_called_once()

    def test_shared_answer_has_no_local_paths(self):
        hits = [{"name": "memo, car", "original": "/Users/x/secret/memo.m4a", "drive_link": "https://drive/1",
                 "drive": None, "recorded_at": None, "all": True}]
        text = search.answer_text("memo car", hits, paths=False)
        self.assertNotIn("/Users/", text)
        self.assertIn("https://drive/1", text)


class SharedRunTest(unittest.TestCase):
    def setUp(self):
        try:
            import googleapiclient  # noqa: F401
        except ImportError:
            self.skipTest("Google client libraries not installed")

    def test_shared_mode_ignores_local_setup_and_tags_subject(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d, "local.json")
            cfg.write_text(json.dumps({"AVMAPPER_WORKSPACE_DIR": "/private-show", "AVMAPPER_PROJECT_TITLE": "Local Show",
                                       "AVMAPPER_SOURCES": "/Volumes", "AVMAPPER_RECORDINGS_FOLDER_ID": "MINE",
                                       "AVMAPPER_PROJECT_DIR": "/mine", "AVMAPPER_EMAIL_RECEIVER": "me@example.com"}))
            env = {**os.environ, "AVMAPPER_CONFIG_FILE": str(cfg),
                   **shares.env_for("A1", {"name": "One", "recipients": ["host@example.com"]}, Path(d))}
            code = ("import check_new_recordings as c, json, smtplib\n"
                    "from unittest import mock\n"
                    "c.EMAIL_SENDER, c.EMAIL_PASSWORD = 'bot@example.com', 'pw'\n"
                    "with mock.patch.object(smtplib, 'SMTP_SSL') as s:\n"
                    "    c.send_email('[audiomap] New recording: x', 'body')\n"
                    "m = s.return_value.__enter__.return_value.send_message.call_args[0][0]\n"
                    "print(json.dumps([c.SOURCES, c.RECORDINGS_FOLDER_ID, c.PROJECT_FOLDER_ID, c.PROJECT_DIR, c.WORKSPACE_DIR,"
                    " str(c.ARCHIVE_INDEX), m['To'], m['Subject']]))")
            out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            sources, rec, proj, pdir, workspace, index, to, subj = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual((sources, rec, proj, pdir), ([], "", "A1", ""))
        self.assertEqual(workspace, "")
        self.assertIn(str(Path(".cache", "projects", "A1")), index)
        self.assertEqual(to, "host@example.com")
        self.assertEqual(subj, "[audiomap · One] New recording: x")

    def test_main_welcomes_new_share_and_runs_each_project(self):
        import check_new_recordings as c
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(shares, "PROJECTS_FILE", Path(d, "projects.json")), \
                mock.patch.object(shares, "credentials"), \
                mock.patch.object(shares, "shared_folders", return_value=[folder("A1", "One", sharer="host@example.com"),
                                                                          folder("B2", "Nobody")]), \
                mock.patch.object(c, "send_email", return_value=True) as send, \
                mock.patch.object(shares.subprocess, "run") as run:
            shares.main()
            saved = json.loads(Path(d, "projects.json").read_text())
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["to"], "host@example.com")
        self.assertTrue(saved["A1"]["welcomed"])
        run.assert_called_once()  # B2 has no receiver: not run, never mailed to the local receiver
        self.assertEqual(run.call_args.kwargs["env"]["AVMAPPER_SHARED_FOLDER_ID"], "A1")


if __name__ == "__main__":
    unittest.main()
