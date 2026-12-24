"""Local copies of Drive files: which one is complete, and which ones nobody needs any more.

downloads/by-id/<key>/   recordings. Once indexed they stay: rough cuts, links and the app play them from here
downloads/project/       plans and scripts, fetched again on every run
downloads/*.txt ...      script texts, the app compares recordings with them. Never cleaned up here
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from problems import warn

KEEP_DAYS = 30
_KEY = re.compile(r"[0-9a-f]{64}")  # only names avmapper made up itself (recording_key) are ever deleted


def complete(path: Path, item: dict) -> bool:
    """True if an earlier, interrupted run already fetched this file. Drive names the size in bytes."""
    return path.is_file() and str(path.stat().st_size) == item.get("size")


def clean(folder: Path, needed: set[str], links: Path) -> None:
    """Remove project documents that have been read, and recordings that are neither on Drive nor indexed (needed: their
    keys), that no rough cut links to and that were fetched more than KEEP_DAYS ago."""
    for file in (folder / "project").glob("*"):
        if _KEY.fullmatch(file.stem) and file.is_file():
            remove(file)
    linked = {link.resolve().parent.name for link in links.glob("*/*") if link.is_symlink()}
    for entry in (folder / "by-id").glob("*"):
        if (_KEY.fullmatch(entry.name) and entry.name not in needed | linked
                and entry.stat().st_mtime < time.time() - KEEP_DAYS * 86400
                and remove(entry)):
            print(f"Removed an old download that is neither on Drive nor indexed: {entry.name[:12]}")


def remove(path: Path) -> bool:
    """True if it was there and is gone now."""
    if not path.exists():
        return False
    try:
        shutil.rmtree(path) if path.is_dir() else path.unlink()
        return True
    except OSError as exc:
        warn(f"could not remove {path}", exc)
        return False
