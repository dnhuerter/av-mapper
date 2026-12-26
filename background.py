"""One project folder in the background: start it once, forget it, get a notification and a mail when all of it is transcribed.

python3 background.py <recordings> [documents]   (one folder is enough if both are in it)
python3 background.py drive:<folder id>          a Google Drive folder with everything in it
python3 background.py <recordings> drive:<folder id>       recordings on the Mac, documents on Drive
python3 background.py --status <recordings> [documents]   how far it is, as JSON for the Mac app
python3 background.py --stop <recordings> [documents]     stop here, a later start goes on from this point
python3 background.py --watch    start every finished folder that has new recordings (runs by itself every hour)

launchd keeps the work going without a window, after sleep and after a restart of the Mac. The originals are read where
they are. Only text, results and small session files are written, never audio. One folder is read at a time.
Recordings from Drive are fetched in batches and deleted from the Mac once they are indexed (local_copies.py).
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

import local_copies
import sources
from problems import notify_macos, warn
from storage import atomic_text, index_lock, read_json

BASE = Path(__file__).resolve().parent
FOLDERS = BASE / ".cache" / "folders"
EDITS = Path.home() / "avmapper"  # session files per project, not in the editing folder of the main show
AGENTS = Path.home() / "Library" / "LaunchAgents"
TRIES = 3  # runs in a row that get no further
PAUSE = 150  # seconds between runs; sources.SETTLE leaves out files that were still being copied


def settings(recordings: Path, documents: Path, cache: Path, edit: Path, name: str) -> dict:
    """Environment for a check_new_recordings.py run on local folders only, with an index of its own.
    Documents may be on Drive. Then the ones next to the recordings count as well."""
    drive = drive_id(documents)
    return {"AVMAPPER_LOCAL_ONLY": "1", "AVMAPPER_SOURCES": str(recordings), "AVMAPPER_DRIVE_DOCUMENTS": drive,
            "AVMAPPER_PROJECT_DIR": str(recordings if drive else documents),
            "AVMAPPER_PROJECT_NAME": name, "AVMAPPER_CACHE_DIR": str(cache),
            "AVMAPPER_STATE_FILE": str(cache / "seen_recordings.json"),
            "AVMAPPER_FEEDBACK_STATE_FILE": str(cache / "feedback_state.json"),
            "AVMAPPER_DOWNLOAD_DIR": str(cache / "downloads"), "AVMAPPER_SCHNITT_DIR": str(edit)}


def drive_id(folder: Path) -> str:
    """The Drive folder ID, empty for a local folder."""
    return str(folder)[6:] if str(folder).startswith("drive:") else ""


def drive_settings(folder_id: str) -> dict:
    """On top of settings(): the whole Drive folder is the project, read with the archive's own Drive access."""
    return {"AVMAPPER_LOCAL_ONLY": "", "AVMAPPER_SOURCES": "", "AVMAPPER_PROJECT_DIR": "",
            "AVMAPPER_SHARED_FOLDER_ID": folder_id, "AVMAPPER_TEMPORARY_COPIES": "1"}


def drive_name(folder_id: str) -> str:
    """Asked once at the start, so that a folder without access is reported right away."""
    import check_new_recordings as c
    import shares
    try:
        folder = c.get_drive_service().files().get(fileId=folder_id, fields="name", supportsAllDrives=True).execute(
            num_retries=c.RETRIES)
    except Exception as exc:
        warn("Drive folder not opened", exc)
        account = read_json(c.KEY_FILE, {}).get("client_email") or "takemap's Drive account"
        sys.exit(f"takemap cannot open this Drive folder. Share it with {account} as a viewer, or check your connection.")
    return shares.plain_name(folder["name"])


