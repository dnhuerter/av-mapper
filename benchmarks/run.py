"""Benchmark: measures avmapper on synthetic, labeled test audio with no real content.

Usage: python3 benchmarks/run.py   → table on stdout and in benchmarks/RESULTS.md
Needs ffmpeg and a speech synthesizer (macOS `say` or `espeak-ng`). Without the analysis venv
(.venv-analysis) the audio cases are counted as skipped.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "macos" / "core")]
import detection as e  # noqa: E402
import editorial  # noqa: E402
import project_docs as pd  # noqa: E402
import project_groups  # noqa: E402

TEXTS = [
    "Hallo und herzlich willkommen zu einer neuen Folge. Heute geht es um Aufnahmen im Studio und unterwegs.",
    "Ich war gestern im Park und habe mit den Leuten gesprochen. Das war ein spannender Nachmittag.",
]
SCRIPTS = [{"name": n} for n in ["Episode 12 Station.gdoc", "Episode 13 Airport.gdoc", "Interview Harbour.gdoc"]]
NAME_CASES = [  # (file name, expected script or None)
    ("Episode 12 Station Take2.wav", "Episode 12 Station.gdoc"),
    ("E13 Airport final.wav", "Episode 13 Airport.gdoc"),
    ("Interview_Harbour_Tr1.WAV", "Interview Harbour.gdoc"),
    ("Neue Aufnahme 12.m4a", None),
    ("ZOOM0001_Tr1.WAV", None),
    ("Episode Interview.wav", None),
]
META_CASES = [  # (file name, source type, date)
    ("PTT-20261103-WA0001.opus", "messenger", "2026-11-03"),
    ("AUDIO-2026-11-03-14-22-05.m4a", "messenger", "2026-11-03T14:22:05"),
    ("Recording_20261103_142205.m4a", "voice_memo", "2026-11-03T14:22:05"),
    ("ZOOM0007.WAV", "field_recorder", None),
    ("260311_001.WAV", "field_recorder", None),
]
RULE_CASES = [  # (file name, episode code, addition): naming convention with made-up show codes
    ("ABC S01 E03 Harbour Aufnahme Host.wav", "ABC S01 E03", None),
    ("ABC S1E3 Harbour Nachaufnahme.wav", "ABC S01 E03", "retake"),
    ("XYZ S02 E11 Night Part 2.m4a", "XYZ S02 E11", "part"),
    ("Episode 12 Station Take2.wav", None, None),
]
DEVICE_CASES = [  # (file name, embedded device name, group); file name patterns are unverified factory defaults
    ("x.wav", "ZOOM F6", "zoom"), ("x.wav", "TASCAM DR-40X", "tascam"), ("x.wav", "MixPre-6 II", "field_recorder"),
    ("x.wav", "RODECaster Pro II", "rode"), ("x.wav", "DJI Mic 2", "lavalier"), ("x.wav", "iPhone 15", "smartphone"),
    ("C0001.WAV", "", "camera"),
    # factory names from the makers' manuals (docs/devices.md)
    ("Scene001-001_Tr1.wav", "", "zoom"), ("MIC1.WAV", "", "zoom"), ("DR0000_0001.wav", "", "tascam"),
    ("MIXPRE-001.WAV", "", "field_recorder"), ("MVI_0001.MP4", "", "camera"),
]
APP_CASES = [  # (file name, app)
    ("WhatsApp Audio 2026-11-03 at 14.22.05.ogg", "whatsapp"), ("AUD-20261103-WA0002.m4a", "whatsapp"),
    ("audio_2026-11-03_14-22-05.ogg", "telegram"), ("Audio Message.caf", "imessage"),
    ("signal-2026-11-03-142205.m4a", "signal"), ("New Recording 3.m4a", "iphone_memo"),
    ("riverside_guest_raw.wav", "riverside"), ("GMT20261103-142205_Recording.m4a", "zoom"),
    ("ZOOM0001_Tr1.WAV", None),
]


FOLDER_CASES = [  # (folder of a recording without date or label, name in the project list)
    ("Harbour Session 1/Audio Files", "Harbour Session 1"), ("Harbour Session 2/Media/Audio Files", "Harbour Session 2"),
    ("Harbour Session 1/Bounces", "Harbour Session 1 · Bounces"), ("Audio Files", "Audio Files"), ("Harbour/Guests", "Guests"),
]


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def tts(text: str, out: Path) -> None:
    raw = out.with_suffix(".tts.aiff" if shutil.which("say") else ".tts.wav")
    if shutil.which("say"):
        subprocess.run(["say", "-v", "Anna", "-o", str(raw), text], check=True)
    else:
        subprocess.run(["espeak-ng", "-v", "de", "-w", str(raw), text], check=True)
    # 2 s of silence in front, padded to 20 s
    ff("-i", str(raw), "-af", "adelay=2000,apad=whole_dur=20,highpass=f=60", "-ar", "48000", "-ac", "1",
       "-c:a", "pcm_s24le", str(out))


def bwf(src: Path, out: Path, extra_af: str = "", channels: int = 1) -> None:
    af = ["-af", extra_af] if extra_af else []
    ff("-i", str(src), *af, "-ar", "48000", "-ac", str(channels), "-c:a", "pcm_s24le", "-write_bext", "1",
       "-metadata", "originator=ZOOM F6", "-metadata", "origination_date=2026-11-03",
       "-metadata", "origination_time=14:22:05", str(out))


def audio_cases(d: Path) -> list[tuple[str, str, bool]]:
    """(case, expectation, passed) for the audio cases."""
    a, b = d / "a.wav", d / "b.wav"
    tts(TEXTS[0], a)
    tts(TEXTS[1], b)
    noise = d / "noise.wav"
    ff("-f", "lavfi", "-i", "anoisesrc=d=20:c=pink:a=0.08", "-ar", "48000", str(noise))
    files = {
        "clean": d / "ZOOM0001_Tr1.WAV", "second": d / "ZOOM0001_Tr2.WAV", "atmo": d / "ZOOM0001_TrLR.WAV",
        "noisy": d / "noisy.wav", "reverb": d / "reverb.wav",
    }
    bwf(a, files["clean"])
    bwf(b, files["second"])
    bwf(noise, files["atmo"], channels=2)
    ff("-i", str(a), "-i", str(noise), "-filter_complex", "[0][1]amix=inputs=2:weights=1 0.8", str(d / "n.wav"))
    bwf(d / "n.wav", files["noisy"])
    # church-like reverb: impulse response from decaying noise (RT60 about 1 s)
    ir = d / "ir.wav"
    ff("-f", "lavfi", "-i", "anoisesrc=d=1.5:a=0.5:r=48000", "-af", "volume='exp(-6*t)':eval=frame", str(ir))
    ff("-i", str(a), "-i", str(ir), "-filter_complex", "[0][1]afir=dry=3:wet=10", str(d / "r.wav"))
    bwf(d / "r.wav", files["reverb"])
    r = {k: e.describe(p, []) for k, p in files.items()}
    groups = e.group_sessions([r["clean"], r["second"], r["atmo"]])
    q = lambda k: (r[k].get("quality") or {}).get("score") or 0  # noqa: E731
    return [
        ("Speech detected (clean)", "speech", r["clean"]["content"] == "speech"),
        ("Ambience detected (stereo noise)", "ambience", r["atmo"]["content"] == "ambience"),
        ("Quality, clean", "score ≥ 4", q("clean") >= 4),
        ("Quality, noisy", "score ≤ 3", 0 < q("noisy") <= 3),
        ("Reverb detected", "reverberant", (r["reverb"].get("room") or {}).get("reverb", "").endswith("reverberant")),
        ("Reverb, clean", "dry", (r["clean"].get("room") or {}).get("reverb") == "dry"),
        ("Multitrack interview grouped", "1 session, 3 tracks",
         len(groups) == 1 and groups[0]["kind"] == "multitrack_interview" and groups[0]["ambience"] == [files["atmo"].name]),
    ]


def main() -> None:
    rows = []
    for name, want in NAME_CASES:
        got = (e.match_script(name, SCRIPTS)["script"] or {}).get("name")
        rows.append(("Script matching", f"{name} → {want or 'none'}", got == want))
    for name, kind, when in META_CASES:
        got = (e.source_type(name, {})[0], e.recorded_at(name, {})[0])
        rows.append(("Source type and date", f"{name} → {kind}, {when or '-'}", got == (kind, when)))
    for name, code, add in RULE_CASES:
        got = e.parse_name(name)
        rows.append(("Naming convention", f"{name} → {code or 'none'}, {add or 'new folder'}",
                     (got["code"], got["addition"]) == (code, add)))
    for name, dev, group in DEVICE_CASES:
        rows.append(("Device groups", f"{dev or name} → {group}", e.device_group(name, dev) == group))
    for case, rep, planned, stage in [("name only", {"script": "s"}, False, "C"), ("name + plan", {"script": "s"}, True, "B"),
                                      ("name + content + plan", {"script": "s", "script_fidelity": 0.8}, True, "A"),
                                      ("no signal", {}, False, "D")]:
        rows.append(("Confidence", f"{case} → stage {stage}", e.confidence(rep, planned)[0] == stage))
    for name, app in APP_CASES:
        rows.append(("Messenger and remote apps", f"{name} → {app or 'none'}", e.source_app(name, {})[0] == app))
    for folder, name in FOLDER_CASES:
        rows.append(("Project list", f"{folder} → {name}",
                     project_groups.collect([("Track 1.wav", {"relative_folder": folder})])[0]["name"] == name))
    tr1 = [(i * 0.5, -20.0) for i in range(10)] + [(5 + i * 0.5, -45.0) for i in range(10)]
    tr2 = [(i * 0.5, -28.0) for i in range(10)] + [(5 + i * 0.5, -20.0) for i in range(10)]
    mt = e.multitrack_check([{"file": "Tr1", "content": "speech", "_levels": tr1}, {"file": "Tr2", "content": "speech", "_levels": tr2}])
    rows.append(("Multitrack bleed", "Tr1 8 dB into Tr2 → bleed; Tr2 25 dB into Tr1 → clean",
                 [b["source"] for b in mt.get("bleed", [])] == ["Tr1"]))
    # Logic writes the recording time behind the audio and leaves out the pad byte after an odd length
    with tempfile.TemporaryDirectory() as d:
        mics = []
        for name, start in (("Mic_1#02", "13:33:10"), ("Mic_2#02", "13:33:10"), ("Mic_1#04", "15:51:55"), ("Mic_2#04", "15:51:55"),
                            ("Mic_1#04 copy", "15:51:55")):
            stamp = bytes(320) + b"2026-01-16" + start.encode()
            wav = Path(d) / f"{name}.wav"
            wav.write_bytes(b"RIFF\0\0\0\0WAVEdata" + (3).to_bytes(4, "little") + b"\1\2\3bext" + len(stamp).to_bytes(4, "little") + stamp)
            mics.append({"file": wav.name, "duration_s": 60.0, "recorded_at": e.recorded_at(wav.name, {"tags": e.bext(wav)})[0]})
    rows.append(("Microphones from Logic", "2 takes with 2 microphones → 2 sessions, a copy stays out",
                 [g["files"] for g in e.group_sessions(mics)] == [[m["file"] for m in part] for part in (mics[:2], mics[2:4], mics[4:])]))
    # Project documents: made-up plan, script and outline in benchmarks/fixtures
    fix = Path(__file__).parent / "fixtures"
    idx = pd.build_index([(p.name, pd.read_text(p)) for p in sorted(fix.iterdir())])
    want = {"Produktionsplan.csv": "plan", "notes_week2.md": "plan", "Folge_12.txt": "script", "ideas.md": "outline"}
    for d in idx["documents"]:
        rows.append(("Project documents", f"{d['name']} → {want.get(d['name'])}", d["kind"] == want.get(d["name"])))
    rows.append(("Project documents", "plan parsed → 4 entries, interview with 2 people and 2 tracks",
                 len(idx["plan"]) == 4 and len(idx["plan"][0]["people"]) == 2 and idx["plan"][0]["planned_tracks"] == 2))
    one = {"file": "ZOOM0003_Tr1.WAV", "device": "ZOOM F6", "recorded_at": "2026-11-07T14:05:00", "content": "speech"}
    check = pd.plan_check([one], pd.match_plan([one], idx["plan"]))
    rows.append(("Plan check", "1 of 2 planned interview tracks → heads-up 'missing tracks'",
                 check.get("missing") == [{"code": "missing_tracks", "planned": 2, "found": 1}]))
    rows.append(("Plan check", "recording on an unplanned day → no plan match",
                 pd.match_plan([dict(one, recorded_at="2026-12-01")], idx["plan"]) is None))

    # Two versions of one script, both marked as recording ready
    said = [" ".join(f"{topic}{n}" for n in range(20)) for topic in ("harbour", "ferry", "storm", "island")]
    ready = [("Recording ready A/S1E6.txt", "\n".join(said[:3])), ("Recording ready B/S1E6.txt", "\n".join([*said[:2], said[3]]))]
    for case, heard, status in (("one version fits the recording better → that one", said[:3], "matched"),
                                ("recording ends before they differ → open, but compared", said[:2], "ambiguous")):
        got = editorial.review(ready, {"S1E6.wav": {"transcript": " ".join(heard)}})["S1E6"]
        rows.append(("Script versions", case, got["status"] == status and got.get("text") == ready[0][1]))
    # A misheard name and a number written as a digit are still read, a passage that is not there is not
    script = ["Am Morgen fährt das Schiff Mirella mit nur noch 3 Gästen aus dem Hafen zur kleinen Insel.",
              "Der Leuchtturm am Kap blieb in dieser Nacht dunkel, weil niemand das Öl rechtzeitig nachgefüllt hatte."]
    heard = script[0].replace("Mirella", "Mirela").replace("3", "drei")
    rows.append(("Script passages", "misheard name and number → read, only the unspoken passage is missing",
                 editorial.gaps(script, [heard]) == [(1, 1)]))
    script = "Dieser Bericht enthält Beschreibungen schwerer Stürme auf See."
    for case, heard, same in (("two words misheard as one → the script's words", "Dieser Bericht entheltbeschreibungen schwerer Stürme", True),
                              ("an added “keine” → stays as heard", "Dieser Bericht enthält keine Beschreibungen schwerer Stürme", False)):
        rows.append(("Script passages", case, (editorial.as_scripted([heard], script)[0] == editorial._words(script)[:6]) == same))
    # File names read against the plan and scripts (made-up names)
    named = pd.parse_plan("Datum;Moderation;Gäste\n02.02.2026;Noa;Kim\n09.02.2026;Noa;Lio\n")
    rows.append(("Plan from file name", "Interview 2.2.26.wav → planned interview Noa & Kim",
                 [x["name"] for x in (pd.match_plan([{"file": "Interview 2.2.26.wav"}], named) or {}).get("people", [])] == ["Noa", "Kim"]))
    rows.append(("Plan from file name", "Interview Lio.wav → interview on 2026-02-09",
                 (pd.match_plan([{"file": "Interview Lio.wav"}], named) or {}).get("date") == "2026-02-09"))
    docs = [{"setup": pd.script_setup("s.txt", "Noa: Hello and welcome.\nKim: Thanks, glad to be here.\n")}]
    rows.append(("Plan from file name", "Interview Kim.wav, no plan → script says Noa and Kim talk",
                 {x["name"] for x in (pd.match_plan([{"file": "Interview Kim.wav"}], [], docs) or {}).get("people", [])} == {"Noa", "Kim"}))
    rows.append(("Plan from file name", "Interview Noa.wav (host of both) → asked in the mail, no guess",
                 pd.match_plan([{"file": "Interview Noa.wav"}], named) is None
                 and (pd.plan_question([{"file": "Interview Noa.wav"}], named) or {}).get("code") == "plan_ambiguous"))
    two = pd.parse_plan("Datum;Ort;Moderation;Gäste\n02.02.2026;Garten;Noa;Frau Kim\n02.02.2026;Studio;Noa;Herr Lio\n")
    low = {"file": "Interview 2.2.26.wav", "content": "speech", "_voices": [{"vec": [1.0], "pitch_hz": 110.0}]}
    rows.append(("Voice and place", "two interviews that day, lower voice → the one with Herr Lio",
                 (pd.match_plan([low], two) or {}).get("people", [{}, {}])[1].get("name") == "Lio"))
    atmo = {"file": "ZOOM0009_TrLR.WAV", "content": "ambience", "sounds": [("Bird vocalization, bird call, bird song", 0.4)]}
    rows.append(("Voice and place", "atmo with birds, no name → plan entry in the garden",
                 (pd.match_plan([atmo], two) or {}).get("location") == "Garten"))
    three = pd.parse_plan("Datum;Ort;Art;Gäste\n02.02.2026;Studio A;Interview;Kim\n02.02.2026;Garten;Interview;Lio\n"
                          "02.02.2026;Handy;Sprachmemo;Noa\n")
    for kind, where in (("field_recorder", "Garten"), ("studio", "Studio A"), ("voice_memo", "Handy")):
        rows.append(("Device type and plan", f"Interview 2.2.26.wav from a {kind} → {where}",
                     (pd.match_plan([{"file": "Interview 2.2.26.wav", "source_type": kind}], three) or {}).get("location") == where))

    can_audio = shutil.which("ffmpeg") and (shutil.which("say") or shutil.which("espeak-ng")) and e.ANALYSIS_PYTHON.exists()
    if can_audio:
        with tempfile.TemporaryDirectory() as d:
            rows += [("Audio", f"{case} → {want}", ok) for case, want, ok in audio_cases(Path(d))]
    else:
        rows.append(("Audio", "skipped (ffmpeg, speech synthesizer or .venv-analysis missing)", None))

    lines = [f"# Benchmark results ({date.today().isoformat()})", "", "| Area | Case | Result |", "|---|---|---|"]
    lines += [f"| {a} | {c} | {'pass' if ok else 'skip' if ok is None else 'FAIL'} |" for a, c, ok in rows]
    scored = [ok for *_, ok in rows if ok is not None]
    lines += ["", f"**{sum(scored)} / {len(scored)} passed**"]
    text = "\n".join(lines) + "\n"
    print(text)
    (Path(__file__).parent / "RESULTS.md").write_text(text, encoding="utf-8")
    sys.exit(not all(scored))


if __name__ == "__main__":
    main()
