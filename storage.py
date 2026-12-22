"""Publish local state in one rename so readers never see a partially written file."""
from __future__ import annotations

from contextlib import contextmanager
import os
import tempfile
from pathlib import Path


@contextmanager
def staged_path(path: Path):
    """Same filesystem, unique temporary file, removal on failed export."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".avmapper-", delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        yield pending
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def atomic_text(path: Path, text: str) -> None:
    with staged_path(path) as pending, pending.open("w", encoding="utf-8") as tmp:
        tmp.write(text)
        tmp.flush()
        os.fsync(tmp.fileno())