def drive_recordings(folder_id: str, listing: Path) -> list[dict] | None:
    """Everything with sound in the Drive folder, also saved for status(). None while Drive cannot be reached."""
    import check_new_recordings as c
    from google.auth.exceptions import GoogleAuthError, TransportError
    saved = read_json(listing, {})
    try:
        files = c.walk(c.get_drive_service(), folder_id)
    except (c.HttpError, c.HttpLib2Error, OSError, GoogleAuthError) as exc:
        warn("Drive folder not read", exc)
        refused = (exc.resp.status < 500 and exc.resp.status != 429 if isinstance(exc, c.HttpError)
                   else isinstance(exc, GoogleAuthError) and not isinstance(exc, TransportError))
        return saved.get("recordings", []) if refused else None  # refused: the run fails too and says what is still open
    found = [{"id": f["id"]} for f in files if sources.is_recording(f, c.AUDIO_EXTENSIONS | c.VIDEO_EXTENSIONS)]
    atomic_text(listing, json.dumps({**saved, "recordings": found}))
    return found


def folder_key(recordings: Path, documents: Path) -> str:
    from check_new_recordings import recording_key
    return recording_key(f"{recordings}\n{documents}")[:12]


def launch(label: str, arguments: list[str], log: Path, **when) -> None:
    AGENTS.mkdir(parents=True, exist_ok=True)
    plist = AGENTS / f"{label}.plist"
    plist.write_bytes(plistlib.dumps({
        "Label": label, "WorkingDirectory": str(BASE),
        "ProgramArguments": [sys.executable, str(BASE / "background.py"), *arguments],
        "RunAtLoad": True, "Nice": 10, "LowPriorityIO": True,  # whatever you do on the Mac goes first
        "StandardOutPath": str(log), "StandardErrorPath": str(log), **when}))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], capture_output=True)  # fails if it is loaded already


def watch() -> None:
    """New recordings in a finished folder start its work again. Only ones it has not tried yet, so nothing is announced twice."""
    for saved in FOLDERS.glob("*/finished.json"):
        folder = read_json(saved, {})
        recordings, documents = Path(folder["recordings"]), Path(folder["documents"])
        if (AGENTS / f"com.avmapper.folder.{saved.parent.name}.plist").exists():
            continue
        found = recordings_in(recordings, saved.parent) or []  # unplugged or offline: next time
        if {item["id"] for item in found}.difference(folder["known"]):
            try:
                start(recordings, documents)
            except (SystemExit, OSError, subprocess.CalledProcessError) as exc:  # the other folders still get their turn
                warn(f"{saved.parent.name} not started, tried again in an hour", exc)


def start(recordings: Path, documents: Path) -> None:
    import check_new_recordings as c
    drive = drive_id(documents)
    for folder in {recordings, documents} - ({documents} if drive else set()):
        if not folder.is_dir() or ";" in str(folder):  # ";" separates folders in AVMAPPER_SOURCES
            sys.exit(f"Not a usable folder: {folder}")
    if not drive_id(recordings) and any(own.resolve().is_relative_to(recordings) for own in (c.SCHNITT_DIR, EDITS)):
        sys.exit("This folder contains takemap's own editing folder. Choose the folder with the recordings in it.")
    if not c.WHISPER_VENV_PYTHON.exists():
        sys.exit("Transcription is not set up: .venv-whisper is missing (docs/setup.md, step 1)")
    key = folder_key(recordings, documents)
    label, cache = f"com.avmapper.folder.{key}", FOLDERS / key
    cache.mkdir(parents=True, exist_ok=True)
    if drive:
        listing = cache / "drive_folder.json"
        atomic_text(listing, json.dumps({**read_json(listing, {}), "name": drive_name(drive)}))
        if recordings == documents:
            drive_recordings(drive, listing)  # the app shows the number right away
    launch(label, ["--run", str(recordings), str(documents)], cache / "run.log",
           KeepAlive={"SuccessfulExit": False}, ThrottleInterval=60)
    subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{label}"], check=True, capture_output=True)
    print(f"Started. You can close this window, a notification comes when the folder is done. Log: {cache / 'run.log'}")


def stop(recordings: Path, documents: Path) -> None:
    key = folder_key(recordings, documents)
    label = f"com.avmapper.folder.{key}"
    (AGENTS / f"{label}.plist").unlink(missing_ok=True)
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True)  # fails if it is not loaded
    local_copies.remove(FOLDERS / key / "downloads" / "by-id")


