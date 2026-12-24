"""Start time of every word in a transcript, so a click on a word jumps exactly there.

A saved segment carries "words": one start in seconds per word of its text, [] if Whisper's words did not fit the text.
Segments from before this module have no "words" key. The Mac app estimates the place in both cases.

python3 word_times.py    transcribes older recordings again, once each. Can be stopped and started again at any time.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import workers
from problems import warn
from storage import atomic_text, index_lock, read_json


def starts(text: str, pieces: list) -> list[float]:
    """Whisper times pieces such as " E" and "-Mail". A word starts with the first piece after a space."""
    out, gap = [], True
    for start, piece in pieces:
        for char in piece:
            if char.isspace():
                gap = True
            elif gap:
                out.append(float(start))
                gap = False
    return out if len(out) == len(text.split()) else []


def attach(segments: list[dict]) -> list[dict]:
    """Replace Whisper's raw pieces [[start, piece], ...] of every segment with one start per word."""
    for s in segments:
        # Whisper may place the first word just before its segment, the click would then land in the passage before.
        s["words"] = [max(t, s.get("start", 0.0)) for t in starts(s.get("text", ""), s.get("words") or [])]
    return segments


def update_old(cache: Path, key_of, transcribe) -> dict:
    """Transcribe indexed recordings without word times again. transcribe(path, key) saves the segments and returns them,
    None if it failed. Returns how many are done, out of reach (drive or download gone) and failed."""
    count = {"done": 0, "unreachable": 0, "failed": 0}
    index = cache / "archive_index.json"
    for path, track in read_json(index, {}).items():
        if not track.get("transcript"):
            continue
        key = track.get("recording_id") or key_of(f"file:{path}")
        try:
            segments = read_json(cache / "transcripts" / "by-id" / f"{key}.segments.json", [], list)
        except (OSError, ValueError) as exc:
            warn(f"transcribing {Path(path).name} again", exc)
            segments = []
        if not any("words" in s for s in segments):
            if not Path(path).is_file():
                count["unreachable"] += 1
                continue
            print(f"Transcribing {Path(path).name}", flush=True)
            segments = transcribe(Path(path), key)
            if not segments:
                warn(f"{Path(path).name} gave no new text, the old transcript stays")
                count["failed"] += 1
                continue
            count["done"] += 1
        # The app only shows segments that match the index. Compared on every run, in case the last one stopped in between.
        text = " ".join(s.get("text", "") for s in segments)
        if text != track["transcript"]:
            with index_lock(cache):  # only for the moment of writing, the nightly run must not wait for hours
                archive = read_json(index, {})
                if path in archive:
                    archive[path]["transcript"] = text
                    atomic_text(index, json.dumps(archive, ensure_ascii=False, indent=2))
    return count


def main() -> None:
    import check_new_recordings as c
    if not c.WHISPER_VENV_PYTHON.exists():
        sys.exit(".venv-whisper missing (docs/setup.md, step 1)")
    try:
        count = update_old(c.CACHE_DIR, c.recording_key, lambda path, key: c.transcribe_with_segments(path, key, redo=True))
    finally:
        workers.stop_all()
    print("Word times: {done} transcribed again, {unreachable} not reachable, {failed} failed.".format(**count))


if __name__ == "__main__":
    main()
