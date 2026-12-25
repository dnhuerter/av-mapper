"""One project folder in the background: start it once, forget it, get a notification and a mail when all of it is transcribed.

python3 background.py <recordings> [documents]   (one folder is enough if both are in it)
python3 background.py --status <recordings> [documents]   how far it is, as JSON for the Mac app
python3 background.py --stop <recordings> [documents]     stop here, a later start goes on from this point

launchd keeps the work going without a window, after sleep and after a restart of the Mac. The originals are read where
they are. Only text, results and small session files are written, never audio. One folder is read at a time.
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

import sources
from problems import notify_macos
from storage import index_lock, read_json

BASE = Path(__file__).resolve().parent
FOLDERS = BASE / ".cache" / "folders"
EDITS = Path.home() / "avmapper"  # session files per project, not in the editing folder of the main show
AGENTS = Path.home() / "Library" / "LaunchAgents"
TRIES = 3  # runs in a row that get no further
PAUSE = 150  # seconds between runs; sources.SETTLE leaves out files that were still being copied


def settings(recordings: Path, documents: Path, cache: Path, edit: Path, name: str) -> dict:
    """Environment for a check_new_recordings.py run on local folders only, with an index of its own."""
    return {"AVMAPPER_LOCAL_ONLY": "1", "AVMAPPER_SOURCES": str(recordings), "AVMAPPER_PROJECT_DIR": str(documents),
            "AVMAPPER_PROJECT_NAME": name, "AVMAPPER_CACHE_DIR": str(cache),
            "AVMAPPER_STATE_FILE": str(cache / "seen_recordings.json"),
            "AVMAPPER_FEEDBACK_STATE_FILE": str(cache / "feedback_state.json"),
            "AVMAPPER_DOWNLOAD_DIR": str(cache / "downloads"), "AVMAPPER_SCHNITT_DIR": str(edit)}


def folder_key(recordings: Path, documents: Path) -> str:
    from check_new_recordings import recording_key
    return recording_key(f"{recordings}\n{documents}")[:12]


def start(recordings: Path, documents: Path) -> None:
    import check_new_recordings as c
    for folder in (recordings, documents):
        if not folder.is_dir() or ";" in str(folder):  # ";" separates folders in AVMAPPER_SOURCES
            sys.exit(f"Not a usable folder: {folder}")
    if any(own.resolve().is_relative_to(recordings) for own in (c.SCHNITT_DIR, EDITS)):
        sys.exit("This folder contains avmapper's own editing folder. Choose the folder with the recordings in it.")
    if not c.WHISPER_VENV_PYTHON.exists():
        sys.exit("Transcription is not set up: .venv-whisper is missing (docs/setup.md, step 1)")
    key = folder_key(recordings, documents)
    label, cache = f"com.avmapper.folder.{key}", FOLDERS / key
    cache.mkdir(parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    plist = AGENTS / f"{label}.plist"
    plist.write_bytes(plistlib.dumps({
        "Label": label, "WorkingDirectory": str(BASE),
        "ProgramArguments": [sys.executable, str(BASE / "background.py"), "--run", str(recordings), str(documents)],
        "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": 60,
        "Nice": 10, "LowPriorityIO": True,  # whatever you do on the Mac goes first
        "StandardOutPath": str(cache / "run.log"), "StandardErrorPath": str(cache / "run.log")}))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootstrap", domain, str(plist)], capture_output=True)  # fails if it is loaded already
    subprocess.run(["launchctl", "kickstart", f"{domain}/{label}"], check=True, capture_output=True)
    print(f"Started. You can close this window, a notification comes when the folder is done. Log: {cache / 'run.log'}")


def stop(recordings: Path, documents: Path) -> None:
    label = f"com.avmapper.folder.{folder_key(recordings, documents)}"
    (AGENTS / f"{label}.plist").unlink(missing_ok=True)
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True)  # fails if it is not loaded


def daily_settings() -> dict:
    """Mail access and the path of ffmpeg, which only the daily job knows. Read there, never copied. Its folders stay out."""
    plist = AGENTS / "com.avmapper.checkrecordings.plist"
    saved = plistlib.loads(plist.read_bytes()).get("EnvironmentVariables", {}) if plist.exists() else {}
    return {k: v for k, v in saved.items() if re.search("MAIL|SMTP|FFMPEG|FFPROBE|^PATH$", k)}


def recordings_in(folder: Path) -> list[dict]:
    from check_new_recordings import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)  # also what is still being copied
    return sources.scan([str(folder)], AUDIO_EXTENSIONS | VIDEO_EXTENSIONS, tomorrow)[0]


def transcribed(cache: Path, items: list[dict]) -> int:
    from check_new_recordings import recording_key
    return sum((cache / "transcripts" / "by-id" / f"{recording_key(i['id'])}.segments.json").exists() for i in items)


def pace(cache: Path, items: list[dict]) -> dict:
    """Seconds of audio transcribed so far and seconds of audio per second of work. The median leaves out sleep and pauses."""
    from check_new_recordings import recording_key
    files = (cache / "transcripts" / "by-id" / f"{recording_key(i['id'])}.segments.json" for i in items)
    read = sorted((f.stat().st_mtime, segments[-1]["end"] if (segments := read_json(f, [], list)) else 0)
                  for f in files if f.exists())
    speeds = [length / (now - before) for (before, _), (now, length) in zip(read, read[1:]) if length and now > before]
    return {"heard": sum(length for _, length in read), **({"speed": median(speeds[-9:])} if speeds else {})}


def status(recordings: Path, documents: Path) -> dict:
    key = folder_key(recordings, documents)
    items = recordings_in(recordings) if recordings.is_dir() else []  # unplugged: total 0
    return {"active": (AGENTS / f"com.avmapper.folder.{key}.plist").exists(), "total": len(items),
            "done": transcribed(FOLDERS / key, items), "cache": str(FOLDERS / key), **pace(FOLDERS / key, items),
            "indexed": (FOLDERS / key / "archive_index.json").exists()}


def run(recordings: Path, documents: Path) -> None:
    """Started by launchd. Runs until every recording is indexed, or TRIES runs in a row got no further."""
    os.environ.update(daily_settings())  # before these imports, which read them
    import check_new_recordings as c
    from report_mail import folder_text
    key = folder_key(recordings, documents)
    cache = FOLDERS / key
    siblings = recordings != documents and recordings.parent == documents.parent
    name = recordings.parent.name if siblings else recordings.name
    edit = EDITS / f"{name} ({key[:6]})"  # two projects may have the same name
    edit.mkdir(parents=True, exist_ok=True)
    # No AAF: it is a second copy of all audio, and the Mac app exports it for a single session when it is needed.
    # No password: the update mail with its questions stays out, Recall could not answer replies for this folder.
    env = {**os.environ, **settings(recordings, documents, cache, edit, name), "AVMAPPER_SHARE_AAF": "0",
           "AVMAPPER_EMAIL_PASSWORD": ""}
    subprocess.Popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())])  # no idle sleep on mains power, normal sleep on battery
    left, tries = None, 0
    while tries < TRIES:
        while not recordings.is_dir():  # the drive is unplugged
            time.sleep(60)
        with index_lock(FOLDERS):
            failed = subprocess.run([sys.executable, str(BASE / "check_new_recordings.py")], cwd=BASE, env=env).returncode
        if not recordings.is_dir():
            continue
        found = recordings_in(recordings)
        seen = read_json(cache / "seen_recordings.json", {}).get("seen_ids", [])
        before, left = left, {item["id"] for item in found}.difference(seen)
        if not left and not failed:
            break
        tries = tries + 1 if left == before else 1
        if tries < TRIES:
            time.sleep(PAUSE)
    title, text = folder_text(name, len(found), transcribed(cache, found), len(left), bool(failed))
    notify_macos(title, text)
    c.send_email(title, text + "\n")
    (AGENTS / f"com.avmapper.folder.{key}.plist").unlink(missing_ok=True)  # done: not again at the next login


if __name__ == "__main__":
    arguments = [a for a in sys.argv[1:] if a not in ("--run", "--status", "--stop")]
    if len(arguments) not in (1, 2):
        sys.exit(__doc__)
    folders = [Path(a).expanduser().resolve() for a in (arguments * 2)[:2]]
    if "--status" in sys.argv:
        print(json.dumps(status(*folders)))
    else:
        (run if "--run" in sys.argv else stop if "--stop" in sys.argv else start)(*folders)
