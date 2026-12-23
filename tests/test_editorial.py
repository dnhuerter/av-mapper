import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_new_recordings as scan  # noqa: E402
import editorial  # noqa: E402
from test_editorial_coverage import paragraph  # noqa: E402

START = paragraph("start")
BODY = START + "\n" + paragraph("next")
END = paragraph("rest") + "\n" + paragraph("ending")
CREDITS = "\n[Abspann]\nBis zum nächsten Mal!"


class ScriptTest(unittest.TestCase):
    def test_longer_work_copy_and_missing_signoff(self):
        docs = [(f"S1E{i} script.txt", BODY + CREDITS) for i in range(1, 4)]
        docs += [("S01_E04 draft.txt", BODY + "\n" + END),
                 ("Recording ready/S1E4 copy.txt", BODY + "\n____\n1. https://a\n2. https://b\n" + END)]
        row = editorial.review(docs, {"E104.wav": {"transcript": BODY}})["S1E4"]
        self.assertTrue(row["longer_version"])
        self.assertEqual(row["missing"], ["outro", "farewell"])
        self.assertFalse(row["gap"])
        self.assertEqual(row["remaining"], 0)
        self.assertIn("Fassung", editorial.notice(row, "de"))

    def test_other_seasons_copies_and_later_scripts_do_not_vote(self):
        docs = [(f"S{i}E1.txt", BODY+CREDITS) for i in range(1, 6)]
        docs += [("S3E1 copy.txt", BODY+CREDITS)]*5 + [("S3E2.txt", BODY)]
        docs += [(f"S3E{i}.txt", BODY+CREDITS) for i in range(3, 7)]
        self.assertEqual(editorial.review(docs, {})["S3E2"]["missing"], [])

    def test_unrelated_draft_and_ambiguous_choice(self):
        docs = [("S1E7.txt", BODY), ("S1E7 draft.txt", END+"\n"+START)]
        self.assertFalse(editorial.review(docs, {})["S1E7"]["longer_version"])
        docs.append(("S1E7 other.txt", END))
        self.assertEqual(editorial.review(docs, {})["S1E7"], {"status": "ambiguous"})
        self.assertEqual(editorial.review(docs, {"S1E7.wav": {"transcript": paragraph("ending")}})["S1E7"]["script"], "S1E7 other.txt")
        heard = {"S1E7.wav": {"transcript": paragraph("ending")}}
        both = editorial.review([*docs, ("S1E7 third.txt", BODY+"\n"+END)], heard)["S1E7"]
        self.assertEqual(both, {"status": "ambiguous"})  # they differ before the last heard passage
        both = editorial.review([*docs, ("S1E7 third.txt", END+"\n"+BODY)], heard)["S1E7"]
        self.assertEqual(both["status"], "ambiguous")  # they differ only after it: open, but fit for comparing
        self.assertIn("text", both)

    def test_conflicting_episode_numbers_and_tiny_correction(self):
        self.assertIsNone(editorial.episode("S1E7.wav", "S2E7.txt"))
        self.assertIsNone(editorial.episode("S1E7-S1E8.wav"))
        self.assertIsNone(editorial.episode("E07.wav"))
        docs = [("S1E7.txt", BODY+"\n"+END)]
        takes = {"S1E7.wav": {"transcript": START, "script": "S2E7.txt"},
                 "correction.wav": {"transcript": paragraph("next", 16), "script": "S1E7.txt"}}
        result = editorial.review(docs, takes)["S1E7"]
        self.assertEqual(result["status"], "insufficient")
        self.assertFalse(editorial.notice(result, "en"))

    def test_mention_of_credits_does_not_end_the_story(self):
        line = "Wir hören den Abspann später."
        self.assertEqual(editorial.split_script(BODY+"\n"+line+"\n"+END+CREDITS)[0][-1], paragraph("ending"))

    def test_explicit_promise(self):
        intro = "Am Ende klären wir, wer die Rechnung bezahlt."
        body = [intro, "Wir haben beide Akten verglichen."]
        for ending, status in [("", "open"), ("Für alles kommt die Gemeinde auf.", "answer_cue"),
                               ("Das verraten wir in Teil zwei.", "deferred"),
                               ("Wir wissen auch nach der Recherche nicht, wer zahlt.", "uncertain")]:
            with self.subTest(ending=ending):
                script = body+[ending]
                self.assertEqual(editorial.closure(script, script), status)
        answer = "Die Stadt bezahlt."
        self.assertEqual(editorial.closure(body+[answer], body), "check_answer")
        self.assertEqual(editorial.closure(body+[answer], body+[answer]), "answer_cue")
        self.assertEqual(editorial.closure(body+[intro], body), "unknown")

    def test_off_script_answer_and_general_explicit_resolution(self):
        intro = "Wir klären heute, wer die Rechnung zahlt."
        self.assertEqual(editorial.closure([intro, "Wir lesen die Akten."],
                                           [intro, "Das Land zahlt."]), "unknown")
        script = ["Unsere Frage lautet, wo die Reise endet.", "Die Antwort lautet Hamburg."]
        self.assertEqual(editorial.closure(script, script), "answer_cue")
        self.assertEqual(editorial.episode("S1E123.wav"), "S1E123")

    def test_no_inference_from_punctuation(self):
        self.assertEqual(editorial.closure(["Wer bezahlt?", "Alles klar."], []), "unknown")
        self.assertEqual(editorial.closure(["Wir klären, was passiert ist.", "Pause."], []), "unknown")
        self.assertEqual(editorial.closure(["We will explain who pays. We looked everywhere."], []), "open")
        self.assertEqual(editorial.closure(["We'll explain who pays. More next episode."], []), "deferred")


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        downloads = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.multiple(scan, CACHE_DIR=self.root/"cache", DOWNLOAD_DIR=downloads, PROJECT_DIR=str(self.root),
                                              PROJECT_FOLDER_ID="", LANG="en", SHARED_FOLDER_ID=""))
        self.enterContext(mock.patch.object(scan, "walk", return_value=[]))
        self.sent = self.enterContext(mock.patch.object(scan, "send_email"))

    def test_quiet_rescan_after_script_change(self):
        path = self.root/"S1E9 script.txt"
        archive = {"S1E9.wav": {"transcript": START}}
        for text, gap in ((BODY, False), (BODY+"\n"+END, True)):
            path.write_text(text)
            scripts = []
            index = scan.load_project_index(None, scripts)
            self.assertNotIn(START, json.dumps(index))
            scan.review_scripts(scripts, archive, [])
            report = (scan.CACHE_DIR/"script_review.json").read_text()
            self.assertNotIn(START, report)
            self.assertEqual(json.loads(report)["S1E9"]["gap"], gap)
            self.assertEqual((scan.DOWNLOAD_DIR/"S1E9 script.txt").read_text(), text)  # known recordings get it as well
        self.sent.assert_not_called()

    def test_main_with_no_new_audio(self):
        (self.root/"S1E9 script.txt").write_text(START+"\n"+END)
        archive = self.root/"archive.json"
        archive.write_text(json.dumps({"S1E9.wav": {"transcript": START}}))
        with mock.patch.multiple(scan, LOCAL_ONLY=True, WORKSPACE_DIR="", ARCHIVE_INDEX=archive,
                                 STATE_FILE=self.root/"seen.json", SHARED_FOLDER_ID="shared"), \
                mock.patch.object(scan, "gather_sources", return_value=([], [], {})), \
                mock.patch.object(scan, "send_heads_ups", return_value=[]), \
                mock.patch.object(scan, "process_new") as process:
            scan.main()
        process.assert_not_called()
        self.sent.assert_not_called()
        self.assertTrue(json.loads((scan.CACHE_DIR/"script_review.json").read_text())["S1E9"]["gap"])

    def test_new_takes_and_mail(self):
        items = [{"report": {"file": f, "script": "S1E9.txt", "source_type": "studio", "content": "speech"},
                  "file": {"name": f}, "original": Path(f), "script_text": START+"\n"+END,
                  "transcript": START} for f in ("a.wav", "b.wav")]
        archive = {"S1E9.wav": {"transcript": START, "duration_s": 100, "kind": "studio"}}
        scan.review_scripts([], archive, items)
        with mock.patch.object(scan, "mail_graphics", return_value=(None, None)), \
                mock.patch.object(scan, "timeline_link", return_value=""):
            scan.notify_new_recordings(items, archive)
            for part in self.sent.call_args.args[1::2]:
                self.assertEqual(part.count("120 script words"), 1)
                self.assertNotIn(START, part)
            with mock.patch.object(scan, "SHARED_FOLDER_ID", "shared"):
                scan.notify_new_recordings(items, archive)
                self.assertNotIn("120 script words", str(self.sent.call_args))
        archive["S1E9_pickup.wav"] = {"transcript": END}
        scan.review_scripts([], archive, items)
        self.assertFalse(items[0]["report"]["script_review"]["gap"])
