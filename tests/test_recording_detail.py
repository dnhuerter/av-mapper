import json
import shutil
import sys
import wave
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "macos" / "core"))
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
    assert len(info["peaks"]) == recording.BINS and info["peaks"][0] == 0 and info["peaks"][-1] == 1
    assert [s[3] for s in info["segments"]] == [True, False, None]
    assert info["match"] == 0.71 and info["voices"] == ["Person A"]
    assert info["assignment"] == "Matched by episode code S2E1."
    assert ["Quality", "4/5"] in info["facts"][0][1]

    # A transcript that is only named alike belongs to another recording.
    index.write_text(json.dumps({str(audio): {**track, "transcript": "Something else."}}))
    assert recording.detail(key, [str(cache)])["segments"] == []

    audio.unlink()  # unplugged drive: everything but the waveform still shows
    gone = recording.detail(key, [str(cache)])
    assert "path" not in gone and gone["peaks"] == [] and "not connected" in gone["error"] and gone["facts"]


def test_purpose_only_claims_what_is_known():
    studio = {"source": "studio"}
    say = lambda name, track, voices, s=1800: recording.purpose(name, track, voices, s)  # noqa: E731
    assert say("Show_S02E05.wav", studio, ["Person A"]) == "Host recording by Person A for episode 5."
    assert say("Show_S02E05_Teil2.wav", studio, ["Person A"]) == "Host recording by Person A for episode 5, part 2."
    assert say("Show_S2E3_Korrekturen.wav", studio, ["Person A"], 13) == "Short correction by Person A for episode 3."
    assert say("Show_S2E3_Korrektur.wav", studio, ["Person A"]) == "Corrected host recording by Person A for episode 3."
    assert say("Talk.wav", {"kind": "interview"}, ["Person A", "Person B"]) == \
        "Interview with Person A and Person B. Not assigned to an episode yet."
    assert say("Track 1.wav", studio, []) == "Studio recording. Not assigned to an episode yet."


def test_complete_needs_the_middle_of_the_script_too():
    import editorial
    body = [" ".join(f"{part}{i}" for i in range(20)) for part in ("start", "middle", "end")]
    full, gap = [" ".join(body)], [body[0] + " " + body[2]]
    assert recording.completeness(editorial.read_share(body, full), 0) == "Complete script of the episode read."
    assert recording.completeness(editorial.read_share(body, gap), 0) == "Covers about 67% of the script."
    assert recording.completeness(editorial.read_share(body, ["something else"]), 60) == ""


def test_script_status_from_the_review(tmp_path):
    take = {"Show_S02E05.wav": {"transcript": "x", "source": "studio"}}
    status = lambda: recording.script_status(tmp_path, "Show_S02E05.wav", take["Show_S02E05.wav"], "")  # noqa: E731
    review = {"status": "matched", "remaining": 0}
    (tmp_path / "archive_index.json").write_text(json.dumps(take))
    (tmp_path / "script_review.json").write_text(json.dumps({"S2E5": review}))
    assert status() == "Script read through to the end."
    (tmp_path / "script_review.json").write_text(json.dumps({"S2E5": {**review, "read": 0.95}}))
    assert status() == "Complete script of the episode read."
    # Several takes: the review cannot say what this one holds.
    (tmp_path / "archive_index.json").write_text(json.dumps({**take, "Show_S02E05_2.wav": {}}))
    assert status() == ""


def test_cut_deadline_and_document_links(tmp_path):
    from datetime import date

    import snapshot
    item = "<item><title>S2E{n} X</title><pubDate>{d} 2026 06:00:00 +0000</pubDate></item>"
    items = "".join(item.format(n=n, d=d) for n, d in ((1, "Fri, 06 Nov"), (2, "Fri, 20 Nov"), (3, "Fri, 04 Dec")))
    (tmp_path / "feed.xml").write_text(f"<rss><channel>{items}</channel></rss>")
    assert recording.cut_due(tmp_path, "S2E4", date(2026, 12, 5)) == "2026-12-11"
    assert recording.cut_due(tmp_path, "S2E3", date(2026, 12, 5)) == ""
    links = snapshot.document_links([("a/Script", "id-0123456789"), ("b/Script", "id-9876543210"), ("Plan", None)])
    assert links == {"a/Script": "id-0123456789", "b/Script": "id-9876543210"}  # two copies: the file name alone is no link
