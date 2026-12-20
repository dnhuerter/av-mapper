"""Publish local state in one rename so readers never see a partially written file."""
from __future__ import annotations

import os
import tempfile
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
