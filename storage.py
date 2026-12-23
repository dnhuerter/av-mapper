"""Publish local state in one rename so readers never see a partially written file."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Same directory keeps the rename on one filesystem, including external drives.
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".avmapper-", delete=False,
                                      mode="w", encoding="utf-8")
    pending = Path(tmp.name)
    try:
        with tmp:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def read_json(path: Path, default, kinds: type | tuple = dict):
    """Saved state, or default if there is none yet. A damaged file raises and names itself: it must never count as empty."""
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path} is damaged: {exc}") from exc
    if not isinstance(data, kinds):
        raise ValueError(f"{path} is damaged: unexpected content")
    return data


@contextmanager
def index_lock(cache: Path, wait: bool = True):
    """One writer at a time for the archive index, voices and questions of a project. Yields False if someone else has it."""
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "index.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
        else:
            yield True
