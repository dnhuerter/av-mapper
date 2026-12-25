import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import detection  # noqa: E402
from detection import (content_kind, describe, group_sessions, looks_cut_off, match_script,  # noqa: E402
                       quality, recorded_at, room_hint, source_type, speech_ratio, tips)
from report_mail import mail_text, session_text  # noqa: E402

SCRIPTS = [{"name": "Episode 12 Station.gdoc"}, {"name": "Episode 13 Airport.gdoc"}]


class MatchTest(unittest.TestCase):
    def test_name_hit_is_stage_c(self):
        r = match_script("Episode 12 Station Take2.wav", SCRIPTS)
        self.assertEqual((r["script"]["name"], r["stage"]), ("Episode 12 Station.gdoc", "C"))

    def test_generic_words_do_not_match(self):
        self.assertIsNone(match_script("Neue Aufnahme 12.m4a", [{"name": "Neue Aufnahme Skript.gdoc"}])["script"])
        self.assertIsNone(match_script("New Recording 12.m4a", SCRIPTS)["script"])

    def test_tie_is_stage_d(self):
        r = match_script("Episode Interview.wav", SCRIPTS)
        self.assertEqual((r["script"], r["stage"], r["reason"]["code"]), (None, "D", "tie"))


class MetaTest(unittest.TestCase):
    def test_messenger_by_name_and_date(self):
        self.assertEqual(source_type("PTT-20261103-WA0001.opus", {})[0], "messenger")
        self.assertEqual(recorded_at("PTT-20261103-WA0001.opus", {}), ("2026-11-03", "file_name"))

    def test_mp4_creation_time(self):
        info = {"tags": {"creation_time": "2026-11-03T14:22:05.000000Z"}}
        self.assertEqual(recorded_at("x.m4a", info), ("2026-11-03T14:22:05", "embedded"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg missing")
    def test_bwf_file(self):
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "ZOOM0001_Tr1.WAV"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=1", "-ar", "48000",
                            "-c:a", "pcm_s24le", "-write_bext", "1", "-metadata", "originator=ZOOM F6",
                            "-metadata", "origination_date=2026-11-03", "-metadata", "origination_time=14:22:05",
                            str(wav)], check=True)
            r = describe(wav, SCRIPTS)
        self.assertEqual((r["source_type"], r["device"]), ("field_recorder", "ZOOM F6"))
        self.assertEqual((r["recorded_at"], r["time_source"]), ("2026-11-03T14:22:05", "bwf"))
        self.assertEqual((r["duration_s"], r["sample_rate"], r["stage"]), (1.0, 48000, "D"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg missing")
    def test_video_file(self):
        with tempfile.TemporaryDirectory() as d:
            mov = Path(d) / "Interview Park.mov"  # a renamed camera clip: the video stream says camera
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64", "-f", "lavfi",
                            "-i", "sine=d=1", "-shortest", "-metadata", "creation_time=2026-11-03T14:22:05Z",
                            str(mov)], check=True)
            r = describe(mov, SCRIPTS)
            levels = detection.levels(mov)
        self.assertEqual((r["source_type"], r["recorded_at"], r["duration_s"] > 0.9), ("camera", "2026-11-03T14:22:05", True))
        self.assertTrue(levels)  # the sound is read, the picture is skipped
        self.assertIn({"code": "camera_reference"}, r["tips"])
        self.assertEqual(source_type("cover.m4a", {"video": False, "codec": "aac", "channels": 1})[0], "voice_memo")


