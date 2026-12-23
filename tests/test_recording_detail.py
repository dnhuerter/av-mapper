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
