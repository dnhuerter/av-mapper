"""Model processes that stay up for a whole run, so each model loads once and not once per recording.

The run calls ask(python, "analyse_audio.py", "take.wav", ffmpeg). The first call starts that file in its own venv,
later calls reuse the process: one JSON line per question, one per answer. A process that crashes or hangs costs only
the recording it was reading, the next question starts a new one.

By hand: echo '["take.wav", "ffmpeg"]' | .venv-analysis/bin/python -I workers.py analyse_audio.py
Standard library only, because the second half of this file runs inside the model venvs.
"""
from __future__ import annotations

import importlib.util
import json
import os
import select
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

_running: dict[tuple[str, str], tuple[subprocess.Popen, tempfile.TemporaryDirectory]] = {}


def ask(python: Path, script: str, *args: str, timeout: float | None = None, env: dict | None = None):
    """What answer(*args) in that file returns. Raises RuntimeError if it failed there, OSError if the process died or hung."""
    key = (str(python), script)
    if key not in _running:
        _running[key] = _start(python, script, env)
    process, folder = _running[key]
    try:
        process.stdin.write(json.dumps(args) + "\n")
        process.stdin.flush()
        if not select.select([process.stdout], [], [], timeout)[0]:
            raise TimeoutError(f"{script} gave no answer within {timeout} s")
        line = process.stdout.readline()
        if not line:
            raise OSError(f"{script} stopped")
        reply = json.loads(line)
    except BaseException as exc:  # also Ctrl-C: a late answer must never count for the next question
        log = Path(folder.name, "log").read_text(encoding="utf-8", errors="replace")
        _stop(key)
        if isinstance(exc, OSError):
            raise type(exc)(f"{exc}: {log[-300:]}") from exc
        raise
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply["result"]


def stop_all() -> None:
    for key in list(_running):
        _stop(key)


def _start(python: Path, script: str, env: dict | None):
    # Its temporary files live in one folder that goes with it, also after a crash in the middle of a long recording.
    folder = tempfile.TemporaryDirectory(prefix="avmapper-")
    try:
        with Path(folder.name, "log").open("w") as log:
            process = subprocess.Popen([str(python), "-I", str(Path(__file__).resolve()), script], text=True, encoding="utf-8",
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                       env={**(env or os.environ), "TMPDIR": folder.name})
    except OSError:
        folder.cleanup()
        raise
    return process, folder


def _stop(key: tuple[str, str]) -> None:
    process, folder = _running.pop(key)
    process.kill()  # it keeps nothing of its own: results are saved by the run
    process.wait()
    process.stdout.close()
    try:
        process.stdin.close()
    except BrokenPipeError:  # the unread question of a process that is gone
        pass
    folder.cleanup()


def _serve(script: str) -> None:
    """Inside the model process: load the file next to this one and answer until the run closes the pipe."""
    questions, answers = os.fdopen(os.dup(0), encoding="utf-8"), os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)  # ffmpeg would read the questions
    os.dup2(2, 1)  # libraries print their progress, stdout is for answers
    path = Path(__file__).resolve().parent / script
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for line in questions:
        try:
            reply = {"result": module.answer(*json.loads(line))}
        except Exception as exc:
            traceback.print_exc()
            detail = getattr(exc, "stderr", None) or b""  # what ffmpeg said
            reply = {"error": f"{exc!r} {detail.decode('utf-8', 'replace')}".strip()}
        answers.write(json.dumps(reply, ensure_ascii=False) + "\n")
        answers.flush()


if __name__ == "__main__":
    _serve(sys.argv[1])
