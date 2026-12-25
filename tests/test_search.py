import email
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import search  # noqa: E402
import timeline  # noqa: E402

ARCHIVE = {
    "/rec/memo1.m4a": {"display_name": "Person A, voice track, voice memo", "kind": "memo", "source": "voice_memo",
                       "sounds": ["Speech", "Vehicle", "Engine"], "places": [None], "people": ["Person A"],
                       "recorded_at": "2026-11-08T19:00:00", "transcript": "we are almost at the harbour"},
    "/rec/memo2.m4a": {"display_name": "Person A, voice track, voice memo", "kind": "memo", "source": "voice_memo",
                       "sounds": ["Speech"], "places": ["small_room"], "recorded_at": "2026-11-09T08:00:00"},
    "/rec/ZOOM0001_Tr1.WAV": {"display_name": "Person B, voice track, studio, mic 1", "kind": "interview",
                              "source": "field_recorder", "places": ["small_room"], "transcript": "about the car industry"},
    "/rec/old.wav": {"display_name": "undated", "kind": "memo"},  # entry from before these fields existed
}


class SearchTest(unittest.TestCase):
    def test_person_car_memo(self):
        hits = search.search(ARCHIVE, "wo finde ich die Aufnahme von Person A im Auto - eine Memo")
        self.assertEqual(hits[0]["original"], "/rec/memo1.m4a")
        self.assertTrue(hits[0]["all"])
        self.assertNotIn("/rec/ZOOM0001_Tr1.WAV", [h["original"] for h in hits[:1]])

    def test_english_and_transcript(self):
        self.assertEqual(search.search(ARCHIVE, "where is the recording in the car")[0]["original"], "/rec/memo1.m4a")
        self.assertEqual(search.search(ARCHIVE, "harbour")[0]["original"], "/rec/memo1.m4a")
        self.assertEqual(search.search(ARCHIVE, "drinnen recorder")[0]["original"], "/rec/ZOOM0001_Tr1.WAV")

    def test_answer_text(self):
        self.assertIn("/rec/memo1.m4a", search.answer_text("car", search.search(ARCHIVE, "car")))
        self.assertIn("nothing", search.answer_text("zebra", search.search(ARCHIVE, "zebra")))

    def test_question_of_reply(self):
        msg = email.message_from_string("Subject: Re: [audiomap] new\n\nPerson A im Auto\nals Memo\n\n"
                                        "On Mon, 7 Dec 2026, avmapper wrote:\n> old update\n")
        self.assertEqual(search.question_of(msg), "Person A im Auto als Memo")

    def test_reply_to_check_list_learns(self):
        import json
        import tempfile
        import questions
        with tempfile.TemporaryDirectory() as d:
            arc = {"/rec/w.wav": {"display_name": "voice track", "unassigned": True, "people": []}}
            questions.save(Path(d), {"next": 7, "open": {"Q7": {"code": "who", "original": "/rec/w.wav",
                                                                 "files": ["/rec/w.wav"], "rep": {}}}})
            self.assertIn("is Person C", search.learned(arc, "Q7 that's Person C", "", Path(d)))
            self.assertEqual(json.loads(Path(d, "archive_index.json").read_text())["/rec/w.wav"]["people"], ["Person C"])
            self.assertIn("Person C", json.loads(Path(d, "voices.json").read_text()))
            Path(d, "project_index.json").write_text(json.dumps({"plan": [], "documents": []}))
            questions.save(Path(d), {"next": 8, "open": {"Q8": {"code": "who", "original": "/rec/w.wav",
                                                                 "files": ["/rec/w.wav"], "rep": {}}}})
            search.learned(arc, "Q8 that's Person D", "", Path(d))
            memory = json.loads(Path(d, "project_index.json").read_text())["memory"]  # the plan is corrected too
            self.assertIn("Person D", memory["people"])
            self.assertIsNone(search.learned(arc, "where is the car memo", "", Path(d)))  # a Recall search

    def test_timeline_page_has_tags(self):
        page = timeline.html(ARCHIVE)
        self.assertIn("car auto", page)
        self.assertIn('"finde"', page)


if __name__ == "__main__":
    unittest.main()


class StateTest(unittest.TestCase):
    def test_open_recordings_and_jobs(self):
        import json
        import tempfile
        archive = {"/dl/SHOW S5E8 Part 01.wav": {"display_name": "Person A, voice track, studio"},
                   "/dl/SHOW E05 Correction.wav": {"display_name": "Person A, voice track, studio"},
                   "/dl/5 SHOW S5E5 Ready.wav": {"display_name": "Person A, voice track, studio"},
                   "/dl/SHOW S5E1 Ready.wav": {"display_name": "Person A, voice track, studio"}}
        ws = {"episodes": {"S5E1": {"status": "mastered", "sessions": [], "audio": [], "masters": ["m.wav"]},
                           "S5E5": {"status": "in edit", "sessions": ["E5.logicx"], "audio": [], "masters": []}}}
        with tempfile.TemporaryDirectory() as d:
            Path(d, "project_index.json").write_text(json.dumps({"workspace": ws}))
            text = search.reply_text(archive, "is this the only unedited recording, the rest is cut? "
                                              "and can you make me a production plan?", Path(d))
        self.assertIn("Recall: Still open, with no edit session yet: S5E8 (Person A, voice track, studio).", text)
        self.assertIn("in the edit or mastered: S5E1, S5E5.", text)
        self.assertIn("a job I can't do by mail yet", text)
        self.assertNotIn("here is what I found", text)  # a question about the state is no search
