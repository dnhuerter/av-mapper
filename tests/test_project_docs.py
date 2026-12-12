import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from datetime import date  # noqa: E402

from project_docs import (build_index, classify, match_plan, missed_recordings, parse_freetext, parse_plan,  # noqa: E402
                          plan_check, read_text)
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


if __name__ == "__main__":
    unittest.main()