def daily_settings() -> dict:
    """Mail access and the path of ffmpeg, which only the daily job knows. Read there, never copied. Its folders stay out."""
    plist = AGENTS / "com.avmapper.checkrecordings.plist"
    saved = plistlib.loads(plist.read_bytes()).get("EnvironmentVariables", {}) if plist.exists() else {}
    return {k: v for k, v in saved.items() if re.search("MAIL|SMTP|FFMPEG|FFPROBE|^PATH$", k)}


def recordings_in(folder: Path, cache: Path) -> list[dict] | None:
    """None while the drive is unplugged or Google Drive cannot be reached."""
    if drive_id(folder):
        return drive_recordings(drive_id(folder), cache / "drive_folder.json")
    if not folder.is_dir():
        return None
    from check_new_recordings import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)  # also what is still being copied
    return sources.scan([str(folder)], AUDIO_EXTENSIONS | VIDEO_EXTENSIONS, tomorrow)[0]


def transcribed(cache: Path, items: list[dict]) -> int:
    from check_new_recordings import recording_key
    return sum((cache / "transcripts" / "by-id" / f"{recording_key(i['id'])}.segments.json").exists() for i in items)


def pace(cache: Path, items: list[dict]) -> dict:
    """Seconds of audio transcribed so far, seconds of audio per second of work and seconds since the last recording was done
    or the work was started. The median leaves out sleep and pauses."""
    from check_new_recordings import recording_key
    files = (cache / "transcripts" / "by-id" / f"{recording_key(i['id'])}.segments.json" for i in items)
    read = sorted((f.stat().st_mtime, segments[-1]["end"] if (segments := read_json(f, [], list)) else 0)
                  for f in files if f.exists())
    plist = AGENTS / f"com.avmapper.folder.{cache.name}.plist"
    steps = [when for when, _ in read[-1:]] + ([plist.stat().st_mtime] if plist.exists() else [])
    return {"since": max(0, time.time() - max(steps)) if steps else 0, **tempo(read)}


def tempo(read: list[tuple[float, float]]) -> dict:
    """From when each recording was finished and how long it is."""
    speeds = [length / (now - before) for (before, _), (now, length) in zip(read, read[1:]) if length and now > before]
    return {"heard": sum(length for _, length in read), **({"speed": median(speeds[-9:])} if speeds else {})}


STEP = re.compile(r"^(Transcript|Document|Recording|Sorting) (\d+)(?:/(\d+))?", re.M)


def step(cache: Path, items: list[dict]) -> dict:
    """What the run does after the transcripts, by the last such line in its log. Empty while it transcribes."""
    from check_new_recordings import recording_key
    log = cache / "run.log"
    if not log.exists():
        return {}
    with log.open("rb") as f:
        f.seek(max(0, log.stat().st_size - 100_000))
        lines = STEP.findall(f.read().decode("utf-8", errors="replace"))
    name, number, of = lines[-1] if lines else ("Transcript", 0, 0)
    if name == "Transcript":
        return {}
    if name == "Sorting":
        return {"name": "sorting", "total": int(number)}
    now = {"done": int(number) - 1, "total": int(of)}
    if name == "Document":
        return {"name": "documents", **now}
    keys = [recording_key(i["id"]) for i in items]
    lengths = {k: s[-1]["end"] for k in keys if (s := read_json(cache / "transcripts" / "by-id" / f"{k}.segments.json", [], list))}
    saved = {k: f.stat().st_mtime for k in keys if (f := cache / "pending_analysis" / f"{k}.json").exists()}
    # Time left only for sound that is new. A run that starts over reads its saved results again, at another speed.
    known = tempo(sorted((when, lengths.get(k, 0)) for k, when in saved.items())) if len(saved) <= int(number) else {}
    if "speed" in known:
        now.update(known, seconds=sum(lengths.values()), since=max(0, time.time() - max(saved.values())))
    return {"name": "sound", **now}


