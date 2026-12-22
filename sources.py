"""More recording sources besides Google Drive: Dropbox, OneDrive and external drives, read as local folders.

Dropbox and OneDrive sync to a folder on the Mac (e.g. ~/Library/CloudStorage/Dropbox), external drives mount under
/Volumes. avmapper only reads there: originals are never copied, moved or renamed.

Drive memory (.cache/drives.json, local only): which external drive holds which recordings, recognised by its volume
UUID, so the index knows a drive even while it is unplugged, and the update mail says once when it has been away a while.
"""
from __future__ import annotations

import plistlib
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

VOLUMES = Path("/Volumes")
SETTLE = timedelta(minutes=2)  # still syncing or copying if changed more recently: pick it up next run
MISSING_AFTER = timedelta(days=1)  # unplugging for a session is normal; a day away is worth a heads-up


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def mount_of(path: Path) -> Path | None:
    """/Volumes/<name> for a file on an external drive, else None."""
    rel = Path(path).relative_to(VOLUMES).parts if Path(path).is_relative_to(VOLUMES) else ()
    return VOLUMES / rel[0] if rel else None


def volume_uuid(mount: Path) -> str:
    """Volume UUID (stays the same when the drive is renamed or mounted elsewhere); the name if macOS gives none."""
    try:
        info = plistlib.loads(subprocess.run(["diskutil", "info", "-plist", str(mount)],
                                             capture_output=True, timeout=20).stdout)
        return info.get("VolumeUUID") or f"name:{mount.name}"
    except Exception:
        return f"name:{mount.name}"


class OutputConflict(ValueError):
    """A configured write would touch the read-only input."""


def check_outputs(inputs, *outputs: Path, destructive: bool = False) -> None:
    """Reject overlaps before creating directories or staging any files."""
    roots = [Path(p).expanduser().resolve() for p in inputs if p]
    for output in outputs:
        path = output.expanduser().resolve()
        for root in roots:
            if path.is_relative_to(root) or (destructive and root.is_relative_to(path)):
                raise OutputConflict("Output overlaps a read-only source. Choose a separate cache and edit folder.")


def availability(path: Path, drive_id: str | None = None) -> str:
    mount = mount_of(path)
    if mount and (not mount.is_dir() or (drive_id and volume_uuid(mount) != drive_id)):
        return "offline"
    try:
        path.stat()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unavailable"
    return "available"


def file_version(st) -> dict:
    # Nanosecond timestamps avoid treating quick same-size edits as unchanged.
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "inode": st.st_ino}


def version(item: dict) -> dict:
    if item.get("local_version"):
        return item["local_version"]
    revision = {k: item[k] for k in ("modifiedTime", "size", "md5Checksum") if item.get(k) is not None}
    if item.get("mirror_version"):
        revision["mirror"] = item["mirror_version"]
    return revision


def scan(folders: list[str], extensions: set[str], now: datetime | None = None) -> tuple[list[dict], dict]:
    """Audio files in the folders as items shaped like Drive files (id, name, createdTime) plus their local path.
    A folder may be /Volumes itself: then every mounted external drive is read. Returns (items, mounted drives)."""
    now = now or datetime.now(timezone.utc)
    items, drives = [], {}
    roots = []
    for f in folders:
        p = Path(f).expanduser()
        if p == VOLUMES:  # all external drives; the start disk shows up here only as a link to /
            roots += [v for v in sorted(p.iterdir()) if v.is_dir() and not v.is_symlink()] if p.is_dir() else []
        elif p.is_dir():
            roots.append(p)
        else:
            mount = mount_of(p)
            if mount and not mount.is_dir():
                print(f"Note: drive not connected: {mount.name}")
            else:
                if mount:
                    drives[str(mount)] = {"id": volume_uuid(mount), "name": mount.name, "mount": str(mount)}
                print(f"Note: source folder missing or inaccessible: {p}")
    for root in roots:
        mount = mount_of(root)
        if mount and str(mount) not in drives:
            drives[str(mount)] = {"id": volume_uuid(mount), "name": mount.name, "mount": str(mount)}
        drive = drives.get(str(mount))
        for path in root.rglob("*"):
            if path.suffix.lower() not in extensions or path.name.startswith(".") or not path.is_file():
                continue
            try:
                st = path.stat()
            except OSError:
                print(f"Note: source unavailable during scan ({availability(path)}).")
                continue
            if now - datetime.fromtimestamp(st.st_mtime, timezone.utc) < SETTLE:
                continue
            item = {"local_version": file_version(st), "id": f"file:{path}", "name": path.name, "path": path,
                    "createdTime": _iso(getattr(st, "st_birthtime", st.st_mtime))}
            if drive:  # on a drive the id survives renaming it, so nothing is analysed twice
                item.update(id=f"vol:{drive['id']}:{path.relative_to(mount)}", drive=drive)
            items.append(item)
    return items, {d["id"]: d for d in drives.values()}


def update_memory(memory: dict, mounted: dict, archive: dict, now: datetime | None = None) -> list[dict]:
    """Remember mounted drives and how many indexed recordings each holds. Returns drives that have been unplugged
    longer than MISSING_AFTER and were not reported yet (reported once per absence)."""
    now = now or datetime.now(timezone.utc)
    for uid, d in mounted.items():
        memory[uid] = {**d, "last_seen": now.isoformat(), "alerted": False}
    out = []
    for uid, d in memory.items():
        d["recordings"] = sum(a.get("drive_id") == uid for a in archive.values())
        if uid not in mounted and not d.get("alerted") and d.get("recordings") \
                and now - datetime.fromisoformat(d["last_seen"]) >= MISSING_AFTER:
            d["alerted"] = True
            out.append(d)
    return out
