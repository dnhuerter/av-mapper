import base64
import json
import shutil
import sys
import wave
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "macos" / "core"))
import pytest  # noqa: E402
import recording  # noqa: E402


def test_detail_reads_waveform_transcript_and_script(tmp_path, monkeypatch):
    audio, cache, episode = tmp_path / "Take 1.wav", tmp_path / ".cache", tmp_path / "episode"
    for folder in (cache / "transcripts", episode, tmp_path / "downloads"):
        folder.mkdir(parents=True)
    with wave.open(str(audio), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        w.writeframes(array("h", [0] * 8000 + [-20000] * 8000).tobytes())
    monkeypatch.setattr(recording, "convert", shutil.copy)
    said = ["The last boat left the harbour at noon.", "Hold on, let me take that one again.", "Yes."]
    segments = [{"start": i * 5.0, "end": i * 5.0 + 4, "text": t} for i, t in enumerate(said)]
    stem = cache / "transcripts" / "Take 1.segments.json"
    stem.write_text(json.dumps(segments))
    (tmp_path / "downloads" / "S02E01_ Ferry.txt").write_text("Intro. " + said[0])
    (episode / "avmapper_report.json").write_text(json.dumps({
        "file": "Take 1.wav", "original": str(audio), "sample_rate": 48000, "channels": 1, "script_fidelity": 0.71,
        "quality": {"score": 4, "noise_floor_dbfs": -62.0}, "speakers": [{"name": "Person A", "share": 1.0}],
        "reason": {"code": "episode_code", "words": ["S2E1"]}}))
    track = {"episode_dir": str(episode), "script": "S02E01: Ferry", "transcript": " ".join(said)}
    index = cache / "archive_index.json"
    index.write_text(json.dumps({str(audio): track}))
    key = recording.ident(str(audio))

    info = recording.detail(key, [str(cache)])
    peaks = base64.b64decode(info["peaks"])
    assert len(peaks) == 200 and peaks[0] == 0 and peaks[-1] == 255
    assert [s[3] for s in info["segments"]] == [True, False, None]
    assert info["match"] == 0.71 and info["voices"] == ["Person A"]
    assert ["Quality", "4/5"] in info["facts"] and ["Noise floor", "-62 dBFS"] in info["facts"]

    # A transcript that is only named alike belongs to another recording.
    index.write_text(json.dumps({str(audio): {**track, "transcript": "Something else."}}))
    assert recording.detail(key, [str(cache)])["segments"] == []

    audio.unlink()  # unplugged drive: everything but the waveform still shows
    gone = recording.detail(key, [str(cache)])
    assert "path" not in gone and gone["peaks"] == [] and "not connected" in gone["error"] and gone["facts"]


def test_purpose_only_claims_what_is_known():
    studio = {"source": "studio"}
    say = lambda name, track, voices, s=1800: recording.purpose(name, track, voices, s)  # noqa: E731
    assert say("Show_S02E05.wav", studio, ["Person A"]) == "Host recording by Person A for season 2, episode 5."
    assert say("Show_S02E05_Teil2.wav", studio, ["Person A"]) == "Host recording by Person A for season 2, episode 5, part 2."
    assert say("Show_S2E3_Korrekturen.wav", studio, ["Person A"], 13) == "Short correction by Person A for season 2, episode 3."
    assert say("Show_S2E3_Korrektur.wav", studio, ["Person A"]) == "Corrected host recording by Person A for season 2, episode 3."
    assert say("Talk.wav", {"kind": "interview"}, ["Person A", "Person B"]) == \
        "Interview with Person A and Person B. Not assigned to an episode yet."
    assert say("Track 1.wav", studio, []) == "Recording. Not assigned to an episode yet."


def test_script_line_names_what_is_missing():
    import editorial
    body = [" ".join(f"{part}{i}" for i in range(20)) for part in ("start", "middle", "end")]

    def line(*heard):
        said = [" ".join(heard)]
        return recording.script_line("S02E05 Ferry.docx", editorial.read_share(body, said),
                                     editorial.coverage(body, said)["remaining"], body, said)
    assert line(*body) == "Full recording of script: S02E05 Ferry"
    assert line(body[0], body[2]) == "67% of script: S02E05 Ferry\nMissing: “middle0 middle1 middle2 middle3 middle4 …”"
    assert line(*body[:2]) == "67% of script: S02E05 Ferry\nEnded after “… middle15 middle16 middle17 middle18 middle19”"
    assert line("something else") == ""


def test_red_passages_are_deviations_not_misheard_words():
    script = "The captain blames faulty compasses today. This story contains descriptions of storms."

    def mark(said):
        return recording.on_script([{"text": said}], script)[0]
    assert mark("This story containdescribtions of storms.")
    assert mark("The captain blames faulti compases today.")
    assert mark("This story contains no descriptions of storms.") is False
    assert mark("This story shows pictures of storms.") is False
    assert mark("Hold on, let me take that one again.") is False


def test_recurring_intro_and_outro_do_not_count_as_missing(tmp_path):
    def words(name, n=15):
        return " ".join(f"{name}{i}" for i in range(n))
    downloads, cache = tmp_path / "downloads", tmp_path / ".cache"
    downloads.mkdir()
    cache.mkdir()
    old = [words(f"old{i}x") for i in range(20)]
    new = [words(f"new{i}x") for i in range(8)]
    (downloads / "S02E04 A.txt").write_text("\n".join([words("intro"), *old, words("outro")]))
    script = "\n".join([words("intro"), *new, words("outro")])
    archive = {"S02E04.wav": {"transcript": " ".join(old)}, "S02E05.wav": {"transcript": " ".join(new), "source": "studio"}}

    def ask():
        (cache / "archive_index.json").write_text(json.dumps(archive))
        return recording.script_status(cache, "S02E05.wav", archive["S02E05.wav"], script, "ABC S02E05 (Test): B")
    assert ask() == ("Full recording of script: B", True, "Recurring intro and outro not counted.")
    archive["S02E05.wav"]["transcript"] = " ".join(new[:6])  # what is really missing still shows
    assert ask()[0].startswith("75% of script: B\nEnded after") and ask()[2] == "Recurring intro and outro not counted."
    archive["S02E05.wav"]["transcript"] = " ".join(new)
    archive["S02E04.wav"]["transcript"] = " ".join([words("intro"), *old, words("outro")])  # the host reads them live
    assert ask()[0].startswith("80% of script: B\n")


def test_script_status_from_the_review(tmp_path):
    take = {"Show_S02E05.wav": {"transcript": "x", "source": "studio"}}
    status = lambda: recording.script_status(tmp_path, "Show_S02E05.wav", take["Show_S02E05.wav"], "", "S02E05 Ferry.docx")  # noqa: E731
    review = {"status": "matched", "remaining": 0, "script": "S02E05 Ferry"}
    (tmp_path / "archive_index.json").write_text(json.dumps(take))
    (tmp_path / "script_review.json").write_text(json.dumps({"S2E5": review}))
    assert status() == ("Read to the end of script: S02E05 Ferry", False, "")  # that does not prove the middle
    (tmp_path / "script_review.json").write_text(json.dumps({"S2E5": {**review, "read": 0.95}}))
    assert status() == ("Full recording of script: S02E05 Ferry", True, "")
    # Several takes: the review cannot say what this one holds.
    (tmp_path / "archive_index.json").write_text(json.dumps({**take, "Show_S02E05_2.wav": {}}))
    assert status() == ("", False, "")


def test_new_reading_or_edited_copy(tmp_path, monkeypatch):
    lines = [" ".join(f"w{n}x{i}" for i in range(15)) for n in range(40)]
    first = [{"start": n * 5.0, "text": t} for n, t in enumerate(lines)]
    copy = [{"start": s["start"] + (8 if n > 20 else 0), "text": s["text"]} for n, s in enumerate(first)]
    again = [{"start": s["start"] * 1.2, "text": s["text"]} for s in first]
    text = " ".join(lines)
    old = {"recorded_at": "2026-10-01T10:00", "transcript": text}
    new = {"recorded_at": "2026-10-20T10:00", "transcript": text}
    archive = {"S02E05.wav": old, "S02E05 new.wav": new}

    def ask(segments):
        monkeypatch.setattr(recording, "transcript", lambda c, p, t: first if t is old else segments)
        return recording.read_before(tmp_path, archive, "S02E05 new.wav", new, "S2E5")
    assert ask(again) is True and ask(copy) is False
    assert recording.read_before(tmp_path, archive, "S02E05.wav", old, "S2E5") is None  # nothing earlier
    say = lambda full, redo: recording.purpose("S02E05 Korrektur.wav", {"source": "studio"}, [], 1800, full, redo)  # noqa: E731
    assert say(True, True) == "Complete new recording for season 2, episode 5."
    assert say(True, None) == "Complete corrected recording for season 2, episode 5."
    assert say(False, None) == "Corrected recording for season 2, episode 5."
    assert say(True, False) == "Corrected recording for season 2, episode 5."
    assert recording.purpose("S02E05 b.wav", {"source": "studio"}, [], 1800, True, False) == \
        "Recording for season 2, episode 5, a later version."
    assert [recording.detection.part_number(n) for n in ("S02E05_Teil2", "S02E05 Part 01", "S02E05")] == [2, 1, None]


def test_condition_edited_raw_or_unknown():
    said = [" ".join(f"w{n}x{i}" for i in range(12)) for n in range(6)]
    clean, retaken = " ".join(said), " ".join(t + " " + t for t in said[:3])
    good = {"quality": {"score": 5}, "cut_off": False}

    def ask(text, share, report=good, source="studio"):
        return recording.condition({"source": source, "transcript": text}, report, share)
    assert ask(clean, .15) == "Edited, pauses cleaned up, ready for production."
    assert ask(clean, .15, {}) == "Edited, pauses cleaned up."
    assert ask(retaken, 0) == "Raw recording with 3 repeated passages, needs cleanup."
    # Room tone alone, retakes with muted pauses or a remote app prove nothing.
    assert ask(clean, 0) == ask(retaken, .15) == ask(clean, .15, source="remote") == ""


def test_muted_pauses_without_a_dead_channel(tmp_path, monkeypatch):
    file, tone, mute = tmp_path / "a.wav", [900, -900] * 4000, [0] * 8000
    with wave.open(str(file), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        w.writeframes(array("h", tone * 3 + mute + tone * 2 + mute * 4).tobytes())
    monkeypatch.setattr(recording, "convert", shutil.copy)
    assert abs(recording.waveform(file)[2] - .1) < .001  # 1 of 10 s, not the last 4


def test_facts_name_muted_pauses_and_a_short_format():
    rows = dict(recording.facts({}, {"quality": {"noise_floor_dbfs": -87.4, "snr_db": 98.0}, "codec": "pcm_s16le",
                                     "sample_rate": 48000, "channels": 1}))
    assert rows == {"Noise floor": "Pauses are muted", "Format": "48 kHz · 16-bit · Mono"}


def test_script_of_the_episode_without_a_direct_match(tmp_path):
    (tmp_path / "project_index.json").write_text(json.dumps({"documents": [
        {"name": "S02E05 Ferry", "kind": "script"}, {"name": "S02E05 Plan", "kind": "plan"}]}))
    find = lambda archive: recording.episode_script(tmp_path, archive, "S02E05.wav", {})  # noqa: E731
    assert find({"S02E05.wav": {}}) == "S02E05 Ferry"
    assert find({"S02E05 new.wav": {"script": "S02E05 Final"}}) == "S02E05 Final"
    assert recording.latest_season({"S01E09.wav": {}, "S02E05.wav": {}}) == 2


def test_location_needs_evidence(tmp_path):
    def ask(**project):
        (tmp_path / "project_index.json").write_text(json.dumps(project))
        return recording.known_place(tmp_path, "S02E05.wav", {"recorded_at": "2026-11-10T10:00"}, ["Person A"])
    assert ask() == ""
    assert ask(plan=[{"date": "2026-11-10", "location": "Leipzig"}]) == "Leipzig"
    assert ask(plan=[{"date": "2026-11-11", "location": "Leipzig"}]) == ""
    assert ask(plan=[{"date": "2026-11-10", "location": x} for x in ("Leipzig", "Halle")]) == ""
    script = {"name": "S02E05 Ferry", "kind": "script"}
    assert ask(documents=[dict(script, places=["Zuhause"])]) == "Home"
    assert ask(documents=[dict(script, places=["Leipzig"])]) == ""  # where the story is set
    (tmp_path / "voices.json").write_text(json.dumps({"Person A": {"records_at": "home"}}))
    assert ask() == "Home"


def test_location_and_device_lines():
    studio, field = {"source": "studio"}, {"source": "field_recorder"}
    walk = {"places": ["outdoors_nature", "outdoors_urban", "outdoors_nature"]}
    assert recording.location(studio, {"room": {"place": "small_room", "reverb": "dry"}}, "Home") == "Home studio"
    assert recording.location(studio, {}) == ""  # a clean WAV proves no studio
    assert recording.location(field, walk) == "Outdoors: nature & street"
    assert recording.location(field, walk, "Leipzig") == "Leipzig, outdoors: nature & street"
    assert recording.device(studio, {}) == ""
    assert recording.device(dict(field, device="ZOOM F6"), {}) == "ZOOM F6"
    assert recording.device(field, {"device_group": "zoom"}) == "Zoom recorder"
    assert recording.device({"source": "messenger", "source_app": "whatsapp"}, {}) == "WhatsApp"
    assert recording.device({"source": "voice_memo"}, {}) == "Phone"
    assert recording.device({"source": "remote", "source_app": "zoom"}, {}) == "Zoom call"


def test_list_names_sessions_by_script_and_checks_only_what_was_recorded():
    import snapshot
    track = {"session": "s", "recorded_at": "2026-03-05T10:00:00", "duration_s": 60}
    tracks = {"/r/Control#04.wav": track, "/r/Voice#04.wav": dict(track, script="The Harbour.gdoc"),
              "/r/Control#05.wav": dict(track, session="t")}
    reviews = {"S1E2": {"status": "ambiguous"}}
    rows = snapshot.summary("P", tracks, ["SHOW S1E2 Sea.gdoc"], {}, reviews, 0, True)["rows"]
    assert [(r["name"], r["status"], r["count"]) for r in rows[1:]] == [
        ("The Harbour", "2 recordings", 2), ("Control#05", "1 recording", 1)]
    assert rows[0]["status"] == "Documents only"  # nothing recorded yet, so no version to check


def test_plans_name_the_episodes_they_date():
    import snapshot
    project = {"documents": [{"name": "Plan.csv", "kind": "plan"}], "plan": [{"date": "2026-11-10"}]}
    assert snapshot.plan_days(project) == {"Plan.csv": {"2026-11-10"}}
    project["documents"].append({"name": "Other.csv", "kind": "plan"})
    assert snapshot.plan_days(project) == {}  # two plans: the older index does not say which one
    project["plan"][0]["document"] = "Other.csv"
    assert snapshot.plan_days(project) == {"Other.csv": {"2026-11-10"}}


def test_cut_deadline_and_document_links(tmp_path):
    from datetime import date

    import snapshot
    item = "<item><title>S2E{n} X</title><pubDate>{d} 2026 06:00:00 +0000</pubDate></item>"
    items = "".join(item.format(n=n, d=d) for n, d in ((1, "Fri, 06 Nov"), (2, "Fri, 20 Nov"), (3, "Fri, 04 Dec")))
    (tmp_path / "feed.xml").write_text(f"<rss><channel>{items}</channel></rss>")
    assert recording.cut_due(tmp_path, "S2E4", 2, date(2026, 12, 5)) == "2026-12-11"
    assert recording.cut_due(tmp_path, "S2E3", 2, date(2026, 12, 5)) == ""
    (tmp_path / "feed.xml").write_text(f"<rss><channel>{items.replace('S2E1 ', '').replace('S2E2 ', '').replace('S2E3 ', '')}</channel></rss>")
    assert recording.cut_due(tmp_path, "S2E4", 2, date(2026, 12, 5)) == "2026-12-11"  # no season in the feed
    assert recording.cut_due(tmp_path, "S1E4", 2, date(2026, 12, 5)) == ""
    links = snapshot.document_links([("a/Script", "id-0123456789"), ("b/Script", "id-9876543210"), ("Plan", None)])
    assert links == {"a/Script": "id-0123456789", "b/Script": "id-9876543210"}  # two copies: the file name alone is no link


def session(tmp_path, monkeypatch):
    """A field recorder and a camera that starts 2 s later and loses its signal for 4 s."""
    monkeypatch.setattr(recording, "convert", lambda a, b: recording.subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", str(a), "-ac", "1", "-ar", "8000", str(b)], check=True))
    cache, archive = tmp_path / ".cache", {}
    cache.mkdir()
    sync = {"a": {"offset_s": 0.0, "by": "reference"}, "b": {"offset_s": 2.0, "by": "clock"}}
    for key, name, seconds, dead in (("a", "ZOOM0001.wav", 12, ()), ("b", "MVI_0042.wav", 8, range(3, 7))):
        audio, folder = tmp_path / name, tmp_path / key
        folder.mkdir()
        with wave.open(str(audio), "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", "NONE"))
            for s in range(seconds):
                w.writeframes(array("h", [0 if s in dead else 9000, 0 if s in dead else -9000] * 24000).tobytes())
        (folder / "avmapper_report.json").write_text(json.dumps({
            "file": name, "original": str(audio), "recording_id": key, "channels": 1,
            "session": {"id": "s", "files": ["a", "b"], "sync": sync}}))
        archive[str(audio)] = {"episode_dir": str(folder), "session": "s", "duration_s": seconds}
    (cache / "archive_index.json").write_text(json.dumps(archive))
    return cache, list(archive)


def test_sound_sets_the_start_of_the_axis(tmp_path):
    sync = {"a": {"offset_s": 0.0, "by": "reference"}, "b": {"offset_s": -60.0, "by": "sound"}}
    archive = {}
    for key, name in (("a", "ZOOM0001.wav"), ("b", "MVI_0042.mp4")):
        (tmp_path / key).mkdir()
        (tmp_path / key / "avmapper_report.json").write_text(json.dumps(
            {"file": name, "original": name, "recording_id": key, "session": {"id": "s", "sync": sync}}))
        archive[name] = {"episode_dir": str(tmp_path / key), "session": "s"}
    assert [t["offset"] for t in recording.in_sync(archive, "ZOOM0001.wav")] == [0, -60]
    assert [t["offset"] for t in recording.in_sync({"MVI_0042.mp4": archive["MVI_0042.mp4"]}, "MVI_0042.mp4")] == [0]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_session_axis_dropout_and_aaf(tmp_path, monkeypatch):
    aaf2 = pytest.importorskip("aaf2")
    cache, paths = session(tmp_path, monkeypatch)
    info = recording.detail(recording.ident(paths[1]), [str(cache)])
    assert [(t["offset"], t["by"]) for t in info["session"]] == [(0.0, "reference"), (2.0, "clock")]
    assert len(info["silent"]) == 1 and abs(info["silent"][0][0] - 3) < 0.3 and abs(info["silent"][0][1] - 7) < 0.3
    target, before = tmp_path / "Session.aaf", Path(paths[0]).read_bytes()
    assert recording.export_aaf(target, info["id"], cache) == {"saved": 2, "clock": True}
    with aaf2.open(str(target)) as f:
        comp = next(f.content.compositionmobs())
        assert [s.segment.length for s in comp.slots] == [12 * 48000, 10 * 48000]
        slots = [list(s.segment.components) for s in comp.slots]
    assert [[c.length for c in parts] for parts in slots] == [[12 * 48000], [2 * 48000, 8 * 48000]]
    assert Path(paths[0]).read_bytes() == before
    Path(paths[0]).unlink()
    assert "error" in recording.export_aaf(target, info["id"], cache)