class AppTest(unittest.TestCase):
    def test_apps(self):
        cases = {"PTT-20261103-WA0001.opus": ("whatsapp", "messenger"), "AUD-20261103-WA0002.m4a": ("whatsapp", "messenger"),
                 "WhatsApp Audio 2026-11-03 at 14.22.05.ogg": ("whatsapp", "messenger"),
                 "audio_2026-11-03_14-22-05.ogg": ("telegram", "messenger"), "x.oga": ("telegram", "messenger"),
                 "Audio Message.caf": ("imessage", "messenger"), "signal-2026-11-03-142205.m4a": ("signal", "messenger"),
                 "New Recording 3.m4a": ("iphone_memo", "voice_memo"), "Recording_20261103_142205.m4a": ("android_recorder", "voice_memo"),
                 "riverside_guest_raw.wav": ("riverside", "remote"), "GMT20261103-142205_Recording.m4a": ("zoom", "remote"),
                 "ZOOM0001_Tr1.WAV": (None, None)}
        for name, want in cases.items():
            self.assertEqual(detection.source_app(name, {}), want, name)
        self.assertEqual(detection.source_app("x.m4a", {"tags": {"encoder": "com.apple.VoiceMemos (iPhone)"}})[0], "iphone_memo")

    def test_mobile_and_remote_heads_up(self):
        lv = [(i * 0.5, -20.0) for i in range(8)] + [(4 + i * 0.5, -45.0) for i in range(8)]
        seg = [{"start": 0, "end": 4, "text": "Hallo Welt"}]
        self.assertEqual(quality(lv, seg, kind="messenger")["score"], 5)  # -45 dBFS is fine for a phone
        self.assertEqual(quality(lv, seg)["score"], 4)
        long_memo = {"source_type": "messenger", "duration_s": 3600, "content": "speech"}
        self.assertEqual(tips(long_memo), [{"code": "mobile_long", "minutes": 60}])
        reps = [{"file": "riverside_guest.wav", "source_type": "remote", "recorded_at": "2026-11-03T10:00:00",
                 "duration_s": 1800, "tips": [{"code": "remote"}]},
                {"file": "ZOOM0001.WAV", "source_type": "field_recorder", "recorded_at": "2026-11-03T09:58:00", "duration_s": 1850}]
        detection.link_double_enders(reps)
        self.assertEqual(reps[0]["tips"][-1], {"code": "remote_local", "files": ["ZOOM0001.WAV"]})
        text = mail_text(dict(reps[0], source_app="riverside", content="speech"), {"episode_dir": "X"}, "", lang="en")
        self.assertIn("Probably a Riverside remote recording from 2026-11-03.", text)
        self.assertIn("Heads-up:\nRemote interview: check the guest's mic.\nLocal recording of the same length found", text)


class BleedTest(unittest.TestCase):
    def test_lead_and_bleed(self):
        # Tr1 talks first (Tr2 hears it 8 dB lower = bleed), then Tr2 talks (Tr1 hears it 25 dB lower = clean)
        tr1 = [(i * 0.5, -20.0) for i in range(10)] + [(5 + i * 0.5, -45.0) for i in range(10)]
        tr2 = [(i * 0.5, -28.0) for i in range(10)] + [(5 + i * 0.5, -20.0) for i in range(10)]
        reps = [{"file": "ZOOM0001_Tr1.WAV", "content": "speech", "_levels": tr1},
                {"file": "ZOOM0001_Tr2.WAV", "content": "speech", "_levels": tr2}]
        mt = detection.multitrack_check(reps)
        self.assertEqual(mt["lead_share"], {"ZOOM0001_Tr1.WAV": 0.5, "ZOOM0001_Tr2.WAV": 0.5})
        self.assertEqual(mt["bleed"], [{"code": "bleed", "source": "ZOOM0001_Tr1.WAV", "tracks": ["ZOOM0001_Tr2.WAV"], "db": 8.0}])


class SessionTest(unittest.TestCase):
    def rep(self, name, ch, content, dur=600.0, t="2026-11-03T14:22:05"):
        return {"file": name, "device": "ZOOM F6", "source_type": "field_recorder", "recorded_at": t,
                "duration_s": dur, "channels": ch, "content": content}

    def test_interview_with_ambience(self):
        g = group_sessions([
            self.rep("ZOOM0001_Tr1.WAV", 1, "speech"), self.rep("ZOOM0001_Tr2.WAV", 1, "speech"),
            self.rep("ZOOM0001_TrLR.WAV", 2, "ambience"),
            self.rep("ZOOM0002_Tr1.WAV", 1, "speech", dur=120.0, t="2026-11-03T16:00:00"),
        ])
        self.assertEqual(len(g), 2)
        self.assertEqual((g[0]["kind"], g[0]["ambience"], g[0]["sessions_same_day_device"]),
                         ("multitrack_interview", ["ZOOM0001_TrLR.WAV"], 2))
        self.assertEqual(g[1]["kind"], "single")

    def test_other_day_not_grouped(self):
        g = group_sessions([self.rep("ZOOM0001_Tr1.WAV", 1, "speech"),
                            self.rep("ZOOM0001_Tr2.WAV", 1, "speech", t="2026-11-04T14:22:05")])
        self.assertEqual(len(g), 2)


