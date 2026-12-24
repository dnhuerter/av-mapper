"""Word times: from Whisper's pieces to the saved transcript, and older recordings transcribed again."""
import copy
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "macos" / "core")]
import pytest  # noqa: E402
import check_new_recordings as c  # noqa: E402
import recording  # noqa: E402
import word_times  # noqa: E402


def test_one_start_per_word_of_the_text():
    pieces = [[1.0, " Die"], [1.4, " E"], [1.5, "-Mail"], [2.0, " kam"], [2.3, " –"], [2.4, " an."]]
    assert word_times.starts("Die E-Mail kam – an.", pieces) == [1.0, 1.4, 2.0, 2.3, 2.4]
    assert word_times.starts("Something else", pieces) == []  # never a wrong word: the app estimates instead
    segments = word_times.attach([{"start": 5.0, "text": "So it", "words": [[4.7, " So"], [5.2, " it"]]}, {"text": "No times"}])
    assert [s["words"] for s in segments] == [[5.0, 5.2], []]


@pytest.fixture
def project(tmp_path, monkeypatch):
    """Two indexed recordings without word times: one with an ID, one from before there were IDs."""
    cache, texts = tmp_path / ".cache", {"new.wav": "Old text.", "legacy.wav": "Older text."}
    by_id = cache / "transcripts" / "by-id"
    by_id.mkdir(parents=True)
    for name in texts:
        (tmp_path / name).write_bytes(b"x")
    old = lambda t: json.dumps([{"start": 0.0, "end": 2.0, "text": t}])  # noqa: E731
    (by_id / "abc.segments.json").write_text(old("Old text."))
    (cache / "transcripts" / "legacy.segments.json").write_text(old("Older text."))
    archive = {str(tmp_path / n): {"transcript": t, "display_name": n} for n, t in texts.items()}
    archive[str(tmp_path / "new.wav")]["recording_id"] = "abc"
    (cache / "archive_index.json").write_text(json.dumps(archive))
    monkeypatch.setattr(c, "CACHE_DIR", cache)
    monkeypatch.setattr(c, "WHISPER_VENV_PYTHON", Path(sys.executable))
    return cache


def run(cache):
    return word_times.update_old(cache, c.recording_key, lambda p, k: c.transcribe_with_segments(p, k, redo=True))


def whisper(*segments):
    return patch.object(c.workers, "ask", side_effect=lambda *args, **options: copy.deepcopy(list(segments)))


SAID = {"start": 0.5, "end": 2.0, "text": "New text.", "words": [[0.5, " New"], [1.25, " text."]]}


def shown(cache):
    archive = json.loads((cache / "archive_index.json").read_text())
    return [recording.detail(recording.ident(p), [str(cache)])["segments"] for p in archive]


def test_old_recordings_keep_working_and_get_word_times_once(project):
    assert [s[0][4] for s in shown(project)] == [[], []]
    with whisper(SAID) as called:
        assert run(project) == {"done": 2, "unreachable": 0, "failed": 0}
        assert run(project)["done"] == 0
    assert called.call_count == 2
    assert shown(project) == [[[0.5, 2.0, "New text.", None, [0.5, 1.25]]]] * 2


def test_a_stop_before_the_index_was_written_is_repaired(project):
    with whisper(SAID), patch.object(word_times, "atomic_text", side_effect=KeyboardInterrupt), pytest.raises(KeyboardInterrupt):
        run(project)
    assert shown(project)[0] == []
    with whisper(SAID):
        assert run(project)["done"] == 1
    assert shown(project)[0][0][4] == [0.5, 1.25]


def test_without_new_text_or_original_the_old_transcript_stays(project, capsys):
    before = shown(project)
    Path(next(iter(json.loads((project / "archive_index.json").read_text())))).unlink()
    with whisper():
        assert run(project) == {"done": 0, "unreachable": 1, "failed": 1}
    assert shown(project) == before and "the old transcript stays" in capsys.readouterr().err
