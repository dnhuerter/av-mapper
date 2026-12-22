"""Test run on a test drive: checks the setup, finds the drive, runs every project on it and grades each feature.

Every top-level folder on the drive with recordings in it is one project (recordings, plans and scripts anywhere
inside). Each project runs on its own, local only (no Google Drive, no shared projects), with its own index under
.cache/testrun/<project>/ and its rough cuts in ~/Desktop/avmapper test run/<project>/. Every run starts fresh.
Mails go only to the test receiver (AVMAPPER_TEST_RECEIVER, else your own AVMAPPER_EMAIL_RECEIVER).
The drive is only read, never written.

python3 testrun.py [drive or folder]   (double-click: "Set up test drive.command")
"""
from __future__ import annotations

import importlib.util
import json
import os
import plistlib
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import config
import sources
from storage import atomic_text

BASE = Path(__file__).resolve().parent
CONFIG = config.file()
CACHE = config.cache_dir() / "testrun"
OUT = Path.home() / "Desktop" / "avmapper test run"
AGENTS = Path.home() / "Library" / "LaunchAgents"
MEDIA = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus",
         ".mp4", ".mov", ".m4v", ".mxf", ".mts"}
ROUGH = {".rpp": "Reaper", ".dawproject": "DAWproject", ".fcpxml": "FCPXML", ".ptx": "Pro Tools"}
DOT = {"green": "🟢", "yellow": "🟡", "red": "🔴"}


def row(name: str, ok: str, text: str) -> tuple[str, str, str]:
    return name, ok, text


def daily_job(plist: Path) -> tuple[str, str]:
    """The 06:00 job must point to this folder; after the folder moved it pointed nowhere. Fixed in place."""
    if not plist.exists():
        return "yellow", "not installed (docs/setup.md, step 6)"
    data = plistlib.loads(plist.read_bytes())
    script = Path(data["ProgramArguments"][-1])
    if script.exists():
        return "green", "runs daily"
    old = str(script.parent)
    fixed = plistlib.dumps(data).decode().replace(old, str(BASE))
    plist.write_text(fixed, encoding="utf-8")
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], capture_output=True)
    return "green", "pointed to a missing folder, now points here"


def checks() -> list[tuple[str, str, str]]:
    rows = []
    behind = subprocess.run(["git", "-C", str(BASE), "rev-list", "--count", "HEAD..@{u}"], capture_output=True, text=True)
    rows.append(row("Code", "green" if behind.stdout.strip() == "0" else "yellow",
                    "up to date" if behind.stdout.strip() == "0" else "could not update, the run uses this version"))
    try:
        import check_new_recordings as c
        from detection import ANALYSIS_PYTHON, FFMPEG
    except ImportError as exc:
        return rows + [row("Python", "red", f"missing package: {exc.name} (pip install {exc.name})")]
    rows.append(row("ffmpeg", "green" if shutil.which(FFMPEG) or Path(FFMPEG).exists() else "red",
                    FFMPEG if shutil.which(FFMPEG) or Path(FFMPEG).exists() else "not found: brew install ffmpeg"))
    rows.append(row("Transcription", "green" if c.WHISPER_VENV_PYTHON.exists() else "red",
                    "Whisper ready" if c.WHISPER_VENV_PYTHON.exists() else ".venv-whisper missing (docs/setup.md, step 1)"))
    if ANALYSIS_PYTHON.exists():  # loads the models now, so the run does not stall on downloads
        got = subprocess.run([str(ANALYSIS_PYTHON), "-c", "import sys; sys.path.insert(0, sys.argv[1]); import analyse_audio as a; "
                              "[a.model(n) for n in a.MODELS]; import panns_inference, onnxruntime, brouhaha", str(BASE)],
                             capture_output=True, text=True, timeout=1800)
        rows.append(row("Analysis models", "green" if got.returncode == 0 else "yellow",
                        "PANNs, Brouhaha, DNSMOS, WeSpeaker ready" if got.returncode == 0
                        else (got.stderr.strip().splitlines() or ["failed"])[-1][:160]))
    else:
        rows.append(row("Analysis models", "red", ".venv-analysis missing (docs/setup.md, step 3)"))
    import daw
    found = daw.detect([c.SCHNITT_DIR, Path.home() / "Music", Path.home() / "Documents"])
    rows.append(row("DAW", "green" if found else "yellow", found or "none found, rough cuts as FCPXML"))
    rows.append(row("AAF", "green" if importlib.util.find_spec("aaf2") else "red",
                    "pyaaf2 ready" if importlib.util.find_spec("aaf2") else "pip install pyaaf2"))
    mail = c.EMAIL_SENDER and c.EMAIL_PASSWORD and receiver(c)
    rows.append(row("Mail", "green" if mail else "red",
                    f"test mails only to {receiver(c)}" if mail else "sender, app password or receiver missing"))
    rows.append(row("Daily job", *daily_job(AGENTS / "com.avmapper.checkrecordings.plist")))
    rows.append(row("Recall by mail", "green" if (AGENTS / "com.avmapper.recall.plist").exists() else "yellow",
                    "answers replies" if (AGENTS / "com.avmapper.recall.plist").exists() else "your step: docs/setup.md, Recall"))
    rows.append(row("Shared projects", "green" if (BASE / "Credentials" / "oauth_token.json").exists() else "yellow",
                    "signed in" if (BASE / "Credentials" / "oauth_token.json").exists() else "your step: docs/setup.md, step 7"))
    return rows