class CrossDeviceSessionTest(unittest.TestCase):
    def rep(self, name, device, t, dur, src="field_recorder", content="speech"):
        return {"file": name, "device": device, "source_type": src, "recorded_at": t, "duration_s": dur,
                "content": content, "_path": f"/{name}"}

    def test_recorder_and_camera_bundled_and_lined_up(self):
        reps = [self.rep("ZOOM0001_Tr1.WAV", "ZOOM F6", "2026-11-03T14:00:00", 3600.0),
                self.rep("ZOOM0001_Tr2.WAV", "ZOOM F6", "2026-11-03T14:00:00", 3600.0),
                self.rep("MVI_0042.WAV", "Canon", "2026-11-03T14:10:00", 600.0, src="camera"),
                self.rep("PTT-20261103-WA0001.opus", None, "2026-11-03T14:20:00", 40.0, src="messenger"),
                self.rep("TASCAM_0007.WAV", "TASCAM DR-40X", "2026-11-03T14:00:30", 3500.0)]
        calls = []
        orig = detection.align
        # sound lines up the Tascam; the camera does not match by sound, so the clocks place it
        detection.align = lambda a, b: calls.append(b) or ({"offset_s": 29.4, "match": 0.9, "drift_ms_per_h": 40}
                                                           if "TASCAM" in b else {"match": 0.1})
        try:
            g = group_sessions(reps)
        finally:
            detection.align = orig
        self.assertEqual([x["files"] for x in g], [
            ["ZOOM0001_Tr1.WAV", "ZOOM0001_Tr2.WAV", "MVI_0042.WAV", "TASCAM_0007.WAV"], ["PTT-20261103-WA0001.opus"]])
        self.assertEqual(g[0]["sync"], {
            "ZOOM0001_Tr1.WAV": {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "reference"},
            "ZOOM0001_Tr2.WAV": {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "device"},
            "MVI_0042.WAV": {"offset_s": 600.0, "drift_ms_per_h": 0, "by": "clock"},
            "TASCAM_0007.WAV": {"offset_s": 29.4, "drift_ms_per_h": 40, "by": "sound"}})
        self.assertEqual(calls, ["/MVI_0042.WAV", "/TASCAM_0007.WAV"])
        self.assertNotIn("sync", g[1])
        reps[0]["session"] = g[0]
        text = session_text(reps[:3] + reps[4:], {"episode_dir": "X"}, [], lang="en")
        self.assertIn("Lined up across devices: MVI_0042.WAV +600.00 s (by the clocks only); "
                      "TASCAM_0007.WAV +29.40 s, drift 40 ms/h.", text)

    def test_sound_leads_the_camera(self):
        """The camera ran longest, so it lines up both recorders. The longest sound recorder is the reference in the end."""
        reps = [self.rep("MVI_0042.MP4", "Canon", "2026-11-03T13:59:00", 4000.0, src="camera"),
                self.rep("ZOOM0001.WAV", "ZOOM F6", "2026-11-03T14:00:00", 3600.0),
                self.rep("TASCAM_0007.WAV", "TASCAM DR-40X", "2026-11-03T14:00:30", 3500.0)]
        orig = detection.align
        detection.align = lambda a, b: {"offset_s": 90.0 if "TASCAM" in b else 60.0, "match": 0.9,
                                        "drift_ms_per_h": 50 if "TASCAM" in b else 10}
        try:
            g = group_sessions(reps)
        finally:
            detection.align = orig
        self.assertEqual(g[0]["sync"], {
            "ZOOM0001.WAV": {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "reference"},
            "TASCAM_0007.WAV": {"offset_s": 30.0, "drift_ms_per_h": 40, "by": "sound"},
            "MVI_0042.MP4": {"offset_s": -60.0, "drift_ms_per_h": -10, "by": "sound"}})

    def test_double_ender_reuses_alignment(self):
        remote = self.rep("riverside.wav", None, "2026-11-03T10:00:00", 1800.0, src="remote")
        local = self.rep("guest_local.wav", None, "2026-11-03T12:00:00", 1790.0, src="voice_memo")  # clock is off
        remote["tips"] = [{"code": "double_ender", "file": "guest_local.wav", "offset_s": 3.21, "drift_ms_per_h": 72}]
        orig = detection.align
        detection.align = lambda a, b: self.fail("already aligned")
        try:
            g = group_sessions([remote, local])
        finally:
            detection.align = orig
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["sync"]["guest_local.wav"], {"offset_s": 3.21, "drift_ms_per_h": 72, "by": "sound"})

    def test_offset_shifts_levels(self):
        # Tr2 starts 1 s later: shifted, both talk in turn instead of on top of each other
        a = [(i * 0.5, -20.0 if i < 4 else -60.0) for i in range(8)]
        b = [(i * 0.5, -20.0 if i < 4 else -60.0) for i in range(4)]
        reps = [{"file": "A", "content": "speech", "_levels": a}, {"file": "B", "content": "speech", "_levels": b}]
        mt = detection.multitrack_check(reps, {"B": {"offset_s": 2.0}})
        self.assertEqual(mt["lead_share"], {"A": 0.5, "B": 0.5})


