"""Simulate the complete inbox/SMTP boundary without connecting to a provider."""
import json
import smtplib
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

import check_new_recordings as scan
import recall_delivery
import search


class RecallDeliveryTest(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.cache / "recall-outbox"
        self.enterContext(patch.multiple(scan, EMAIL_SENDER="sender@example.com", EMAIL_PASSWORD="dummy",
                                         PROJECT_NAME="Private", PROJECT_TITLE="Local Show", SMTP_SERVER="example.com"))
        msg = EmailMessage()
        msg["From"] = "team@example.com"
        msg["Subject"] = "Re: [avmapper · Team] New recording"
        msg.set_content("Q12 yes")
        self.mail = self.enterContext(patch.object(search.imaplib, "IMAP4_SSL")).return_value.__enter__.return_value
        self.mail.select.return_value = ("OK", [])
        self.mail.search.return_value = ("OK", [b"1"])
        self.mail.fetch.return_value = ("OK", [(b"1 (UID 42 BODY[]", msg.as_bytes())])
        self.mail.uid.return_value = ("OK", [])
        self.smtp = self.enterContext(patch.object(scan.smtplib, "SMTP_SSL")).return_value.__enter__.return_value
        self.smtp.send_message.return_value = {}
        self.learn = self.enterContext(patch.object(search, "learned", return_value="Recall confirmation"))

    def run_mail(self):
        return search.answer_mail({}, ["team@example.com"], "Team", self.cache)

    def test_refused_then_accepted_without_learning_twice(self):
        self.smtp.send_message.side_effect = [smtplib.SMTPDataError(451, b"busy"), {}]
        self.assertEqual(self.run_mail(), 0)
        self.mail.uid.assert_not_called()
        self.mail.store.assert_not_called()
        pending = next(self.folder.glob("*.json"))
        self.assertEqual(pending.stat().st_mode & 0o077, 0)
        self.assertEqual(self.run_mail(), 1)
        self.learn.assert_called_once()
        a, b = [call.args[0] for call in self.smtp.send_message.call_args_list]
        self.assertEqual(a["Message-ID"], b["Message-ID"])
        self.assertEqual(a["Subject"], "Re: [avmapper · Team] New recording")
        self.assertEqual(a["To"], "team@example.com")
        self.assertIn("Recall confirmation", b.get_body(("plain",)).get_content())
        self.mail.uid.assert_called_once_with("STORE", b"42", "+FLAGS", "(\\Seen \\Answered)")
        self.assertFalse(pending.exists())

    def test_failed_imap_flag_only_retries_the_flag(self):
        self.mail.uid.side_effect = [("NO", []), ("OK", [])]
        self.run_mail()
        job = json.loads(next(self.folder.glob("*.json")).read_text())
        self.assertNotIn("body", job)
        self.run_mail()
        self.assertEqual(self.mail.uid.call_count, 2)
        self.smtp.send_message.assert_called_once()
        self.learn.assert_called_once()
        self.assertFalse(list(self.folder.glob("*.json")))

    def test_disconnect_checks_sent_and_never_blindly_resends(self):
        self.smtp.send_message.side_effect = smtplib.SMTPServerDisconnected()
        self.assertEqual(self.run_mail(), 0)
        self.mail.uid.assert_not_called()
        with patch.object(recall_delivery, "in_sent", side_effect=[None, False, True]) as check:
            self.assertEqual(self.run_mail(), 0)
            self.assertEqual(self.run_mail(), 0)
            self.assertEqual(self.run_mail(), 1)
            self.assertEqual(check.call_args.args[-1], self.smtp.send_message.call_args.args[0]["Message-ID"])
        self.smtp.send_message.assert_called_once()
        self.learn.assert_called_once()
        self.mail.uid.assert_called_once()

    def test_retry_after_sent_index_delay_and_two_day_window(self):
        self.smtp.send_message.side_effect = [smtplib.SMTPServerDisconnected(), {}]
        self.run_mail()
        path = next(self.folder.glob("*.json"))
        job = json.loads(path.read_text())
        job.update(attempt=0, since="2020-03-01")
        path.write_text(json.dumps(job))
        with patch.object(recall_delivery, "in_sent", return_value=False):
            self.assertEqual(self.run_mail(), 1)
        self.assertIn("01-Mar-2020", self.mail.search.call_args.args)
        self.assertEqual(self.smtp.send_message.call_count, 2)
        self.learn.assert_called_once()

    def test_sent_lookup_uses_server_folder_name_read_only(self):
        self.mail.list.return_value = ("OK", [b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Sent Mail"'])
        self.assertTrue(recall_delivery.in_sent("example.com", "user", "dummy", "<id@example.com>"))
        self.mail.select.assert_called_once_with(b'"[Gmail]/Sent Mail"', readonly=True)
        self.mail.search.assert_called_once_with(None, "HEADER", "Message-ID", '"<id@example.com>"')

    def test_old_shared_cache_cannot_disclose_local_status(self):
        with patch.object(search, "status", return_value="private") as status:
            self.assertNotIn("private", search.reply_text({}, "Is S7E3 mastered?", self.cache, paths=False))
            status.assert_not_called()
