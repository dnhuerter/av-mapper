"""Project folder: classify documents (plan, script, outline), parse the production plan, match sessions to it.

Everything extracted here (names, dates, places) is private project data: it is cached locally in
.cache/project_index.json (gitignored) and never written to the repo.
"""
from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
import zipfile
from datetime import date, timedelta
from pathlib import Path

NAME_HINTS = {
    "plan": r"plan|dispo|schedule|call ?sheet|termin|drehbuch-?plan|aufnahmeplan|produktionsplan",
    "script": r"skript|script|manuskript|moderation|sprechertext|vo[-_ ]?text",
    "outline": r"outline|expos[eé]|treatment|konzept|gliederung|struktur",
}
# Header words per plan column (German and English)
COLUMNS = {
    "date": r"^(date|datum|tag|day)$",
    "time": r"^(time|zeit|uhrzeit|start)$",
    "location": r"^(location|ort|place|studio)$",
    "guests": r"(guest|gast|gäste|interviewee|gesprächspartner|protagonist|speaker|sprecher)",
    "host": r"(host|moderation|moderator|interviewer|reporter)",
    "tracks": r"(tracks|spuren|mics|mikrofone|channels)",
    "device": r"(device|gerät|recorder|equipment|technik)",
    "kind": r"^(type|kind|art|format|typ)$",
}
# Free-text plan lines: a date plus one of these words means a planned recording (release dates stay out)
RECORDING_WORDS = r"aufnahme|aufnehmen|aufzeichnung|recording|record|interview|gespräch|dreh|session|einsprechen|vertonung|studiotermin"
DATE_RX = r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{2,4})\b"
TIME_RX = r"\b([01]?\d|2[0-3])(?:[:.]([0-5]\d))?\s*(?:uhr|h\b)|\b([01]?\d|2[0-3]):([0-5]\d)\b"


