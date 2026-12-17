import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from report_mail import display_name, session_text  # noqa: E402


class DisplayNameTest(unittest.TestCase):
    def test_names(self):
        rep = {"file": "ZOOM0001_Tr1.WAV", "content": "speech", "source_type": "studio"}
        self.assertEqual(display_name(rep, {"name": "Person A"}, lang="en"), "Person A, voice track, studio, mic 1")
        self.assertEqual(display_name(rep, lang="de"), "Sprecherspur, Studio, Mic 1")
        self.assertEqual(display_name({"file": "ZOOM0001_TrLR.WAV", "content": "ambience", "source_type": "field_recorder"},
                                      lang="en"), "ambience, field recorder")

    def test_mail_shows_display_names(self):
        g = {"kind": "multitrack_interview", "id": "s1"}
        reps = [{"file": f"ZOOM0001_Tr{i}.WAV", "content": "speech", "session": g, "duration_s": 60.0,
                 "display_name": f"Person {c}, voice track, studio, mic {i}"} for i, c in ((1, "A"), (2, "B"))]
        text = session_text(reps, {"episode_dir": "X"}, ["", ""], lang="en")
        self.assertIn("(“Person A, voice track, studio, mic 1”, “Person B, voice track, studio, mic 2”)", text)
        self.assertNotIn("ZOOM0001", text)


class LinkTest(unittest.TestCase):
    def test_link_points_to_original_without_copy(self):
        try:
            from check_new_recordings import link_original
        except ImportError:
            self.skipTest("Google client libraries not installed")
        with tempfile.TemporaryDirectory() as d:
            original = Path(d, "src", "ZOOM0001_Tr1.WAV")
            original.parent.mkdir()
            original.write_bytes(b"audio")
            folder = Path(d, "episode")
            link = link_original(folder, original, "Person A, voice track, studio, mic 1")
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), original.resolve())
            self.assertEqual(link_original(folder, original, "Person A, voice track, studio, mic 1"), link)  # idempotent
            other = Path(d, "src", "ZOOM0002_Tr1.WAV")
            other.write_bytes(b"audio")
            self.assertNotEqual(link_original(folder, other, "Person A, voice track, studio, mic 1"), link)  # no clash
            (folder / "real.WAV").write_bytes(b"keep")
            self.assertEqual(link_original(folder, other, "real").name, "real (ZOOM0002_Tr1).WAV")  # never overwrites


class EpisodeFolderTest(unittest.TestCase):
    def test_retake_finds_existing_folder(self):
        try:
            import check_new_recordings as c
        except ImportError:
            self.skipTest("Google client libraries not installed")
        with tempfile.TemporaryDirectory() as d:
            for n in ("2026-12-01_ABC S01 E03 Harbour", "2026-12-08_ABC S01 E03 Harbour", "2026-12-01_ABC S01 E04 Night"):
                Path(d, n).mkdir()
            old, c.SCHNITT_DIR = c.SCHNITT_DIR, Path(d)
            try:
                self.assertEqual(c.find_episode_dir("ABC S01 E03 Retake", "ABC S01 E03").name, "2026-12-08_ABC S01 E03 Harbour")
                self.assertEqual(c.find_episode_dir("ABC S01 E04 Night", None).name, "2026-12-01_ABC S01 E04 Night")
                self.assertIsNone(c.find_episode_dir("Other", None))
            finally:
                c.SCHNITT_DIR = old

    def test_display_name_marks_retake(self):
        rep = {"file": "ABC S01 E03 Retake.wav", "content": "speech", "source_type": "studio", "name_parts": {"addition": "retake"}}
        self.assertEqual(display_name(rep, lang="en"), "voice track, studio, retake")


class StoryTest(unittest.TestCase):
    def test_unassigned_recording_in_plain_words(self):
        from report_mail import mail_text
        rep = {"file": "x.wav", "reason": {"code": "no_match"}, "places": ["small_room", "outdoors_urban"],
               "speakers": [{"name": None, "share": 0.5, "register": "high"}, {"name": None, "share": 0.3, "register": "low"},
                            {"name": None, "share": 0.2, "register": "low"}]}
        self.assertIn("Here 3 people talk (by pitch one woman and 2 men), first indoors in a small room, then outside in the street.",
                      mail_text(rep, {"episode_dir": "X"}, "", lang="en"))
        self.assertIn("Hier sprechen 3 Leute (der Stimmlage nach eine Frau und 2 Männer), erst drinnen",
                      mail_text(rep, {"episode_dir": "X"}, "", lang="de"))

    def test_places_fold_repeats(self):
        from detection import places
        scenes = [[0, "Inside, small room", 0.3], [30, "Inside, small room", 0.2], [60, "Outside, urban or manmade", 0.4],
                  [90, "Outside, rural or natural", 0.01]]
        self.assertEqual(places(scenes), ["small_room", "outdoors_urban"])


if __name__ == "__main__":
    unittest.main()
