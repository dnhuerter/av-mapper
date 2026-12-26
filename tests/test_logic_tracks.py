"""Microphones recorded in Logic: the time sits behind the audio, without the pad byte that ffprobe expects."""
import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "macos" / "core"))
import detection  # noqa: E402
import snapshot  # noqa: E402


def logic_wav(path, start, samples=101, pad=b""):
    audio = b"\1\2\3" * samples  # 24 bit mono, odd length
    fmt = struct.pack("<HHIIHH", 1, 1, 48000, 144000, 3, 24)
    info = bytes(256) + b"Logic Pro X".ljust(32, b"\0") + bytes(32) + b"2026-01-16" + start.encode() + bytes(264)
    body = (b"WAVEfmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(audio)) + audio + pad
            + b"bext" + struct.pack("<I", len(info)) + info)
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def test_time_behind_odd_audio_with_and_without_pad(tmp_path):
    for pad in (b"", b"\0"):
        logic_wav(tmp_path / "a.wav", "13:33:10", pad=pad)
        info = {"tags": detection.bext(tmp_path / "a.wav")}
        assert detection.recorded_at("a.wav", info) == ("2026-01-16T13:33:10", "bwf")
        assert info["tags"]["originator"] == "Logic Pro X"
    (tmp_path / "b.wav").write_bytes(b"RIFF")
    assert detection.bext(tmp_path / "b.wav") == {}


def test_opened_folder_bundles_microphones_but_not_takes(tmp_path, monkeypatch):
    for name, start in (("Mic_1#02", "13:33:10"), ("Mic_2#02", "13:33:10"), ("Mic_1#04", "15:51:55"), ("Mic_2#04", "15:51:55"),
                        ("Mic_1#04 copy", "15:51:55"), ("Mic_2#04 Kopie", "15:51:55")):
        logic_wav(tmp_path / f"{name}.wav", start)
    (tmp_path / "Memo.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(snapshot, "duration", lambda p: {"#02": 8279.66, "#04": 6307.72}.get(p.stem[5:8], 6307.72))
    data = snapshot.scan(str(tmp_path), str(tmp_path))
    session = {t["name"][:-4]: t["session"] for t in data["timeline"]}
    assert session["Mic_1#02"] == session["Mic_2#02"] != session["Mic_1#04"] == session["Mic_2#04"] != ""
    assert session["Memo"] == session["Mic_1#04 copy"] == session["Mic_2#04 Kopie"] == ""  # a copy is no microphone
    assert sorted(r["count"] for r in data["rows"]) == [1, 6]  # both takes stay in one entry


def test_file_never_closed_shows_the_length_that_is_there(tmp_path, monkeypatch):
    logic_wav(tmp_path / "a.wav", "13:33:10", samples=48000 * 5)
    answer = {"format": {"duration": "44389.717333"},  # Logic's placeholder until the file is closed
              "streams": [{"codec_type": "audio", "codec_name": "pcm_s24le", "bit_rate": "1152000"}]}
    monkeypatch.setattr(detection.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps(answer)))
    info = detection.probe(tmp_path / "a.wav")
    assert (round(info["duration_s"]), info["unclosed"]) == (5, True)
    answer["format"]["duration"] = "5.0"
    info = detection.probe(tmp_path / "a.wav")
    assert (info["duration_s"], info["unclosed"]) == (5.0, False)
