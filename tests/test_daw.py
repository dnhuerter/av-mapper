import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daw  # noqa: E402
from detection import chain_takes, group_sessions  # noqa: E402


def rep(file, at, dur, device="zoom", cut=None, **kw):
    return dict(file=file, recorded_at=at, duration_s=dur, device=device, content="speech", cut_off=cut, **kw)


class DetectTest(unittest.TestCase):
    def test_newest_project_file_wins_else_app(self):
        with tempfile.TemporaryDirectory() as d:
            work, apps = Path(d, "work"), Path(d, "apps")
            (work / "Old.logicx" / "Alternatives" / "x.rpp").parent.mkdir(parents=True)  # inside a package: ignored
            (work / "Old.logicx" / "Alternatives" / "x.rpp").write_text("")
            (work / "sub").mkdir()
            Path(work, "sub", "Show.als").write_text("")
            os.utime(work / "Old.logicx", (1, 1))
            Path(work, "My Template.ptx").write_text("")  # templates do not count
            self.assertEqual(daw.detect([work], apps), "ableton")
            apps.mkdir()
            (apps / "REAPER.app").mkdir()
            self.assertEqual(daw.detect([Path(d, "empty")], apps), "reaper")
            self.assertIsNone(daw.detect([], Path(d, "none")))


class ChainTest(unittest.TestCase):
    def test_stopped_recorder_parts_go_back_to_back(self):
        reps = [rep("ZOOM0002_Tr1.WAV", "2026-12-01T10:31:00", 600), rep("ZOOM0002_Tr2.WAV", "2026-12-01T10:31:00", 600),
                rep("ZOOM0001_Tr1.WAV", "2026-12-01T10:00:00", 1800, cut=True),
                rep("ZOOM0001_Tr2.WAV", "2026-12-01T10:00:00", 1800, cut=True),
                rep("ZOOM0003_Tr1.WAV", "2026-12-01T14:00:00", 300)]  # hours later: another take
        out = chain_takes(group_sessions(reps), reps)
        self.assertEqual(len(out), 2)
        g = out[0]
        self.assertEqual(g["parts"], [["ZOOM0001_Tr1.WAV", "ZOOM0001_Tr2.WAV"], ["ZOOM0002_Tr1.WAV", "ZOOM0002_Tr2.WAV"]])
        self.assertEqual(g["sync"]["ZOOM0002_Tr1.WAV"]["offset_s"], 1802.0)
        self.assertEqual(g["sync"]["ZOOM0002_Tr1.WAV"]["part"], 2)
        tracks = daw.layout(g, [dict(r, original=f"/x/{r['file']}", display_name=r["file"][-7:-4]) for r in reps])
        self.assertEqual([t["name"] for t in tracks], ["Tr1", "Tr2", "Tr1", "Tr2"])  # same mic, same DAW track

    def test_no_chain_without_transcript_hint(self):
        reps = [rep("ZOOM0001_Tr1.WAV", "2026-12-01T10:00:00", 1800), rep("ZOOM0002_Tr1.WAV", "2026-12-01T10:40:00", 600)]
        self.assertEqual(len(chain_takes(group_sessions(reps), reps)), 2)  # 10 min break and a clean ending: two takes

    def test_next_script_is_a_take_of_its_own(self):
        reps = [dict(rep("a_1#02.wav", "2026-12-01T10:00:00", 1800, cut=True), script="One.gdoc"),
                dict(rep("a_1#04.wav", "2026-12-01T10:30:10", 1800), script="Two.gdoc")]
        self.assertEqual(len(chain_takes(group_sessions(reps), reps)), 2)
        self.assertEqual(len(chain_takes(group_sessions(reps), [dict(r, script="One.gdoc") for r in reps])), 1)

    def test_no_clock_next_number_and_cut_off(self):
        reps = [rep("DR0000_0001.WAV", "2026-12-01", 900, device="tascam", cut=True),
                rep("DR0000_0002.WAV", "2026-12-01", 300, device="tascam")]
        out = chain_takes(group_sessions(reps), reps)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["sync"]["DR0000_0002.WAV"]["offset_s"], 902.0)

    def test_one_mic_stopped_other_ran_on(self):
        reps = [rep("ZOOM0001_TrLR.WAV", "2026-12-01T10:00:00", 3600),
                rep("DR0000_0001.WAV", "2026-12-01T10:00:00", 1200, device="tascam"),
                rep("DR0000_0002.WAV", "2026-12-01T10:30:00", 1800, device="tascam")]
        g = chain_takes(group_sessions(reps), reps)
        self.assertEqual(len(g), 1)
        pos = {t["path"]: t["position"] for t in daw.layout(g[0], [dict(r, original=r["file"]) for r in reps])}
        self.assertEqual(pos, {"ZOOM0001_TrLR.WAV": 0.0, "DR0000_0001.WAV": 0.0, "DR0000_0002.WAV": 1800.0})  # gap stays


