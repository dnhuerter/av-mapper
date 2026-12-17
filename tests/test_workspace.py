import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import search  # noqa: E402
import workspace  # noqa: E402

FILES = ["Edit/SHOW_S5E1/SHOW S5E1_Title_V1.logicx/Alternatives/000/ProjectData", "Edit/SHOW_S5E1/SHOW_S05_E01_fix_01.wav",
         "Edit/SHOW_S5E2/SHOW S5E2_Title_V1.logicx/x", "Edit/SHOW_S5E2/host_ready.wav", "Edit/SHOW_S5E3/host_take.wav",
         "Edit/2 Edit/SHOW_S5E9 rough.logicx/x", "Edit/00 Archive/SHOW_S5E7.logicx/x",
         "Master/SHOW S5E1 Title Master.wav", "Master/SHOW_E505_Title_Master.mp3", "Master/Ad-Break IN.wav", "Master/Master Files.logicx/x",
         "Music & SFX/Library/drone S5E1.mp3", "Music & SFX/cue.wav", "SHOW Ad/whoosh.wav", "Archive/setup.pdf",
         "Edit/SHOW_S5E1/notes.pdf"]


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for f in FILES:
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_text("")
        self.ws = workspace.scan(self.root, {"2 Edit"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_codes(self):
        for name in ["SHOW_S05_E01", "SHOW S5E1 x", "S05E01-", "SHOW_E501_x", "SHOW_S5_E1_Ver.2.0_04.10.2026"]:
            self.assertEqual(workspace.code(name), "S5E1", name)
        self.assertIsNone(workspace.code("SHOW Ad-Break IN"))

    def test_status_per_episode(self):
        e = self.ws["episodes"]
        self.assertEqual(sorted(e), ["S5E1", "S5E2", "S5E3", "S5E5"])  # avmapper's own and archived sessions left out
        self.assertEqual((e["S5E1"]["status"], len(e["S5E1"]["sessions"]), len(e["S5E1"]["audio"])), ("mastered", 1, 1))
        self.assertEqual(e["S5E2"]["status"], "in edit")
        self.assertEqual(e["S5E3"]["status"], "recorded")
        self.assertEqual(e["S5E5"]["status"], "mastered")

    def test_library_not_recordings(self):
        lib = self.ws["library"]
        self.assertEqual(len(lib["music"]), 2)  # a code in a music file name does not make it an episode file
        self.assertEqual((len(lib["ads"]), len(lib["masters"]), lib["archive"]), (1, 1, ["Archive/setup.pdf"]))

    def test_recall_answers(self):
        cache = self.root / "cache"
        cache.mkdir()
        (cache / "project_index.json").write_text(json.dumps({"workspace": self.ws}), encoding="utf-8")
        self.assertIn("S5E1: mastered", search.status("ist S5E1 gemastert?", cache))
        self.assertIn("S5E4: nothing", search.status("is s05e04 done", cache))
        self.assertEqual(search.status("memo in the car", cache), "")

    def test_without_codes(self):
        """A show without episode codes: script titles and session folders find the episode, any folder names."""
        for f in ["Cut/Chapter Harbour/harbour v3.rpp", "Cut/Chapter Harbour/harbour mix.wav", "Cut/Chapter Storm/storm v1.rpp", "Cut/Template.logicx/x",
                  "Cut/loose.wav", "Finals/The Dike Final Master.wav", "Finals/Harbour.wav"]:
            (self.root / "doc" / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / "doc" / f).write_text("")
        e = workspace.scan(self.root / "doc", scripts=["Copy of The Dike at Night.txt", "Copy of Harbour.docx"])["episodes"]
        self.assertEqual(e["Copy of The Dike at Night"]["status"], "mastered")  # "Master" in the file name, title word "dike"
        self.assertEqual((e["Copy of Harbour"]["status"], len(e["Copy of Harbour"]["audio"])), ("in edit", 2))  # by title, any folder name
        self.assertEqual(e["Chapter Storm"]["status"], "in edit")  # no code, no script: the session folder is the unit
        self.assertNotIn("Cut", e)  # a template is no episode session
        self.assertIn("Copy of Harbour: in the edit", workspace.answer({"episodes": e}, "is harbour done?"))


if __name__ == "__main__":
    unittest.main()
