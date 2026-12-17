import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import testrun  # noqa: E402


class TestrunTest(unittest.TestCase):
    def test_projects_are_top_folders_with_recordings(self):
        with tempfile.TemporaryDirectory() as d:
            for sub in ("Talk/Rec", "Docs only", ".hidden"):
                (Path(d) / sub).mkdir(parents=True)
            (Path(d) / "Talk/Rec/ZOOM0001_Tr1.WAV").touch()
            (Path(d) / ".hidden/a.wav").touch()
            (Path(d) / "Docs only/plan.md").touch()
            self.assertEqual([p.name for p in testrun.projects(Path(d))], ["Talk"])

    def test_grade_reads_what_the_run_left(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(testrun, "CACHE", Path(d) / "c"), \
                mock.patch.object(testrun, "OUT", Path(d) / "o"):
            cache, edit = Path(d) / "c" / "P", Path(d) / "o" / "P" / "2 Edit" / "s"
            cache.mkdir(parents=True), edit.mkdir(parents=True)
            entry = {"display_name": "Host A, voice track", "episode_dir": "/e/s1", "people": ["Host A"], "drive": "B2",
                     "kind": "studio", "source": "studio"}
            archive = {"/Volumes/B2/a.wav": entry, "/Volumes/B2/b.wav": dict(entry, people=[], unassigned=True)}
            (cache / "archive_index.json").write_text(json.dumps(archive))
            (cache / "voices.json").write_text(json.dumps({"Host A": {}}))
            (cache / "questions.json").write_text(json.dumps({"open": {"Q1": {"asked": "2026-12-17"}, "Q2": {}}}))
            (edit / "s.rpp").touch(), (edit / "s (to share).aaf").touch()
            rows = {name: (ok, msg) for name, ok, msg in testrun.grade(Path("/Volumes/B2/P"), "E-Mail gesendet: x")}
            self.assertEqual(rows["Assignment"][0], "yellow")  # 1 of 2
            self.assertEqual(rows["Multitrack"][0], "green")
            self.assertEqual(rows["Rough cut"], ("green", "1 Reaper"))
            self.assertIn("not connected right now", rows["Recall"][1])
            self.assertEqual(rows["Check list"], ("green", "1 questions asked, 1 waiting"))
            self.assertEqual(rows["Mail"][0], "green")

    def test_nothing_indexed_is_red(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(testrun, "CACHE", Path(d)):
            self.assertEqual(testrun.grade(Path("/x/P"), "boom\n")[0][1], "red")


if __name__ == "__main__":
    unittest.main()
