import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_new_recordings as scan
import report_mail
import timeline


class MailGraphicsTest(unittest.TestCase):
    def test_file_minutes_and_session_time_are_distinct(self):
        archive = {"a": dict(kind="interview", duration_s=120, session="a", device="one"),
                   "b": dict(kind="interview", duration_s=90, session="a", device="two"),
                   "c": dict(kind="memo", source_app="whatsapp", duration_s=10),
                   "d": dict(kind="memo", duration_s=20), "e": dict(kind="studio")}
        rows = timeline.distribution(archive, "de")
        self.assertEqual([r["label"] for r in rows], ["Interview", "Sprachmemo", "WhatsApp"])
        self.assertEqual(rows[0]["devices"], [[120], [90]])
        self.assertEqual(sum(r["seconds"] for r in rows), 240)
        self.assertEqual(timeline.status(archive)["hours"] * 3600, 150)
        self.assertEqual(timeline.distribution(archive)[1]["label"], "Voice memo")
        self.assertEqual(timeline.distribution({"a": {"duration_s": 0}}), [])

    def test_mail_escapes_text_and_works_without_inline_images(self):
        archive = {"a": dict(kind="field", duration_s=12)}
        html = report_mail.mail_html("<example>", "A & B", timeline.status(archive), "", False, "de",
                                     rows=timeline.distribution(archive, "de"))
        for part in ("&lt;example&gt;", "A &amp; B", "Reportage", "&lt;1 min"):
            self.assertIn(part, html)
        self.assertNotIn("cid:", html)
        self.assertNotIn("localhost", html)

    def test_update_mail_inlines_both_images_and_hides_shared_paths(self):
        report = dict(file="one.wav", content="speech", source_type="messenger", source_app="whatsapp",
                      duration_s=120, recorded_at="2026-03-01T10:00:00")
        item = dict(file=dict(id="file", name="one.wav"), original="one", report=report)
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
                scan, EMAIL_SENDER="a@example.com", EMAIL_RECEIVER="b@example.com", EMAIL_PASSWORD="dummy",
                CACHE_DIR=Path(tmp), SHARED_FOLDER_ID="team", SMTP_SERVER="example.com"), \
                patch.object(scan, "mail_graphics", return_value=(b"one", b"two")), \
                patch.object(scan.smtplib, "SMTP_SSL") as smtp:
            scan.notify_new_recordings([item], {"one": report})
        mail = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertIn("WhatsApp", mail.get_body(("plain",)).get_content())
        html = mail.get_body(("html",)).get_content()
        self.assertNotIn("localhost", html)
        self.assertEqual({p["Content-ID"] for p in mail.walk() if p["Content-ID"]}, {"<timeline>", "<distribution>"})
        for cid in ("timeline", "distribution"):
            self.assertIn("cid:" + cid, html)

    def test_renderer_only_receives_required_fields_and_no_stale_chart(self):
        def fake_renderer(args, **kwargs):
            data = Path(args[4]).read_text()
            self.assertNotIn("private", data)
            self.assertEqual(args[-1], "0")
            Path(args[5]).write_bytes(b"png")
        with patch.object(scan.subprocess, "run", side_effect=fake_renderer):
            self.assertEqual(scan.mail_graphics({"private.wav": {"transcript": "private"}}, ["private.wav"]),
                             (b"png", None))

    def test_bad_metadata_or_renderer_failure_keeps_mail_text(self):
        item = dict(file=dict(id="file", name="one.wav"), original="one",
                    report=dict(file="one.wav", content="speech", source_type="studio"))
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
                scan, CACHE_DIR=Path(tmp), SHARED_FOLDER_ID="team"), \
                patch.object(scan, "send_email") as send, \
                patch.object(scan.rendering, "images", side_effect=RuntimeError("bad input")), \
                patch.object(scan, "mail_html", side_effect=RuntimeError("no HTML")):
            for duration in ("unknown", 12):
                scan.notify_new_recordings([item], {"one": {"duration_s": duration}})
                subject, body = send.call_args.args
                self.assertIn("one.wav", subject)
                self.assertIn(scan.search.FOOTER, body)
            self.assertEqual(send.call_count, 2)

    def test_unavailable_temp_directory_is_optional(self):
        with patch.object(scan.rendering.tempfile, "TemporaryDirectory", side_effect=OSError):
            self.assertEqual(scan.mail_graphics({}, []), (None, None))
