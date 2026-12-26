"""More recording sources besides Google Drive: Dropbox, OneDrive and external drives, read as local folders.

Dropbox and OneDrive sync to a folder on the Mac (e.g. ~/Library/CloudStorage/Dropbox), external drives mount under
/Volumes. avmapper only reads there: originals are never copied, moved or renamed.

Drive memory (.cache/drives.json, local only): which external drive holds which recordings, recognised by its volume
UUID, so the index knows a drive even while it is unplugged, and the update mail says once when it has been away a while.
"""
from __future__ import annotations

import filecmp
import plistlib
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from problems import warn

VOLUMES = Path("/Volumes")
SETTLE = timedelta(minutes=2)  # still syncing or copying if changed more recently: pick it up next run
PACKAGES = {".logicx", ".photoslibrary"}  # folders that look like one file on the Mac
MISSING_AFTER = timedelta(days=1)  # unplugging for a session is normal; a day away is worth a heads-up


def folders(setting: str) -> list[str]:
    """The folders in AVMAPPER_SOURCES. Spaces around a name are dropped, unless the folder really is called that."""
    return [s if Path(s).is_dir() else s.strip() for s in setting.split(";") if s.strip()]


def is_recording(file: dict, extensions: set[str]) -> bool:
    """A Drive file with sound, by its name or by what Drive says it is."""
    return (Path(file.get("name", "")).suffix.lower() in extensions
            or (file.get("mimeType") or "").lower().startswith(("audio/", "video/")))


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
    except subprocess.TimeoutExpired:
        raise  # a stand-in ID would make every recording on this drive look new
    except Exception as exc:  # e.g. a network volume: it has no UUID
        warn(f"no volume UUID for {mount.name}, using its name", exc)
        return f"name:{mount.name}"


def transcribe_first(items: list[dict], tried: set[str], transcripts: Path, key, transcribe) -> None:
    """The words of all local recordings. The same file twice in a project takes them from its copy."""
    saved = {i["path"]: transcripts / f"{key(i['id'])}.segments.json" for i in items if i.get("path")}
    todo = [item for item in items if item.get("path") and item["id"] not in tried]
    for number, item in enumerate(todo, 1):
        path = item["path"]
        print(f"Transcript {number}/{len(todo)}: {path.name}", flush=True)  # background.step() reads these lines
        try:
            twin = None if saved[path].exists() else next(
                (p for p, file in saved.items() if file.exists() and p.stat().st_size == path.stat().st_size
                 and filecmp.cmp(p, path, shallow=False)), None)
            if twin:
                print(f"{path.name}: same file as another recording, transcript taken from there", flush=True)
                shutil.copyfile(saved[twin], saved[path])
        except OSError as exc:  # e.g. unplugged: handled like any other
            warn(f"{path.name} not compared with its copies", exc)
        transcribe(path, key(item["id"]))


def _packed(path: Path) -> bool:
    return any(p.suffix.lower() in PACKAGES for p in path.parents)


def scan(folders: list[str], extensions: set[str], now: datetime | None = None) -> tuple[list[dict], dict]:
    """Audio files in the folders as items shaped like Drive files (id, name, createdTime) plus their local path.
    A folder may be /Volumes itself: then every mounted external drive is read. Returns (items, mounted drives)."""
    now = now or datetime.now(timezone.utc)
    items, drives, sizes = [], {}, {}
    roots = []
    for f in folders:
        p = Path(f).expanduser()
        if p == VOLUMES:  # all external drives; the start disk shows up here only as a link to /
            roots += [v for v in sorted(p.iterdir()) if v.is_dir() and not v.is_symlink()] if p.is_dir() else []
        elif p.is_dir():
            roots.append(p)
        else:
            print(f"Note: source folder not found (unplugged or not synced yet): {p}")
    for root in roots:
        mount = mount_of(root)
        if mount and str(mount) not in drives:
            drives[str(mount)] = {"id": volume_uuid(mount), "name": mount.name, "mount": str(mount)}
        drive = drives.get(str(mount))
        for path in root.rglob("*"):
            if path.suffix.lower() not in extensions or path.name.startswith(".") or not path.is_file():
                continue
            st = path.stat()
            if now - datetime.fromtimestamp(st.st_mtime, timezone.utc) < SETTLE:
                continue
            item = {"id": f"file:{path}", "name": path.name, "path": path,
                    "createdTime": _iso(getattr(st, "st_birthtime", st.st_mtime))}
            if drive:  # on a drive the id survives renaming it, so nothing is analysed twice
                item.update(id=f"vol:{drive['id']}:{path.relative_to(mount)}", drive=drive)
            items.append(item)
            sizes[item["id"]] = st.st_size
    # Logic copies recordings into its project: the same file twice. Audio that lies only in there is kept.
    outside = {(i["name"], sizes[i["id"]]) for i in items if not _packed(i["path"])}
    items = [i for i in items if not _packed(i["path"]) or (i["name"], sizes[i["id"]]) not in outside]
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