class ContentTest(unittest.TestCase):
    def test_speech_ratio_ignores_no_speech(self):
        segs = [{"start": 0, "end": 30, "text": "Hallo und willkommen"},
                {"start": 30, "end": 60, "text": "Untertitel", "no_speech_prob": 0.9}]
        self.assertEqual(speech_ratio(segs, 100.0), 0.3)
        self.assertEqual(content_kind(0.0, [("Waves, surf", 0.6)]), "ambience")
        self.assertEqual(content_kind(0.0, [("Speech", 0.8)]), "speech")

    def test_room_hint(self):
        r = room_hint([("Inside, large room or hall", 0.4), ("Reverberation", 0.3)])  # without C50: PANNs
        self.assertEqual((r["place"], r["reverb"]), ("hall", "very_reverberant"))
        self.assertEqual(room_hint([("Speech", 0.9)])["place"], None)
        self.assertIsNone(room_hint([]))

    def test_complete_analysis_is_kept_for_an_interrupted_run(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        audio, saved = root / "x.wav", root / "pending" / "x.json"
        audio.write_bytes(b"half")
        found = {"tags": [["Waves, surf", 0.6]], "errors": {}}
        with mock.patch.object(detection, "ANALYSIS_PYTHON", root), \
                mock.patch.object(detection.workers, "ask", return_value=dict(found, errors={"voices": "x"})) as ask:
            detection.analyse(audio, saved)
            self.assertFalse(saved.exists())  # incomplete: the next run tries again
            ask.return_value = found
            self.assertEqual([detection.analyse(audio, saved) for _ in range(2)], [found, found])
            self.assertEqual(ask.call_count, 2)
            audio.write_bytes(b"complete")  # the file was still being copied
            detection.analyse(audio, saved)
            self.assertEqual(ask.call_count, 3)
            saved.write_text("{")
            self.assertEqual(detection.analyse(audio, saved), found)
            self.assertEqual(ask.call_count, 4)


class MailTest(unittest.TestCase):
    REP = {"file": "a.wav", "source_type": "studio", "content": "speech", "recorded_at": "2026-11-03",
           "quality": {"score": 4, "deductions": []}, "cut_off": False, "script": "Episode 12.gdoc",
           "stage": "C", "script_fidelity": 0.9}

    def test_reads_as_text(self):
        text = mail_text(self.REP, {"episode_dir": "Edit/Episode 12"}, "https://example.org/x", lang="en")
        self.assertIn("Probably a studio recording from 2026-11-03.\nQuality 🟢 good.\nThe last sentence sounds complete.\n"
                      "Matches the script “Episode 12.gdoc” and follows it almost word for word.", text)
        self.assertIn("I created the folder for you: Edit/Episode 12", text)

    def test_german(self):
        rep = dict(self.REP, tips=[{"code": "reverb"}])
        text = mail_text(rep, {"episode_dir": "X"}, "", lang="de")
        self.assertIn("Vermutlich eine Studioaufnahme vom 03.11.2026.\nQualität 🟢 gut.\nDer letzte Satz klingt vollständig.", text)
        self.assertIn("Heads-up:\nRaum ist deutlich hörbar", text)

    def test_interview_session_update(self):
        g = {"kind": "multitrack_interview", "id": "s1"}
        base = {"device": "ZOOM F6", "recorded_at": "2026-11-07T14:22:05", "duration_s": 600.0, "session": g,
                "script": "Episode 12.gdoc", "stage": "C", "cut_off": False}
        reps = [dict(base, file="ZOOM0001_Tr1.WAV", content="speech", quality={"score": 4, "deductions": []}),
                dict(base, file="ZOOM0001_Tr2.WAV", content="speech", quality={"score": 5, "deductions": []},
                     tips=[{"code": "level_spread"}]),
                dict(base, file="ZOOM0001_TrLR.WAV", content="ambience", cut_off=None)]
        text = session_text(reps, {"episode_dir": "X"}, ["", "", ""], lang="en")
        self.assertIn("Update on the recording from Saturday, 2026-11-07: new files have landed.", text)
        self.assertIn("The ZOOM F6 files belong to an interview: 2 voice tracks are there (Tr1, Tr2), "
                      "and the ambience runs alongside and is complete (TrLR).", text)
        self.assertIn("Sound: Tr1 🟢, Tr2 🟢.\nThe last sentence sounds complete.", text)
        self.assertIn("Heads-up:\nTr2: voice level varies a lot", text)
        self.assertNotIn("script", text.lower())  # interviews need no script check
        de = session_text([dict(reps[0], duration_s=600.0), reps[1], dict(reps[2], duration_s=300.0)], {}, [], lang="de")
        self.assertIn("Update zur Aufnahme vom Samstag, 07.11.2026", de)
        self.assertIn("aber die Atmo ist kürzer als das Interview (TrLR)", de)

    def test_heads_up_at_the_worst_spot(self):
        rep = {"content": "speech", "quality": {"snr_db": 12}, "room": {"reverb": "reverberant"},
               "sounds": [("Siren", 0.3)], "_moments": [[0, "Speech", 0.9], [90, "Siren", 0.4]],
               "_worst": {"snr": 42.0, "reverb": 300.0}}
        self.assertEqual({x["code"]: x.get("at") for x in detection.tips(rep)}, {"snr": 42.0, "reverb": 300.0, "disturbance": 90})

    def test_light_and_which_mic(self):
        vec = [1.0, 0.0]
        dry = {"file": "Mic1.wav", "content": "speech", "quality": {"score": 5, "deductions": []}, "_voices": [{"vec": vec}]}
        wet = {"file": "Mic2.wav", "content": "speech", "_voices": [{"vec": vec}],
               "quality": {"score": 3, "deductions": [{"code": "level_spread"}, {"code": "reverberant"}]}}
        self.assertEqual(detection.light(wet), {"light": "yellow", "score": 3, "why": "reverberant"})
        bleed = [{"code": "bleed", "source": "Mic2.wav", "tracks": ["Mic1.wav"], "db": 9}]
        self.assertEqual(detection.light(dry, bleed)["why"], "bleed")
        self.assertEqual(detection.advice([wet, dry]), [{"take": "Mic1.wav", "over": "Mic2.wav", "why": "reverberant"}])
        other = dict(wet, _voices=[{"vec": [0.0, 1.0]}])
        self.assertEqual(detection.advice([other, dry]), [])  # two people, two mics: nothing to choose
        g = {"kind": "multitrack_interview", "id": "s"}
        de = session_text([dict(dry, session=g), dict(wet, session=g)], {}, [], lang="de")
        self.assertIn("Ton: Mic1.wav 🟢, Mic2.wav 🟡 hallt.\nMic1.wav nehmen, Mic2.wav hallt.", de)

    def test_script_fidelity(self):
        segs = [{"text": "Hallo und willkommen zur Folge"}]
        self.assertEqual(detection.script_fidelity(segs, "Hallo und willkommen zur Folge."), 1.0)
        self.assertIsNone(detection.script_fidelity(segs, None))


class QualityTest(unittest.TestCase):
    SEG = [{"start": 0, "end": 4, "text": "Hallo Welt"}]

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg missing")
    def test_clean_speech_scores_high(self):
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "q.wav"
            # 4 s loud tone as "speech", then 4 s of quiet noise
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=4",
                            "-f", "lavfi", "-i", "anoisesrc=d=4:a=0.001", "-filter_complex",
                            "[0][1]concat=n=2:v=0:a=1", str(wav)], check=True)
            q = quality(detection.levels(wav), self.SEG, None)
        self.assertEqual(q["score"], 5)
        self.assertGreater(q["snr_db"], 30)

    def test_noisy_and_reverberant(self):
        lv = [(i * 0.5, -30.0) for i in range(8)] + [(4 + i * 0.5, -38.0) for i in range(8)]
        q = quality(lv, self.SEG, {"reverb": "very_reverberant"})
        self.assertEqual((q["score"], q["snr_db"], q["noise_floor_dbfs"]), (1, 8.0, -38.0))
        self.assertEqual(tips({"quality": q, "content": "speech"})[0]["code"], "noise_floor")

    def test_brouhaha_and_studio_limits(self):
        lv = [(i * 0.5, -20.0) for i in range(8)] + [(4 + i * 0.5, -55.0) for i in range(8)]
        ana = {"brouhaha": {"snr_db": 40.0, "c50_db": 30.0}, "dnsmos": {"ovr": 3.6}}
        self.assertEqual(quality(lv, self.SEG, room_hint([], 30.0), ana)["score"], 5)
        q = quality(lv, self.SEG, room_hint([], 30.0), ana, kind="studio")  # -55 dBFS is not enough for a studio
        self.assertEqual((q["score"], q["deductions"]), (4, [{"code": "noise_floor", "value": -55.0}]))
        self.assertEqual(room_hint([], 5.0)["reverb"], "very_reverberant")

    def test_cut_off(self):
        self.assertTrue(looks_cut_off([{"start": 50, "end": 59.5, "text": "und dann sind wir"}], 60.0))
        self.assertFalse(looks_cut_off([{"start": 50, "end": 59.5, "text": "Das war es."}], 60.0))
        self.assertIsNone(looks_cut_off([{"start": 40, "end": 45, "text": "und dann sind wir"}], 60.0))
        self.assertIsNone(looks_cut_off([{"end": 60, "text": "Und dann …"}], 60.0))
        self.assertIsNone(looks_cut_off([], 60.0))
        self.assertIs(looks_cut_off([{"end": 60, "text": "Das war es."}], 60.0), False)