class MarksTest(unittest.TestCase):
    rep = {"file": "ZOOM0001_Tr1.WAV", "duration_s": 1200.0, "cut_off": True,
           "place_changes": [[0.0, "small_room"], [930.0, "outdoors_urban"]],
           "_voices": [{"spans": [[10, 20], [21.5, 40], [50, 51]]}, {"spans": [[100, 130]]}],
           "speakers": [{"name": None}, {"name": "Person B"}], "tips": [{"code": "reverb"}]}

    def test_track_marks(self):
        from report_mail import marks
        m = marks(self.rep, "Person A", lang="en")
        self.assertEqual([(x["kind"], x["start"], x.get("end"), x["text"]) for x in m[:4]], [
            ("place", 0.0, 930.0, "Indoors in a small room"), ("place", 930.0, 1200.0, "Outside in the street"),
            ("speaker", 10, 40, "Person A"), ("speaker", 100, 130, "Person B")])  # 1 s turn left out, 1.5 s pause bridged
        self.assertEqual([x["kind"] for x in m[4:]], ["note", "note"])
        self.assertEqual(m[-1]["start"], 1199.0)  # ends mid-sentence: at the end

    def test_session_marks_count_once(self):
        a = {"name": "Mic 1", "position": 0.0, "duration": 1200.0, "marks": [
            {"kind": "place", "code": "small_room", "start": 0.0, "end": 930.0, "text": "Inside"},
            {"kind": "speaker", "start": 10.0, "end": 40.0, "text": "Person A"}]}
        b = {"name": "Mic 2", "position": 5.0, "duration": 600.0, "marks": [
            {"kind": "place", "code": "small_room", "start": 0.0, "end": 600.0, "text": "Inside"},
            {"kind": "speaker", "start": 30.0, "end": 60.0, "text": "Person A"},  # bleed: same person, overlapping
            {"kind": "note", "start": 0.0, "text": "reverb"}]}
        ms = daw.session_marks([b, a])
        self.assertEqual([(m["kind"], m["start"], m.get("end"), m["text"]) for m in ms], [
            ("place", 0.0, 930.0, "Inside"), ("speaker", 10.0, 65.0, "Person A"), ("note", 5.0, None, "Mic 2: reverb")])
        text = daw.rpp([dict(a, path="/a.wav", drift_ms_per_h=0, channels=1)])
        self.assertIn('MARKER 1 0.000 "Inside" 1', text)
        self.assertIn('NAME "Speakers"', text)
        self.assertIn('NAME "Person A"', text)


