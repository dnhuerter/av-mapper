import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import questions  # noqa: E402

VOICE_A, VOICE_B = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]


def processed(name, vec=None, tips=None, device="zoom", session=None):
    rep = {"file": name, "content": "speech", "device_group": device, "source_type": "field_recorder",
           "speakers": [{"name": None, "share": 1.0}], "tips": tips or [], "room": {"place": "outdoors_urban"},
           "_voices": [{"vec": vec, "seconds": 60, "pitch_hz": 120}] if vec else []}
    if session:
        rep["session"] = {"id": session}
    return {"report": rep, "original": f"/rec/{name}"}


def archive(*names):
    return {f"/rec/{n}": {"display_name": f"voice track {n}", "unassigned": True, "device": "zoom", "people": []} for n in names}


class ChecklistTest(unittest.TestCase):
    def test_only_three_and_most_useful_first(self):
        guess = {"code": "memory_guess", "name": "Person A", "role": ", Host", "confidence": 70, "why": ["Zoom"]}
        items = [processed("a1.wav", VOICE_A, [guess, {"code": "snr"}]), processed("a2.wav", VOICE_A),
                 processed("a3.wav", VOICE_A), processed("b1.wav", VOICE_B, device="phone"),
                 processed("b2.wav", [0.0, 0.0, 1.0], device="phone")]
        new = questions.collect(items)
        self.assertEqual([x["code"] for x in items[0]["report"]["tips"]], ["snr"])  # the question left the heads-ups
        store, arc = {}, archive("a1.wav", "a2.wav", "a3.wav", "b1.wav", "b2.wav")
        top = questions.pick(store, new, arc)
        self.assertEqual(len(top), 3)
        self.assertEqual(len(store["open"]), 5)  # the other two wait silently
        self.assertEqual(top[0]["original"], "/rec/a1.wav")  # same voice as two others
        self.assertGreater(top[0]["impact"], 2)
        shown = {q["original"] for q in top}
        self.assertFalse({"/rec/a2.wav", "/rec/a3.wav"} & shown)  # settled by the answer to a1, not asked
        self.assertFalse(shown & {q["original"] for q in questions.pick(store, [], arc)})  # never asked twice
        text = questions.checklist_text(top, {"new": 5, "unsure": 5, "missing": 0}, arc, "en")
        self.assertEqual(text.count("\nQ"), 3)
        self.assertIn("Check list", questions.checklist_html(top, {"new": 5, "unsure": 5, "missing": 1}, arc, "en"))

    def test_yes_teaches_memory_and_settles_same_voice(self):
        guess = {"code": "memory_guess", "name": "Person A", "role": "", "confidence": 70, "why": []}
        items = [processed("a1.wav", VOICE_A, [guess]), processed("a2.wav", [0.9, 0.1, 0.0]), processed("b1.wav", VOICE_B)]
        store, arc, library = {}, archive("a1.wav", "a2.wav", "b1.wav"), {}
        top = questions.pick(store, questions.collect(items), arc)
        qid = next(q["id"] for q in top if q["code"] == "memory_guess")
        reply = questions.reply(store, "ja", f"> {qid}  “voice track a1.wav”: probably Person A", arc, library, "en")
        self.assertIn("is Person A", reply)
        self.assertIn("sounds like Person A too", reply)  # follow-up: the same voice on a2
        self.assertEqual(arc["/rec/a2.wav"]["people"], ["Person A"])
        self.assertFalse(arc["/rec/a1.wav"]["unassigned"])
        self.assertTrue(arc["/rec/a1.wav"]["display_name"].startswith("Person A, "))
        self.assertEqual(library["Person A"]["devices"], {"zoom": 2})
        self.assertEqual(list(store["open"].values())[0]["original"], "/rec/b1.wav")

    def test_answers_by_id_and_asking_back(self):
        plan_q = {"code": "plan_ambiguous", "options": ["2026-02-02 Noa & Kim", "2026-02-10 Noa & Lio"],
                  "people": [["Noa", "Kim"], ["Noa", "Lio"]]}
        items = [processed("i1.wav", tips=[plan_q], session="s"), processed("w.wav", VOICE_B)]
        store, arc, library = {}, archive("i1.wav", "w.wav"), {}
        ids = {q["code"]: q["id"] for q in questions.pick(store, questions.collect(items), arc)}
        p, w = ids["plan_ambiguous"], ids["who"]
        # unclear: ask back, never guess
        self.assertIn("did not get", questions.reply(store, f"{w} hmm keine ahnung wer das sein könnte", "", arc, library, "en"))
        self.assertIn("which one", questions.reply(store, f"{p} the one with Noa", "", arc, library, "en"))
        self.assertIn("Which question", questions.reply(store, "yes", f"> {p} ...\n> {w} ...", arc, library, "en"))
        self.assertIsNone(questions.reply(store, "Memo von Person A im Auto", f"> {w}", arc, library, "en"))  # Recall
        reply = questions.reply(store, f"{p} das war der Termin am Dienstag {w} das ist Person C", "", arc, library, "de")
        self.assertIn("2026-02-10 Noa & Lio", reply)
        self.assertIn("ist Person C", reply)
        self.assertEqual(arc["/rec/i1.wav"]["people"], ["Lio", "Noa"])
        self.assertEqual(arc["/rec/w.wav"]["people"], ["Person C"])
        self.assertEqual(library["Person C"]["vec"], VOICE_B)
        self.assertFalse(store["open"])
        self.assertIn("already answered", questions.reply(store, f"{w} yes", "", arc, library, "en"))

    def test_no_and_save(self):
        guess = {"code": "memory_guess", "name": "Person A", "role": "", "confidence": 70, "why": []}
        store, arc, library = {}, archive("x.wav"), {}
        qid = questions.pick(store, questions.collect([processed("x.wav", VOICE_A, [guess])]), arc)[0]["id"]
        self.assertIn("not Person A", questions.reply(store, f"{qid} nein", "", arc, library, "en"))
        self.assertTrue(arc["/rec/x.wav"]["unassigned"])
        self.assertEqual(library["Person A"]["not"], [VOICE_A])  # learned: not this voice

    def test_no_drops_the_same_guess_elsewhere(self):
        guess = {"code": "memory_guess", "name": "Person A", "role": "", "confidence": 70, "why": []}
        store, arc, library = {}, archive("x.wav", "y.wav"), {}
        qs = questions.collect([processed("x.wav", VOICE_A, [dict(guess)]), processed("y.wav", VOICE_A, [dict(guess)])])
        qid = questions.pick(store, qs, arc, n=1)[0]["id"]
        self.assertIn("is Person B", questions.reply(store, f"{qid} nein, Person B", "", arc, library, "en"))
        self.assertFalse(store["open"])  # the second guess of A for that voice is not asked again
        self.assertEqual(library["Person A"]["not"], [VOICE_A])
        with tempfile.TemporaryDirectory() as d:
            questions.save(Path(d), store)
            self.assertEqual(questions.load(Path(d)), store)


if __name__ == "__main__":
    unittest.main()
