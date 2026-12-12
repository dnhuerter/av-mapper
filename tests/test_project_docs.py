import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from datetime import date  # noqa: E402

from project_docs import (build_index, classify, match_plan, missed_recordings, parse_freetext, parse_plan,  # noqa: E402
                          plan_check, read_text, script_setup, setup_check)
from report_mail import display_name  # noqa: E402

SOLO = ("SHOW (case, 2017)\nS01E05: Title\nCall-To-Action:\n"
        "Host A: Hey, before we start, a short note from me and Author B about the new season.\n"
        "Author B: Hi, this is Author B, the voice from off. You can support us now.\n"
        "Section 1: Opening\n" + "It is quiet in the courtroom when the witness speaks about that day. " * 20 +
        "\nMy name is Host and this is the show.\nCredits:\nArtikel: Some article\nArtikel: Another one\n")
from report_mail import session_text  # noqa: E402

FIX = ROOT / "benchmarks" / "fixtures"


def index():
    return build_index([(p.name, read_text(p)) for p in sorted(FIX.iterdir())])


class ProjectDocsTest(unittest.TestCase):
    def test_classify_by_name_and_content(self):
        kinds = {d["name"]: d["kind"] for d in index()["documents"]}
        self.assertEqual(kinds, {"Produktionsplan.csv": "plan", "notes_week2.md": "plan",
                                 "Folge_12.txt": "script", "ideas.md": "outline"})
        self.assertEqual(classify("random.txt", "just a sentence"), "other")

    def test_parse_plan(self):
        e = parse_plan("Datum;Gäste;Moderation;Spuren\n07.11.26;Guest B;Host A;2\n")[0]
        self.assertEqual((e["date"], e["planned_tracks"], e["kind"]), ("2026-11-07", 2, "interview"))
        self.assertEqual(e["people"], [{"name": "Host A", "role": "host"}, {"name": "Guest B", "role": "guest"}])

    def test_missing_track_and_names(self):
        rep = {"file": "ZOOM0003_Tr1.WAV", "device": "ZOOM F6", "recorded_at": "2026-11-07T14:05:00",
               "content": "speech", "duration_s": 900.0, "session": {"kind": "single"}, "cut_off": False}
        check = plan_check([rep], match_plan([rep], index()["plan"]))
        self.assertEqual(check["missing"], [{"code": "missing_tracks", "planned": 2, "found": 1}])
        text = session_text([rep], {"episode_dir": "X"}, [""], lang="en", plan=check)
        self.assertIn("The ZOOM F6 files belong to the planned interview at Studio B: Host A's track (Tr1) is there", text)
        self.assertIn("Heads-up: the interview was planned with 2 tracks, only 1 arrived", text)
        self.assertIsNone(match_plan([dict(rep, recorded_at="2026-12-01")], index()["plan"]))

    def test_freetext_plan_several_per_day(self):
        notes = ("Call notes\n- Episode 10 goes live on 05.03.2027\n"
                 "- Aufnahme Moderation Host A: 14.01.2027, 10 Uhr\n"
                 "- Interview with Guest B on 14.01.2027 at 15:30; ambience afterwards\n")
        plan = parse_freetext(notes)
        self.assertEqual([(e["date"], e["time"], e["kind"]) for e in plan],
                         [("2027-01-14", "10:00", "host"), ("2027-01-14", "15:30", "interview")])
        self.assertEqual(classify("call_notes.txt", notes), "plan")
        self.assertEqual(match_plan([{"recorded_at": "2027-01-14T15:10:00"}], plan)["kind"], "interview")
        self.assertEqual(match_plan([{"recorded_at": "2027-01-14T09:55:00"}], plan)["kind"], "host")

    def test_missed_recording(self):
        plan = parse_freetext("Aufnahme 14.01.2027 10 Uhr\nInterview 14.01.2027 15:30\nInterview 20.01.2027 11:00")
        today = date(2027, 1, 16)
        missed = missed_recordings(plan, ["2027-01-14T10:05:00"], [], today)
        self.assertEqual([(e["date"], e["time"]) for e in missed], [("2027-01-14", "15:30")])
        self.assertEqual(missed_recordings(plan, [], ["2027-01-15T08:00:00Z"], today), [])  # uploaded, not analysed yet
        self.assertEqual(missed_recordings(plan, [], [], date(2027, 3, 1)), [])  # too old, stays quiet

    def test_solo_setup_from_script_and_folder(self):
        setup = script_setup("Scripts for Host A (ready to record)/S01E05.txt", SOLO)
        self.assertEqual((setup["format"], setup["host"], setup["expected_speakers"], setup["ready"]),
                         ("solo", "Host", 1, True))
        self.assertEqual([v["name"] for v in setup["voices"]], ["Host", "Host A", "Author B"])  # no "Artikel"
        idx = build_index([("Scripts for Host A (ready to record)/S01E05.txt", SOLO)])
        self.assertEqual(idx["setup"]["format"], "solo")
        rep = {"file": "take1.wav", "content": "speech", "source_type": "studio"}
        check = setup_check([rep], idx["setup"])
        self.assertEqual(check["kind"], "host")
        self.assertEqual(display_name(rep, check["names"]["take1.wav"], lang="en"), "Host, voice track, studio")
        self.assertEqual(setup_check([rep, dict(rep, file="take2.wav")], idx["setup"])["names"], {})
        self.assertEqual(check["names"]["take1.wav"]["by"], "deduced")  # a solo take teaches the host's voice
        # two tracks: only the one whose voice is the known host gets the name
        two = [dict(rep, _voices=[{"vec": [0.0, 1.0]}]), dict(rep, file="take2.wav", _voices=[{"vec": [1.0, 0.0]}])]
        names = setup_check(two, idx["setup"], {"Host": {"vec": [1.0, 0.0], "n": 2}})["names"]
        self.assertEqual(list(names), ["take2.wav"])

    def test_dialogue_setup(self):
        text = "\n".join(f"Host A: line {i} with a few more words\nGuest B: answer {i} with words" for i in range(6))
        setup = script_setup("ep.txt", text)
        self.assertEqual((setup["format"], setup["expected_speakers"]), ("dialogue", 2))
        self.assertEqual(setup_check([{"file": "x", "content": "speech"}], setup), {})


if __name__ == "__main__":
    unittest.main()