if __name__ == "__main__":
    unittest.main()


A, B, C = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]  # stand-ins for voice fingerprints


class VoiceTest(unittest.TestCase):
    def track(self, name, *vecs, first=True):
        # each track loud while its own speaker talks, 30 dB lower otherwise: no level bleed
        lv = [(i * 0.5, -20.0 if (i < 10) == first else -50.0) for i in range(20)]
        return {"file": name, "content": "speech", "_levels": lv,
                "_voices": [{"seconds": 60.0 / (i + 1), "vec": v} for i, v in enumerate(vecs)]}

    def test_names_from_voice_not_order(self):
        people = [{"name": "Host A", "role": "host"}, {"name": "Guest B", "role": "guest"}]
        library = {"Host A": {"vec": A, "n": 3}}
        # Host A sits on Tr2: plan order would get it wrong, the voice gets it right; Guest B is the one left
        names = detection.name_tracks([self.track("Tr1", B), self.track("Tr2", A)], people, library)
        self.assertEqual(names["Tr2"], {"name": "Host A", "role": "host", "by": "voice"})
        self.assertEqual(names["Tr1"]["by"], "deduced")
        self.assertEqual(detection.name_tracks([self.track("Tr1", B), self.track("Tr2", A)], people)["Tr1"]["by"], "plan")

    def test_learn_and_who(self):
        library = {}
        detection.learn(library, "Host A", A)
        detection.learn(library, "Host A", [0.8, 0.6, 0.0])
        self.assertEqual(library["Host A"]["n"], 2)
        self.assertEqual(detection.who([0.9, 0.1, 0.0], library), "Host A")
        self.assertIsNone(detection.who(C, library))
        rep = self.track("ZOOM0001.WAV", A, C)
        rep["speakers"] = detection.speakers(rep, library)
        self.assertEqual(rep["speakers"], [{"name": "Host A", "share": 0.67, "register": None}, {"name": None, "share": 0.33, "register": None}])
        text = mail_text(dict(rep, content="speech"), {"episode_dir": "X"}, "", lang="en")
        self.assertIn("Voices: Host A 67%, voice 2 33%.", text)

    def test_project_memory(self):
        library = {}
        outside = {"device_group": "zoom", "room": {"place": "outdoors_urban"}, "_voices": [{"vec": A, "pitch_hz": 110.0}]}
        for _ in range(2):  # the host, twice out on a field recording
            detection.learn(library, "Host A", A)
            detection.remember(library, {"name": "Host A", "role": "host"}, outside, "Town Z")
        detection.remember(library, {"name": "Guest B", "role": "guest"},
                           {"device_group": "smartphone", "room": {"place": "small_room"}}, "Town Z")
        self.assertEqual(library["Host A"]["devices"], {"zoom": 2})
        detection.remember(library, {"name": "Host A"}, outside, "Town Y")  # known by voice only: still the host
        self.assertNotIn("locations", library["Host A"])  # the host travels: places say nothing about them
        self.assertEqual(library["Guest B"]["locations"], {"Town Z": 1})
        self.assertEqual(detection.who(A, library), "Host A")  # a profile without voice is no problem
        g = detection.guess_person(dict(outside, _voices=[{"vec": C, "pitch_hz": 112.0}]), library)
        self.assertEqual((g["name"], g["why"]), ("Host A", ["zoom", "outdoors", "low"]))
        g = detection.guess_person({"device_group": "tascam"}, library, "we met her at home in Town Z")
        self.assertEqual((g["name"], g["why"]), ("Guest B", ["Town Z"]))
        # a high voice rules the host out; nothing else fits
        self.assertIsNone(detection.guess_person(dict(outside, _voices=[{"vec": C, "pitch_hz": 220.0}]), library))
        # a reply said no: that voice is never that person again, neither guessed nor recognised
        detection.exclude(library, "Host A", C)
        self.assertIsNone(detection.guess_person(dict(outside, _voices=[{"vec": C, "pitch_hz": 112.0}]), library))
        self.assertEqual(detection.who(A, library), "Host A")  # the host's own voice still counts

    def test_bleed_per_speaker(self):
        # Tr2 also carries Tr1's voice; Tr1 carries a voice nobody else has
        mt = detection.multitrack_check([self.track("Tr1", A, C), self.track("Tr2", B, A, first=False)])
        self.assertEqual(mt["bleed"], [
            {"code": "second_voice", "source": "Tr1", "tracks": [], "seconds": 30.0},
            {"code": "voice_bleed", "source": "Tr1", "tracks": ["Tr2"], "seconds": 30.0}])

    def test_double_ender_aligned(self):
        reps = [{"file": "riverside.wav", "source_type": "remote", "recorded_at": "2026-11-03T10:00:00",
                 "duration_s": 1800, "_path": "/r.wav"},
                {"file": "guest_local.wav", "source_type": "voice_memo", "recorded_at": "2026-11-03T09:59:00",
                 "duration_s": 1790, "_path": "/l.wav"}]
        orig = detection.align
        detection.align = lambda a, b: {"offset_s": 3.21, "match": 0.8, "drift_ms_per_h": 72}
        try:
            detection.link_double_enders(reps)
        finally:
            detection.align = orig
        self.assertEqual(reps[0]["tips"], [{"code": "double_ender", "file": "guest_local.wav", "offset_s": 3.21,
                                            "drift_ms_per_h": 72}])
        text = mail_text(dict(reps[0], content="speech"), {"episode_dir": "X"}, "", lang="en")
        self.assertIn("guest_local.wav lines up with it: place it 3.21 s in, clocks drift 72 ms per hour", text)