def status(recordings: Path, documents: Path) -> dict:
    key = folder_key(recordings, documents)
    if drive_id(recordings):  # the app asks every few seconds: the last listing is enough
        items = read_json(FOLDERS / key / "drive_folder.json", {}).get("recordings", [])
    else:
        items = recordings_in(recordings, FOLDERS / key) or []  # unplugged: total 0
    return {"active": (AGENTS / f"com.avmapper.folder.{key}.plist").exists(), "total": len(items),
            "done": (done := transcribed(FOLDERS / key, items)), "cache": str(FOLDERS / key), **pace(FOLDERS / key, items),
            # from Drive, each recording is transcribed and checked in one go
            "step": step(FOLDERS / key, items) if done == len(items) or not drive_id(recordings) else {},
            "indexed": (FOLDERS / key / "archive_index.json").exists()}


def run(recordings: Path, documents: Path) -> None:
    """Started by launchd. Runs until every recording is indexed, or TRIES runs in a row got no further."""
    os.environ.update(daily_settings())  # before these imports, which read them
    import check_new_recordings as c
    from report_mail import folder_text
    key = folder_key(recordings, documents)
    cache = FOLDERS / key
    drive = drive_id(recordings)
    siblings = recordings != documents and recordings.parent == documents.parent
    name = recordings.parent.name if siblings else recordings.name
    if drive:
        name = read_json(cache / "drive_folder.json", {})["name"]
    edit = EDITS / f"{name} ({key[:6]})"  # two projects may have the same name
    edit.mkdir(parents=True, exist_ok=True)
    # No AAF: it is a second copy of all audio, and the Mac app exports it for a single session when it is needed.
    # No password: the update mail with its questions stays out, Recall could not answer replies for this folder.
    env = {**os.environ, **settings(recordings, documents, cache, edit, name), "AVMAPPER_SHARE_AAF": "0",
           "AVMAPPER_EMAIL_PASSWORD": "", "PYTHONUNBUFFERED": "1",  # else run.log stays empty for hours
           **(drive_settings(drive) if drive else {})}
    subprocess.Popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())])  # no idle sleep on mains power, normal sleep on battery
    left, tries = None, 0
    while tries < TRIES:
        while any(recordings_in(folder, cache) is None for folder in {recordings, documents}):
            time.sleep(60)
        with index_lock(FOLDERS):
            failed = subprocess.run([sys.executable, str(BASE / "check_new_recordings.py")], cwd=BASE, env=env).returncode
        if (found := recordings_in(recordings, cache)) is None:
            continue
        seen = read_json(cache / "seen_recordings.json", {}).get("seen_ids", [])
        before, left = left, {item["id"] for item in found}.difference(seen)
        if drive:
            local_copies.release(cache / "downloads", {c.recording_key(i) for i in seen}, edit)
        if not left and not failed:
            break
        tries = tries + 1 if left == before else 1
        if tries < TRIES and not (drive and tries == 1 and not failed):  # the next batch from Drive needs no pause
            time.sleep(PAUSE)
    if drive:  # also what never got indexed
        local_copies.remove(cache / "downloads" / "by-id")
    title, text = folder_text(name, len(found), transcribed(cache, found), len(left), bool(failed))
    notify_macos(title, text)
    c.send_email(title, text + "\n")
    atomic_text(cache / "finished.json", json.dumps({"recordings": str(recordings), "documents": str(documents),
                                                     "known": [item["id"] for item in found]}))
    launch("com.avmapper.folders", ["--watch"], FOLDERS / "watch.log", StartInterval=3600)
    stop(recordings, documents)  # last, it ends this process too. A job left loaded would make the next start wait a minute


if __name__ == "__main__":
    arguments = [a for a in sys.argv[1:] if a not in ("--run", "--status", "--stop")]
    if arguments == ["--watch"]:
        sys.exit(watch())
    if len(arguments) not in (1, 2):
        sys.exit(__doc__)
    folders = [Path(a) if a.startswith("drive:") else Path(a).expanduser().resolve() for a in (arguments * 2)[:2]]
    if "--status" in sys.argv:
        print(json.dumps(status(*folders)))
    else:
        if "--stop" in sys.argv:  # stopped by the user: watch() leaves it alone
            (FOLDERS / folder_key(*folders) / "finished.json").unlink(missing_ok=True)
        (run if "--run" in sys.argv else stop if "--stop" in sys.argv else start)(*folders)