class WriteTest(unittest.TestCase):
    tracks = [{"name": "Person A, mic 1", "path": "/rec/a 1.wav", "position": 0.0, "duration": 2.0, "drift_ms_per_h": 0, "channels": 1},
              {"name": "Person A, mic 1", "path": "/rec/a 2.wav", "position": 4.0, "duration": 1.0, "drift_ms_per_h": 0, "channels": 1},
              {"name": "Camera", "path": "/rec/c.m4a", "position": 1.5, "duration": 3.0, "drift_ms_per_h": 36, "channels": 2}]

    def test_reaper_session(self):
        text = daw.rpp(self.tracks)
        self.assertEqual(text.count("<TRACK"), 2)
        self.assertEqual(text.count("<ITEM"), 3)
        self.assertIn("POSITION 4.000000", text)
        self.assertIn('FILE "/rec/a 2.wav"', text)
        self.assertIn("<SOURCE VIDEO", text)
        self.assertIn("PLAYRATE 0.999990000", text)  # 36 ms/h drift

    def test_fcpxml_parses(self):
        root = ET.fromstring(daw.fcpxml("Ep 1", self.tracks).split("\n", 2)[2])
        clips = root.findall(".//asset-clip")
        self.assertEqual([(c.get("lane"), c.get("offset")) for c in clips], [("1", "0/48000s"), ("1", "192000/48000s"), ("2", "72000/48000s")])
        self.assertTrue(root.find(".//media-rep").get("src").startswith("file:///rec/a%201.wav"))

    def test_dawproject(self):
        import zipfile
        with tempfile.TemporaryDirectory() as d:
            made = daw.write("bitwig", Path(d), "Ep 1", self.tracks, share_aaf=False)
            self.assertEqual([p.name for p in made], ["Ep 1.dawproject"])
            root = ET.fromstring(zipfile.ZipFile(made[0]).read("project.xml"))
        self.assertEqual(root.find("Arrangement/Lanes").get("timeUnit"), "seconds")
        self.assertEqual([t.get("name") for t in root.iter("Track")], ["Person A, mic 1", "Camera", "Master"])
        clips = list(root.iter("Clip"))
        self.assertEqual([c.get("time") for c in clips], ["0.000000", "4.000000", "1.500000"])
        self.assertEqual(clips[0].find("Audio/File").get("path"), "/rec/a 1.wav")
        self.assertEqual(clips[0].find("Audio/File").get("external"), "true")
        self.assertIsNotNone(clips[2].find("Warps/Audio"))  # the drifting camera is stretched

    def test_pro_tools_only_when_no_session_is_open(self):
        import contextlib
        import types
        calls = []

        class Engine:
            open_name = ""

            def session_name(self):
                return Engine.open_name

            def create_session_from_aaf(self, name, path, aaf_path):
                calls.append((name, path, aaf_path))
                Path(path, name).mkdir()
                Path(path, name, f"{name}.ptx").write_text("")
                return types.SimpleNamespace(create=lambda: None)

            def close_session(self, save_on_close):
                calls.append(save_on_close)

        fake = types.SimpleNamespace(open_engine=contextlib.contextmanager(lambda **kw: (yield Engine())))
        sys.modules["ptsl"] = fake
        try:
            with tempfile.TemporaryDirectory() as d:
                Engine.open_name = "Someone else's mix"
                self.assertIsNone(daw.protools(Path(d), "Ep 1", Path(d, "x.aaf")))
                self.assertEqual(calls, [])
                Engine.open_name = ""
                self.assertEqual(daw.protools(Path(d), "Ep 1", Path(d, "x.aaf")), Path(d, "Ep 1", "Ep 1.ptx"))
                self.assertEqual(calls, [("Ep 1", d, str(Path(d, "x.aaf"))), True])
        finally:
            del sys.modules["ptsl"]
        self.assertIsNone(daw.protools(Path("/nowhere"), "Ep 1", Path("x.aaf")))  # no py-ptsl: AAF stays the way in

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_aaf_embeds_audio_with_gap(self):
        try:
            import aaf2
        except ImportError:
            self.skipTest("pyaaf2 not installed")
        with tempfile.TemporaryDirectory() as d:
            for n, dur, ch in (("a1.wav", 2, 1), ("a2.wav", 1, 1), ("c.m4a", 3, 2)):
                subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=440:duration={dur}", "-ac", str(ch),
                                str(Path(d, n))], check=True)
            tracks = [dict(t, path=str(Path(d, n))) for t, n in zip(self.tracks, ("a1.wav", "a2.wav", "c.m4a"))]
            made = daw.write("reaper", Path(d, "2 Edit"), "Ep 1", tracks)
            self.assertEqual([p.name for p in made], ["Ep 1.rpp", "Ep 1 (to share).aaf"])
            with aaf2.open(str(made[1]), "r") as f:
                comp = next(f.content.compositionmobs())
                self.assertEqual(len(comp.slots), 3)  # mic 1, camera left, camera right
                seq = comp.slots[0].segment
                self.assertEqual([type(c).__name__ for c in seq.components], ["SourceClip", "Filler", "SourceClip"])
                self.assertEqual(seq.components[1].length, 2 * 48000)  # the recorder was stopped for 2 s
                self.assertEqual(len(list(f.content.mastermobs())), 4)


if __name__ == "__main__":
    unittest.main()