@unittest.skipUnless((Path.home() / ".cache/avmapper/wespeaker_resnet34.onnx").exists(),
                     "voice model missing (runs in .venv-analysis)")
class VoiceModelTest(unittest.TestCase):
    """Self-check of the real model on synthetic speech: two voices told apart, offset and drift found."""

    def test_voices_and_align(self):
        try:
            import librosa
            import numpy as np
            import soundfile as sf
            import analyse_audio as aa
        except ImportError:
            self.skipTest("analysis libraries missing")
        espeak = shutil.which("espeak-ng") or shutil.which(str(Path.home() / ".local/bin/espeak-ng"))
        if not espeak:
            self.skipTest("espeak-ng missing")
        voices = ["en-us+m3", "en-us+f4"]
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        clips = []
        for i, v in enumerate(voices * 3):
            p = tmp / f"{i}.wav"
            subprocess.run([espeak, "-v", v, "-w", str(p), "This is sentence number %d, spoken slowly and clearly "
                            "for the voice fingerprint check of the nightly run." % i], check=True)
            clips.append(librosa.load(str(p), sr=16000)[0])
        talk = np.concatenate([np.concatenate([c, np.zeros(8000, "float32")]) for c in clips])
        sf.write(tmp / "talk.wav", talk, 16000)
        found = aa.voices(str(tmp / "talk.wav"), None)
        self.assertEqual(len(found), 2)
        drift = 1 + 100e-6
        remote = np.interp(np.arange(0, len(talk) * drift) / drift, np.arange(len(talk)), talk).astype("float32")
        sf.write(tmp / "remote.wav", np.concatenate([np.zeros(32000, "float32"), remote]), 16000)
        a = aa.align(str(tmp / "remote.wav"), str(tmp / "talk.wav"), chunk_s=5)
        self.assertAlmostEqual(a["offset_s"], 2.0, delta=0.02)
        self.assertGreater(a["match"], 0.5)


