"""Local copies of Drive files: which one is complete, and which ones nobody needs any more.

downloads/by-id/<key>/   recordings. Once indexed they stay: rough cuts, links and the app play them from here
downloads/project/       plans and scripts of older versions, removed (today: drive_docs.py)
downloads/*.txt ...      script texts, the app compares recordings with them. Never cleaned up here

A Drive folder in the background (background.py) is the exception: it is fetched in batches, and each batch goes again
as soon as it is indexed.
"""
from __future__ import annotations

import os
import re
import shutil
import time
from itertools import groupby
from pathlib import Path

from detection import _track_base
from problems import warn

KEEP_DAYS = 30
TEMPORARY = os.environ.get("AVMAPPER_TEMPORARY_COPIES") == "1"  # set by background.py only
BATCH, RESERVE = 10 * 10**9, 5 * 10**9  # bytes on the Mac at a time, and what always stays free
_KEY = re.compile(r"[0-9a-f]{64}")  # only names avmapper made up itself (recording_key) are ever deleted


def complete(path: Path, item: dict) -> bool:
    """True if an earlier, interrupted run already fetched this file. Drive names the size in bytes."""
    return path.is_file() and str(path.stat().st_size) == item.get("size")


def size(files: list[dict]) -> int:
    return sum(int(f.get("size") or 0) for f in files)


def batch(items: list[dict], attempts: dict, disk: Path) -> list[dict]:
    """What one run fetches: whole folders, since tracks of one take lie together. A folder above BATCH is divided between
    takes. Failed files come last and never hold up the rest. A single file above BATCH goes alone if the disk has room."""
    if not TEMPORARY:
        return items
    room = shutil.disk_usage(disk).free - RESERVE

    def place(f):
        return f["id"] in attempts or "text:" + f["id"] in attempts, f.get("folder", ""), f.get("parent_id", "")

    def take(f):
        return _track_base(f["name"])

    chosen: list[dict] = []
    for _, group in groupby(sorted(items, key=lambda f: (place(f), take(f))), key=place):
        folder = [f for f in group if size([f]) <= room]
        for files in [folder] if size(folder) <= BATCH else [list(g) for _, g in groupby(folder, key=take)]:
            if chosen and size(chosen + files) > min(BATCH, room):
                return chosen
            for f in files:  # only the first take can be too big in itself
                if not chosen or size([*chosen, f]) <= room:
                    chosen.append(f)
    return chosen


def release(folder: Path, keys: set[str], links: Path) -> None:
    """Delete the copies of these recordings, and the links in avmapper's own project folder that pointed to them."""
    for key in keys:
        remove(folder / "by-id" / key)
    for link in [p for p in links.rglob("*") if p.is_symlink() and not p.exists()]:
        link.unlink()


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