def read_text(path: Path) -> str:
    """Plain text from txt/md/csv/docx/pdf. Empty if the format is not readable here."""
    suffix = path.suffix.lower()
    try:
        if suffix in {".txt", ".md", ".csv", ".tsv"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".docx":
            xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8", errors="ignore")
            xml = re.sub(r"</w:p>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml)
        if suffix == ".pdf" and shutil.which("pdftotext"):
            return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True,
                                  check=True, timeout=120).stdout
    except Exception:
        return ""
    return ""


def _rows(text: str) -> list[list[str]]:
    """Table rows from CSV/TSV or a Markdown table."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].count("|") >= 2:
        return [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines
                if ln.count("|") >= 2 and not re.fullmatch(r"[\s|:-]+", ln)]
    if not lines or not re.search(r"[,;\t]", lines[0]):
        return []
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines[:5]), delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(io.StringIO("\n".join(lines)), dialect) if any(c.strip() for c in r)]


def _columns(header: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for i, h in enumerate(header):
        for key, rx in COLUMNS.items():
            if key not in found and re.search(rx, h.strip().lower()):
                found[key] = i
                break
    return found


def classify(name: str, text: str) -> str:
    """plan, script, outline or other. File name first, then content."""
    low = name.lower()
    for kind, rx in NAME_HINTS.items():
        if re.search(rx, low):
            return kind
    rows = _rows(text)
    if rows and {"date"} <= set(_columns(rows[0])) and len(_columns(rows[0])) >= 2:
        return "plan"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "other"
    speaker_lines = sum(bool(re.match(r"^[A-ZÄÖÜ][\wÄÖÜäöüß .]{0,20}:", ln)) for ln in lines)
    bullets = sum(bool(re.match(r"^([-*•]|\d+[.)])\s", ln)) for ln in lines)
    if speaker_lines >= max(3, len(lines) // 5):
        return "script"
    if bullets >= max(3, len(lines) // 3) and not parse_freetext(text):
        return "outline"
    return "plan" if parse_freetext(text) else "other"


def _date(value: str) -> str | None:
    v = value.strip()
    if m := re.match(r"(\d{4})-(\d{2})-(\d{2})", v):
        return "-".join(m.groups())
    if m := re.match(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", v):
        d, mo, y = m.groups()
        return f"{int(y) + 2000 if len(y) == 2 else int(y):04d}-{int(mo):02d}-{int(d):02d}"
    return None


def _time(value: str) -> str | None:
    """HH:MM from "14:00", "14.30 Uhr", "9 Uhr", "10h"."""
    if m := re.search(TIME_RX, value.lower()):
        h, mi = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        return f"{int(h):02d}:{int(mi or 0):02d}"
    return None


def _kind(text: str, people: int = 0) -> str | None:
    t = text.lower()
    if re.search(r"interview|gespräch", t) or (not t and people >= 2):
        return "interview"
    return "host" if re.search(r"moderation|host|sprecher|einsprechen|narration|vo\b", t) else t or None


def parse_freetext(text: str) -> list[dict]:
    """Plan entries from prose (call notes, mails, to-do docs): every clause with a date and a recording word.
    Several appointments on one day stay separate entries, each with the time written after its date."""
    entries = []
    for clause in re.split(r"[;\n]|\s[–-]\s", text):
        low = clause.lower()
        if not re.search(RECORDING_WORDS, low):
            continue  # release, publishing or deadline dates are not recording appointments
        dates = list(re.finditer(DATE_RX, clause))
        for i, m in enumerate(dates):
            # shortcut: numeric dates with year only; "5. März" or "3.10." are skipped
            after = clause[m.end():dates[i + 1].start() if i + 1 < len(dates) else None]
            if day := _date(m.group()):
                entries.append({"date": day, "time": _time(after), "location": None, "people": [],
                                "planned_tracks": None, "device": None,
                                "kind": "interview" if re.search(r"interview|gespräch", low)
                                else "host" if re.search(r"moderation|sprecher|einsprechen", low) else None})
    return entries


def parse_plan(text: str) -> list[dict]:
    """Plan entries from a table: date, time, location, people with roles, planned tracks, device, kind."""
    rows = _rows(text)
    if not rows:
        return []
    cols = _columns(rows[0])
    if "date" not in cols:
        return []
    get = lambda r, k: r[cols[k]].strip() if k in cols and cols[k] < len(r) else ""  # noqa: E731
    split = lambda v: [p.strip() for p in re.split(r"[,;/&+]| und | and ", v) if p.strip()]  # noqa: E731
    entries = []
    for r in rows[1:]:
        day = _date(get(r, "date"))
        if not day:
            continue
        people = [{"name": n, "role": "host"} for n in split(get(r, "host"))]
        people += [{"name": n, "role": "guest"} for n in split(get(r, "guests"))]
        tracks = re.search(r"\d+", get(r, "tracks"))
        kind = get(r, "kind").lower()
        entries.append({
            "date": day, "time": _time(get(r, "time")) or get(r, "time") or None, "location": get(r, "location") or None,
            "people": people, "planned_tracks": int(tracks.group()) if tracks else None,
            "device": get(r, "device") or None,
            "kind": _kind(kind, len(people)),
        })
    return entries


def build_index(docs: list[tuple[str, str]]) -> dict:
    """docs = [(name, text)]. Returns {"documents": [{name, kind}], "plan": [entries]}."""
    index = {"documents": [], "plan": []}
    for name, text in docs:
        kind = classify(name, text)
        index["documents"].append({"name": name, "kind": kind})
        if kind == "plan":
            index["plan"] += parse_plan(text) or parse_freetext(text)
    return index


def match_plan(session_reports: list[dict], plan: list[dict]) -> dict | None:
    """Plan entry for a session: same day, and same device if the plan names one."""
    when = next((r.get("recorded_at") for r in session_reports if r.get("recorded_at")), None)
    if not when:
        return None
    device = next((r.get("device") for r in session_reports if r.get("device")), "") or ""
    same_day = [e for e in plan if e["date"] == when[:10]]
    fits = [e for e in same_day if not e.get("device") or e["device"].lower() in device.lower()
            or device.lower() in e["device"].lower()] or same_day
    # several appointments that day: the one whose planned start is closest to the recording start
    return min(fits, key=lambda e: _gap(e, when)) if fits else None


def _minutes(hhmm: str | None) -> int | None:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5]) if hhmm and re.fullmatch(r"\d{2}:\d{2}", hhmm) else None


def _gap(entry: dict, when: str) -> int:
    """Minutes between planned start and recording start; unknown times sort last but still match."""
    a, b = _minutes(entry.get("time")), _minutes(when[11:16] if len(when) >= 16 else None)
    return abs(a - b) if a is not None and b is not None else 24 * 60


def missed_recordings(plan: list[dict], recorded: list[str], uploaded: list[str], today: date,
                      grace_days: int = 1, lookback_days: int = 7) -> list[dict]:
    """Planned appointments with no recording. recorded = recorded_at of known recordings (with time if known),
    uploaded = upload days of all audio in the recordings folder (catches files not analysed yet).
    Only appointments between lookback_days ago and grace_days ago, so late uploads and old history stay quiet."""
    out = []
    for e in plan:
        d = date.fromisoformat(e["date"])
        if not today - timedelta(days=lookback_days) <= d <= today - timedelta(days=grace_days):
            continue
        same_day = [w for w in recorded if w[:10] == e["date"]]
        # with a planned time, a recording counts only within 3 hours of it (several appointments per day)
        hit = any(_gap(e, w) <= 180 or _gap(e, w) == 24 * 60 for w in same_day)
        late_upload = any(d <= date.fromisoformat(u[:10]) <= d + timedelta(days=grace_days) for u in uploaded)
        if not hit and not (late_upload and not same_day):
            out.append(e)
    return out


def plan_check(session_reports: list[dict], entry: dict | None) -> dict:
    """Display names per voice track and what is missing compared to the plan."""
    if not entry:
        return {}
    voices = [r for r in session_reports if r.get("content") == "speech"]
    people = entry.get("people") or []
    # shortcut: tracks get people in plan order (host first, then guests); level/voice matching comes later
    names = {r["file"]: p for r, p in zip(voices, people)}
    missing = []
    planned = entry.get("planned_tracks") or (len(people) if entry.get("kind") == "interview" else None)
    if planned and len(voices) < planned:
        missing.append({"code": "missing_tracks", "planned": planned, "found": len(voices)})
    return {"entry": entry, "names": names, "missing": missing, "kind": entry.get("kind")}