def receiver(c) -> str:
    return c._env_first("AVMAPPER_TEST_RECEIVER") or c.EMAIL_RECEIVER


def find_drive(arg: str | None) -> Path | None:
    """The drive given, the one remembered, the only one plugged in, or the one you pick."""
    config = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    if arg:
        drive = Path(arg)
    elif Path(config.get("AVMAPPER_TEST_DRIVE") or "/nonexistent").is_dir():
        drive = Path(config["AVMAPPER_TEST_DRIVE"])
    else:
        vols = [v for v in sorted(Path("/Volumes").glob("*")) if v.is_dir() and not v.is_symlink()] \
            if Path("/Volumes").is_dir() else []
        if not vols:
            return None
        if len(vols) > 1:
            for i, v in enumerate(vols, 1):
                print(f"  {i}  {v.name}")
            pick = input("Which drive is the test drive? Number: ").strip()
            vols = [vols[int(pick) - 1]] if pick.isdigit() and 0 < int(pick) <= len(vols) else []
        drive = vols[0] if vols else None
    if drive and drive.is_dir():
        config["AVMAPPER_TEST_DRIVE"] = str(drive)  # next time no question
        sources.check_outputs([drive], CONFIG, CACHE, OUT)
        atomic_text(CONFIG, json.dumps(config, ensure_ascii=False, indent=2))
    return drive


def projects(drive: Path) -> list[Path]:
    """Top-level folders with at least one recording. Reading them is what makes macOS ask for drive access."""
    return [p for p in sorted(drive.iterdir()) if p.is_dir() and not p.name.startswith(".")
            and any(f.suffix.lower() in MEDIA for f in p.rglob("*"))]