class RulesTest(unittest.TestCase):
    def test_naming_convention(self):
        p = detection.parse_name("ABC S01 E03 Some Title Aufnahme Host.wav")
        self.assertEqual((p["code"], p["title"], p["status"], p["addition"]), ("ABC S01 E03", "Some Title", "Aufnahme Host", None))
        self.assertEqual(detection.parse_name("abc s1e3 Some Title Retake.m4a")["addition"], "retake")
        self.assertEqual(detection.parse_name("ABC S01 E03 Part 2.wav")["addition"], "part")
        self.assertEqual(detection.parse_name("Neuaufnahme Intro.wav")["addition"], "retake")  # addition off-convention too
        self.assertIsNone(detection.parse_name("Episode 12 Station.wav")["code"])

    def test_episode_code_beats_word_overlap(self):
        scripts = [{"name": "ABC S01 E03 Harbour.gdoc"}, {"name": "ABC S01 E04 Harbour Night.gdoc"}]
        r = match_script("ABC S01 E03 Nachaufnahme.wav", scripts)
        self.assertEqual((r["script"]["name"], r["stage"], r["reason"]["code"]), ("ABC S01 E03 Harbour.gdoc", "C", "episode_code"))

    def test_device_groups(self):
        cases = {("x.wav", "ZOOM F6"): "zoom", ("x.wav", "TASCAM DR-40X"): "tascam", ("x.wav", "MixPre-6 II"): "field_recorder",
                 ("x.wav", "RODECaster Pro II"): "rode", ("x.wav", "ZOOM F2"): "lavalier", ("x.wav", "iPhone 15"): "smartphone",
                 ("x.wav", "ILCE-7SM3"): "camera", ("C0001.WAV", ""): "camera", ("ZOOM0001_Tr1.WAV", ""): "zoom",
                 ("interview.wav", ""): None,
                 # factory names from the manuals
                 ("ZOOM0002_LR.WAV", ""): "zoom", ("210101_001_Tr1.WAV", ""): "zoom", ("Scene001-001_Tr1.wav", ""): "zoom",
                 ("Scene001_001_32FP.wav", ""): None, ("MIC1.WAV", ""): "zoom", ("PRJ001_MIX.WAV", ""): "zoom",
                 ("DR0000_0001.wav", ""): "tascam", ("230123_0003.wav", ""): "tascam", ("230123_0001[001].wav", ""): "tascam",
                 ("MIXPRE-001.WAV", ""): "field_recorder", ("C0001.MP4", ""): "camera", ("MVI_0001.MP4", ""): "camera",
                 ("A001C003_260101AB.MP4", ""): "camera", ("x.m4a", "com.apple.VoiceMemos (iOS 18.1)"): "smartphone"}
        for (name, dev), want in cases.items():
            self.assertEqual(detection.device_group(name, dev), want, (name, dev))
        self.assertEqual(source_type("C0001.WAV", {}), ("camera", ""))
        self.assertIn({"code": "camera_reference"}, tips({"source_type": "camera"}))

    def test_confidence(self):
        conf = detection.confidence
        self.assertEqual(conf({"script": "s"})[0], "C")
        self.assertEqual(conf({"script": "s"}, planned=True)[0], "B")
        self.assertEqual(conf({"script": "s", "script_fidelity": 0.7}, planned=True), ("A", ["name", "content", "plan"]))
        self.assertEqual(conf({"script": None, "reason": {"code": "tie"}}, planned=True)[0], "D")
        self.assertEqual(conf({})[0], "D")


class PitchTest(unittest.TestCase):
    def test_pitch(self):
        try:
            import numpy as np
            import analyse_audio as aa
            import librosa  # noqa: F401  (only to skip without it)
        except ImportError:
            self.skipTest("librosa not installed (lives in .venv-analysis)")
        t = np.arange(0, 5, 1 / 16000)
        for hz in (110, 210):
            tone = (0.5 * np.sin(2 * np.pi * hz * t) + 0.2 * np.sin(4 * np.pi * hz * t)).astype("float32")
            self.assertAlmostEqual(aa.pitch(tone, 16000, [[0, 5]]), hz, delta=3)
        self.assertEqual([detection.register({"_voices": [{"pitch_hz": h}]}) for h in (110, 165, 210, None)],
                         ["low", None, "high", None])
