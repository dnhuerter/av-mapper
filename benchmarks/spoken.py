"""Spoken test project: recordings of a made-up script with known mistakes, read by avmapper like a real project.

Usage: python3 benchmarks/spoken.py   → table on stdout, exit 1 if a mistake is missed or made up
Needs .venv-voices (docs/setup.md) and .venv-whisper. Without .venv-analysis the number of voices is not checked.
The project stays in .cache/spoken/project, for a run by hand with background.py or the Mac app.
Synthetic voices are clean and even: passing here does not replace a test with real recordings.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "macos" / "core")]
import editorial  # noqa: E402
import recording  # noqa: E402
import workers  # noqa: E402
from background import settings  # noqa: E402
from detection import ANALYSIS_PYTHON, FFMPEG  # noqa: E402
from storage import read_json  # noqa: E402

VOICES = ROOT / ".venv-voices" / "bin" / "python"
WORK = ROOT / ".cache" / "spoken"
HOST, GUEST = "m22", "f01"
SCRIPT = [
    "Am frühen Morgen fährt das kleine Schiff mit nur wenigen Gästen aus dem Hafen hinaus zur Insel.",
    "Auf der Insel steht ein alter Leuchtturm, der seit vielen Jahren nicht mehr benutzt wird und langsam verfällt.",
    "Früher lebte hier eine Familie, die jeden Abend das Licht angezündet und das Wetter in ein Buch geschrieben hat.",
    "In einer stürmischen Nacht blieb der Turm dunkel, weil niemand das Öl rechtzeitig nachgefüllt hatte.",
    "Am nächsten Tag fanden die Fischer am Strand eine Kiste mit Briefen, die alle an dieselbe Frau gerichtet waren.",
    "Niemand im Dorf kannte ihren Namen, und auch im Archiv der Stadt gab es dazu keinen einzigen Eintrag.",
    "Erst ein junger Lehrer bemerkte, dass die Briefmarken aus einem Land stammten, das es längst nicht mehr gab.",
    "Er schrieb an ein Museum im Süden und bekam nach drei Monaten eine sehr freundliche, aber kurze Antwort.",
    "Darin stand, dass die gesuchte Frau als Musikerin gearbeitet und mehrere Winter auf der Insel verbracht hatte.",
    "Ihre Lieder handelten vom Meer, vom Warten und von einem Menschen, der eines Tages nicht zurückgekommen war.",
    "Heute liegen die Briefe in einer Vitrine im Rathaus, und jeden Sommer lesen Kinder daraus laut vor.",
]
DIALOG = [
    ("Noa", HOST, "Schön, dass du heute hier bist, ich habe sehr viele Fragen zu deiner Arbeit auf dem Schiff mitgebracht."),
    ("Kim", GUEST, "Vielen Dank für die Einladung, ich erzähle gerne davon, denn die letzten Wochen waren wirklich aufregend."),
    ("Noa", HOST, "Wie sieht ein ganz normaler Morgen bei euch aus, bevor die ersten Gäste an Bord kommen?"),
    ("Kim", GUEST, "Wir prüfen zuerst den Motor und das Wetter, danach kochen wir Kaffee und räumen das ganze Deck auf."),
    ("Noa", HOST, "Und was passiert, wenn plötzlich ein Sturm aufzieht und ihr noch weit draußen auf dem Wasser seid?"),
    ("Kim", GUEST, "Dann bleiben wir ruhig, fahren langsam in die nächste Bucht und warten dort, bis der Wind nachlässt."),
]


def cases() -> dict[str, tuple[list[str], list[tuple[str, str]]]]:
    """File name -> (script, what is really said)."""
    def said(*passages):
        return [(HOST, p) for p in passages]
    cut_off = SCRIPT[3].removesuffix(" rechtzeitig nachgefüllt hatte.")
    spoken = {
        "ABC S01 E01 Complete": said(*SCRIPT),
        "ABC S01 E02 Omission": said(*SCRIPT[:3], *SCRIPT[4:]),
        "ABC S01 E03 Repetition": said(*(p for i, p in enumerate(SCRIPT) for p in [p] * (2 if i in (1, 4, 7) else 1))),
        "ABC S01 E04 Changed word": said(*(p.replace("Musikerin", "Bäckerin") for p in SCRIPT)),
        "ABC S01 E05 Broken off": said(*SCRIPT[:3], cut_off),
    }
    out = {name: (SCRIPT, passages) for name, passages in spoken.items()}
    out["ABC S01 E06 Two voices"] = ([f"{who}: {text}" for who, _, text in DIALOG], [(voice, text) for _, voice, text in DIALOG])
    return out


def build(project: Path) -> None:
    before = time.time() - 3600  # a scan leaves files alone that changed in the last minutes
    for name, (script, passages) in cases().items():
        take, text = project / "Aufnahmen" / f"{name}.wav", project / "Skripte" / f"{name} Skript.txt"
        for folder in (take.parent, text.parent):
            folder.mkdir(parents=True, exist_ok=True)
        text.write_text("\n\n".join(script) + "\n", encoding="utf-8")
        workers.ask(VOICES, "benchmarks/speak.py", passages, str(take), timeout=600)
        os.utime(take, (before, before))


def scan(project: Path, cache: Path, edit: Path) -> None:
    """The real run, without the settings, mail access and archive of this Mac."""
    edit.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AVMAPPER_", "PODCAST_HELPER_"))}
    env |= settings(project, project, cache, edit, "Spoken test") | {
        "AVMAPPER_CONFIG_FILE": str(cache / "no-settings.json"), "AVMAPPER_SHARE_AAF": "0",
        "AVMAPPER_FFMPEG": FFMPEG, "AVMAPPER_ANALYSIS_PYTHON": str(ANALYSIS_PYTHON)}
    subprocess.run([sys.executable, str(ROOT / "check_new_recordings.py")], cwd=ROOT, env=env, check=True)


def results(cache: Path) -> list[tuple[str, str, bool]]:
    """(case, what was found, passed)"""
    archive = {Path(p).stem: (p, row) for p, row in read_json(cache / "archive_index.json", {}).items()}
    review = read_json(cache / "script_review.json", {})
    rows = []
    for number, (name, (script, _)) in enumerate(cases().items(), 1):
        path, row = archive.get(name, ("", {}))
        text = row.get("transcript") or ""
        if not text or Path(row.get("script") or "").stem != f"{name} Skript":
            rows.append((name, f"no transcript or wrong script: {row.get('script')}", False))
            continue
        missing, again = editorial.gaps(script, [text]), recording.retakes(text)
        ending = review.get(f"S1E{number}") or {}
        found = {"missing": [a + 1 for a, b in missing for a in range(a, b + 1)], "repeated": again,
                 "broken off after": ending.get("last") if ending.get("gap") else None}
        want = {"missing": [], "repeated": 0, "broken off after": None}
        if "Omission" in name:
            want["missing"] = [4]
        elif "Repetition" in name:
            want["repeated"] = 3
        elif "Broken off" in name:
            want |= {"missing": [5, 6, 7, 8, 9, 10, 11], "broken off after": 4}
        elif "Changed word" in name:
            segments = recording.transcript(cache, path, row)
            heard = {w for said in editorial.as_scripted([s["text"] for s in segments], "\n".join(script)) for w in said}
            found["changed word"], want["changed word"] = "bäckerin" in heard and "musikerin" not in heard, True
        elif "Two voices" in name and ANALYSIS_PYTHON.exists():
            found["voices"], want["voices"] = len(recording.report_for(path, row).get("speakers") or []), 2
        rows.append((name, str(found) if found == want else f"{found}, expected {want}", found == want))
    return rows


def main() -> None:
    project, cache = WORK / "project", WORK / "cache"
    shutil.rmtree(WORK, ignore_errors=True)
    if not VOICES.exists():
        sys.exit("Test voices are not set up: .venv-voices is missing (docs/setup.md)")
    try:
        build(project)
    finally:
        workers.stop_all()
    scan(project, cache, WORK / "edit")
    rows = results(cache)
    for name, found, ok in rows:
        print(f"{'pass' if ok else 'FAIL'}  {name}: {found}")
    sys.exit(not all(ok for *_, ok in rows))


if __name__ == "__main__":
    main()