def run(project: Path, c) -> str:
    """One fresh, isolated check_new_recordings.py run. Returns its log."""
    cache, edit = CACHE / project.name, OUT / project.name
    sources.check_outputs([project.parent], cache, edit, destructive=True)
    shutil.rmtree(cache, ignore_errors=True)
    shutil.rmtree(edit, ignore_errors=True)
    cache.mkdir(parents=True)
    edit.mkdir(parents=True)
    env = {**os.environ, "AVMAPPER_LOCAL_ONLY": "1", "AVMAPPER_SOURCES": str(project), "AVMAPPER_PROJECT_DIR": str(project),
           "AVMAPPER_PROJECT_NAME": f"Test {project.name}", "AVMAPPER_EMAIL_RECEIVER": receiver(c),
           "AVMAPPER_CACHE_DIR": str(cache), "AVMAPPER_STATE_FILE": str(cache / "seen_recordings.json"),
           "AVMAPPER_FEEDBACK_STATE_FILE": str(cache / "feedback_state.json"),
           "AVMAPPER_DOWNLOAD_DIR": str(cache / "downloads"), "AVMAPPER_SCHNITT_DIR": str(edit)}
    template = next(iter(sorted(c.SCHNITT_DIR.glob("*Template*.logicx"))), c.LOGIC_TEMPLATE_PATH)
    env["AVMAPPER_LOGIC_TEMPLATE"] = str(template)  # your own Logic template, as in the daily run
    proc = subprocess.Popen([sys.executable, str(BASE / "check_new_recordings.py")], cwd=BASE, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log = []
    for line in proc.stdout:  # live in the window, so a long night run shows it is alive
        print("   ", line.rstrip())
        log.append(line)
    if proc.wait():
        log.append(f"Scan exited with status {proc.returncode}.\n")
    (cache / "run.log").write_text("".join(log), encoding="utf-8")
    return "".join(log)


def grade(project: Path, log: str) -> list[tuple[str, str, str]]:
    """Green, yellow or red per feature, from what the run left behind."""
    import search
    cache, edit = CACHE / project.name, OUT / project.name
    load = lambda f: json.loads((cache / f).read_text(encoding="utf-8")) if (cache / f).exists() else {}  # noqa: E731
    archive, index, voices, qs = load("archive_index.json"), load("project_index.json"), load("voices.json"), load("questions.json")
    if not archive:
        crash = next((ln for ln in reversed(log.splitlines()) if ln.strip() and not ln.startswith(("Timing |", "Scan exited"))), "no output")
        return [row("Run", "red", f"nothing indexed: {crash[:160]}")]
    n = len(archive)
    sessions = Counter(a.get("episode_dir") for a in archive.values() if a.get("episode_dir"))  # one folder per session
    assigned = sum(not a.get("unassigned") for a in archive.values())
    named = sum(bool(a.get("people")) for a in archive.values())
    memory = index.get("memory") or {}
    plan = len(index.get("plan") or [])
    multi = sum(k > 1 for k in sessions.values())
    files = [f for f in edit.rglob("*") if f.suffix.lower() in ROUGH]
    aafs = list(edit.rglob("*.aaf"))
    rows = [row("Assignment", "green" if assigned >= 0.7 * n else "yellow" if assigned else "red",
                f"{assigned} of {n} recordings assigned to a script or person")]
    rows.append(row("Voices", "green" if named and voices else "yellow",
                    f"{named} recordings with a known person, {len(voices)} voices learned"))
    rows.append(row("Plan", "green" if plan or memory.get("people") else "yellow",
                    f"{plan} plan entries, own plan with {len(memory.get('people') or {})} people, "
                    f"{len(memory.get('scripts') or [])} scripts"))
    rows.append(row("Multitrack", "green" if multi else "yellow",
                    f"{multi} sessions with several tracks, {len(sessions)} sessions in all"))
    by_daw = Counter(ROUGH[f.suffix.lower()] for f in files)
    rows.append(row("Rough cut", "green" if len(files) >= len(sessions) else "yellow" if files else "red",
                    ", ".join(f"{v} {k}" for k, v in by_daw.items()) or "none, see run.log"))
    rows.append(row("AAF", "green" if len(aafs) >= len(sessions) else "yellow" if aafs else "red",
                    f"{len(aafs)} AAF to share"))
    # a person if one is known, else the first describing word of a track: Recall must find it
    word = next((p for a in archive.values() for p in a.get("people") or []), None) \
        or next((w for a in archive.values() for w in search.words(search.tags(a))), "interview")
    hits = search.search(archive, word)
    # as if the drive were unplugged: Recall must still find the track and say where it lives
    away = [dict(h, original="/Volumes/.avmapper-offline-test/" + Path(h["original"]).name)
            for h in hits if h.get("drive")]
    told = away and "not connected right now" in search.answer_text(word, away, lang="en")
    rows.append(row("Recall", "green" if hits and told else "yellow" if hits else "red",
                    f"“{word}”: {len(hits)} hits; " + (f"unplugged it says “on the external drive “{away[0]['drive']}”, "
                                                      f"not connected right now”" if told else "no drive memory")))
    opened = qs.get("open") or {}
    asked = sum(bool(q.get("asked")) for q in opened.values())
    rows.append(row("Check list", "green" if asked <= 3 else "red", f"{asked} questions asked, {len(opened) - asked} waiting"))
    sent = "Update mail accepted by SMTP." in log or "E-Mail gesendet" in log
    rows.append(row("Mail", "green" if sent else "red", "update mail sent" if sent else
                    next((ln.strip() for ln in log.splitlines() if "mail" in ln.lower() and not ln.startswith("Timing |")), "no mail")[:160]))
    rows.append(row("Timeline", "green" if (cache / "timeline.html").exists() else "red", str(cache / "timeline.html")))
    for line in log.splitlines():
        if line.startswith("Timing |"):
            rows.append(row("Timing", "green", line.removeprefix("Timing | ")))
        elif line.startswith("Scan exited"):
            rows.insert(0, row("Run", "red", line))
    return rows


def text(sections: list[tuple[str, list]]) -> str:
    lines = ["avmapper test run", ""]
    for title, rows in sections:
        lines += [title] + [f"  {DOT[ok]} {name}: {msg}" for name, ok, msg in rows] + [""]
    return "\n".join(lines)


def main(arg: str | None = None) -> None:
    sections = [("Setup", checks())]
    try:
        import check_new_recordings as c
    except ImportError:
        c = None
    drive = find_drive(arg)
    if not drive:
        sections.append(("Test drive", [row("Drive", "red", "no drive found: plug it in and double-click again")]))
    elif c:
        found = projects(drive)
        sections.append((f"Test drive “{drive.name}”", [row("Projects", "green" if found else "red",
                         ", ".join(p.name for p in found) or "no folder with recordings at the top level")]))
        for p in found:
            print(f"\n== {p.name}")
            sections.append((p.name, grade(p, run(p, c))))
    report = text(sections)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "Report.txt").write_text(report, encoding="utf-8")
    print("\n" + report)
    if sys.platform == "darwin":
        subprocess.run(["open", str(OUT / "Report.txt")], check=False)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
