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
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from detection import GENERIC_TOKENS, name_tracks, parse_name, register, tokenize_name
from problems import warn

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
YEARLESS_RX = r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(?!\d)"  # "Aufnahme 2.2."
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
    except Exception as exc:
        warn(f"document unreadable: {path.name}", exc)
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


# "Frau Kim", "Moderatorin Noa", "Mr Lio": the plan's own words say which voice register to expect
TITLE_RX = re.compile(r"^(frau|ms\.?|mrs\.?|herr|mr\.?|(?:moderator|sprecher|interviewer|reporter|autor|journalist|"
                      r"expert|gastgeber|gäst)in)\s+(.+)$", re.I)


def _person(text: str, role: str) -> dict:
    m = TITLE_RX.match(text.strip())
    if not m:
        return {"name": text.strip(), "role": role}
    return {"name": m.group(2).strip(), "role": role, "register": "low" if m.group(1).lower().startswith(("herr", "mr")) else "high"}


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
        people = [_person(n, "host") for n in split(get(r, "host"))]
        people += [_person(n, "guest") for n in split(get(r, "guests"))]
        tracks = re.search(r"\d+", get(r, "tracks"))
        kind = get(r, "kind").lower()
        entries.append({
            "date": day, "time": _time(get(r, "time")) or get(r, "time") or None, "location": get(r, "location") or None,
            "people": people, "planned_tracks": int(tracks.group()) if tracks else None,
            "device": get(r, "device") or None,
            "kind": _kind(kind, len(people)),
        })
    return entries


# Labels that look like "Name:" but are script structure, not voices
NOT_VOICES = r"section|teil|akt|szene|scene|credits|quellen?|sources?|music|musik|sound|license|lizenz|artikel|article|" \
    r"fachartikel|buch|book|doku|link|memo|notiz|note|anmerkung|cta|intro|outro|episode|folge|titel|title|" \
    r"schlagwörter|tags|triggerwarnung|werbung|insta(gram)?|steady|youtube|spotify"
LABEL_RX = r"^\s*([A-ZÄÖÜ][A-Za-zÄÖÜäöüß.-]{1,20}(?: [A-ZÄÖÜ][A-Za-zÄÖÜäöüß.-]{0,20})?):\s*(\S.*)"


def script_setup(name: str, text: str) -> dict:
    """Who speaks in a script, read like an editor would: labelled lines ("Host A: ...") count for that voice,
    unlabelled prose is narration by the host. The host's name comes from a self-introduction
    ("My name is ..."), the credits ("Hosting: ..."), the folder ("scripts for ...") or the busiest label.
    format: solo (one narrating voice, maybe short inserts), dialogue (several voices with real shares)."""
    labelled, narration, narr_lines = Counter(), 0, []
    for ln in text.splitlines():
        m = re.match(LABEL_RX, ln)
        if m and not re.fullmatch(NOT_VOICES, m.group(1).lower()):
            labelled[m.group(1)] += len(m.group(2).split())
        elif ln.strip():
            narration += len(ln.split())
            narr_lines.append(ln)
    prose = "\n".join(narr_lines)
    found = ((r"(?i:mein name ist|ich hei(?:ß|ss)e|my name is)\s+([A-ZÄÖÜ][\wäöüß-]+)", prose),
             (r"(?i:hosting|moderation|host|presenter|narrator|sprecher(?:in)?)\b[^:\n]{0,20}:\s*([A-ZÄÖÜ][\wäöüß-]+)", prose),
             (r"(?i:für|for)\s+([A-ZÄÖÜ][\wäöüß-]+)", name))
    host = next((m.group(1) for rx, where in found if (m := re.search(rx, where))), None)
    host = host or (labelled.most_common(1)[0][0] if labelled else None)
    words = Counter(labelled)
    if narration > sum(labelled.values()):
        words[host] += narration  # prose dominates: it is the host narrating
    total = sum(words.values()) or 1
    voices = [{"name": n, "role": "host" if n == host else "voice", "share": round(w / total, 2)}
              for n, w in words.most_common() if n]
    main = [v for v in voices if v["share"] >= 0.2]
    return {"format": "solo" if len(main) <= 1 else "dialogue", "host": host, "voices": voices,
            "expected_speakers": max(1, len(main)), "sections": sections(text),
            "ready": bool(re.search(r"aufnahmebereit|ready to record|ready for recording", name, re.I))}


SECTION_RX = r"^\s*((?:section|abschnitt|teil|akt|szene|scene|kapitel|chapter)\b[^:\n]{0,40}):?\s*(.*)$"


def sections(text: str) -> list[dict]:
    """Script sections ("Section 1: Opening") with a few words from their text, to see later whether they were spoken."""
    out = []
    for ln in text.splitlines():
        if m := re.match(SECTION_RX, ln, re.I):
            out.append({"title": " ".join(x for x in m.groups() if x).strip(), "words": []})
        elif out and len(out[-1]["words"]) < 12:
            body = re.sub(LABEL_RX, r"\2", ln)
            out[-1]["words"] += [w for w in re.findall(r"[a-zäöüß]{4,}", body.lower())][:12 - len(out[-1]["words"])]
    return [s for s in out if s["words"]]


# Role lines anywhere in the project ("Host: A", "Produktion: B", "Gäste: C, D"), not only in plans
ROLE_RX = re.compile(r"^[\s*•-]*(host|moderation|moderator(?:in)?|gastgeber(?:in)?|produzent(?:in)?|producer|produktion|"
                     r"redaktion|editor|regie|director|g[aä]st|g[aä]ste|guests?|protagonist(?:in|en|innen)?|"
                     r"interviewpartner(?:in)?|reporter(?:in)?)\s*:\s*(.+)$", re.I | re.M)
ROLES = [(r"host|moderat|gastgeb", "host"), (r"produ|redaktion|editor|regie|director", "producer"),
         (r"g[aä]st|guest|interviewpartner", "guest"), (r"protagon", "protagonist"), (r"reporter", "reporter")]
PLACE_RX = re.compile(r"^[\s*•-]*(ort|orte|location|locations|drehort|aufnahmeort)\s*:\s*(.+)$", re.I | re.M)
_split = lambda v: [p.strip(" .") for p in re.split(r"[,;/&+]| und | and ", v) if p.strip(" .")]  # noqa: E731


def facts(text: str) -> dict:
    """People with roles and places a document names, whatever it is called (to-dos, topic lists, mails)."""
    roles = [{"name": n, "role": next(r for rx, r in ROLES if re.match(rx, m.group(1).lower()))}
             for m in ROLE_RX.finditer(text) for n in _split(m.group(2)) if len(n) <= 40]
    return {"roles": roles, "places": [n for m in PLACE_RX.finditer(text) for n in _split(m.group(2)) if len(n) <= 40]}


def project_setup(setups: list[dict]) -> dict | None:
    """The production's usual setup: the most common format and host over all scripts."""
    if not setups:
        return None
    (fmt, host), n = Counter((s["format"], s["host"]) for s in setups).most_common(1)[0]
    first = next(s for s in setups if (s["format"], s["host"]) == (fmt, host))
    return {"format": fmt, "host": host, "expected_speakers": first["expected_speakers"],
            "voices": first["voices"], "scripts": n}


def setup_check(session_reports: list[dict], setup: dict | None, library: dict | None = None) -> dict:
    """Without a plan entry: name the voice track after the host when the production is a solo show.
    Same shape as plan_check() so names and kind flow into display names and the mail."""
    if not setup or setup.get("format") != "solo" or not setup.get("host"):
        return {}
    voices = [r for r in session_reports if r.get("content") == "speech"]
    # one voice track: it is the host ("deduced"); several: only the track whose voice is the host's
    names = name_tracks(voices, [{"name": setup["host"], "role": "host"}], library)
    names = {f: p for f, p in names.items() if len(voices) == 1 or p["by"] == "voice"}
    return {"entry": None, "names": names, "missing": [], "kind": "host",
            "expected_speakers": setup.get("expected_speakers")}


# "Kim aus Leipzig", "Kim, 34, aus Leipzig", "Kim wohnt in Leipzig", "Kim lives in Leeds"
HOME_RX = re.compile(r"\b([A-ZÄÖÜ][a-zäöüß]+)(?:,\s*\d{1,3},)?\s+(?:aus|from|(?:wohnt|lebt|lives|is living) in)"
                     r"\s+([A-ZÄÖÜ][\wäöüß-]+)")


def homes(text: str) -> dict:
    """Where people live, as the scripts say it: {name: place}, first mention wins.
    Capitalised nouns ("Grüße aus Berlin") end up as keys too, but only names of known people are ever looked up."""
    found = {}
    for m in HOME_RX.finditer(text):
        found.setdefault(m.group(1), m.group(2))
    return found


# What a folder holds, word by word; whatever else its name says is who it belongs to ("Skripte Person B")
FOLDER_KINDS = [(r"skript(e|en)?|scripts?|manuskripte?|moderation(en)?|sprechertexte?", "scripts"),
                (r"aufnahmen?|recordings?|rohmaterial|raw|takes?|audio", "recordings"),
                (r"masters?|mix(e|es)?|final|exports?|edits?|schnitte?", "masters"),
                (r"feedback|notes|anmerkungen?|korrekturen?", "feedback")]
FILLER = {"von", "für", "fuer", "for", "of", "the", "der", "die", "das", "und", "and", "alt", "alte", "neu", "old",
          "archiv", "archive", "entwurf", "entwürfe", "draft", "drafts", "fertig", "done", "aktuell", "current"}


def folder_owners(names: list[str], known: set[str]) -> dict:
    """{folder path: {"person", "kind"}} for folders laid out per person instead of per kind.
    Learned from the tree, no rules per project: the leftover words are a person when sibling folders repeat the same
    kind word with different leftovers ("Skripte A", "Skripte B"), or when they name a person the project already knows."""
    folders = {str(p) for n in names for p in Path(n).parents if str(p) != "."}
    split = {}
    for f in folders:
        words = re.findall(r"[^\W\d_][\w-]*", Path(f).name)
        kinds = [k for w in words for rx, k in FOLDER_KINDS if re.fullmatch(rx, w, re.I)]
        rest = " ".join(w for w in words if not any(re.fullmatch(rx, w, re.I) for rx, _ in FOLDER_KINDS)
                        and w.lower() not in NOT_PEOPLE | FILLER and not re.fullmatch(r"v\d+|s\d+|e\d+", w, re.I))
        split[f] = (str(Path(f).parent), kinds[0] if kinds else None, rest)
    siblings = Counter((parent, kind) for parent, kind, rest in split.values() if kind and rest)
    owners = {}
    for f, (parent, kind, rest) in split.items():
        if rest and (siblings[(parent, kind)] >= 2 or rest in known):
            owners[f] = {"person": rest, "kind": kind}
    return owners


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-zäöüß]{4,}", text.lower()))


def script_families(scripts: list[dict], texts: dict[str, str], threshold: float = 0.6) -> list[dict]:
    """Copies of one script (one per person, each with its own feedback) as one family. Same text = same script,
    whatever the copy is called. shortcut: word-set overlap, compares all pairs; fine for a few hundred scripts."""
    families: list[dict] = []
    for d in scripts:
        words = _words(texts[d["name"]])
        fam = next((f for f in families if words and len(words & f["words"]) / len(words | f["words"]) >= threshold), None)
        if not fam:
            families.append(fam := {"words": words, "copies": []})
        fam["copies"].append({"name": d["name"], "owner": d.get("owner")})
    return [{"title": min((Path(c["name"]).stem for c in f["copies"]), key=len), "copies": f["copies"]}
            for f in families if len(f["copies"]) > 1]


def build_index(docs: list[tuple[str, str]]) -> dict:
    """docs = [(name, text)], name may carry the folder path. Returns
    {"documents": [{name, kind, roles, places, setup?, owner?}], "plan": [entries], "setup": project setup or None,
     "homes": {name: place}, "folders": {path: {person, kind}}, "families": [script copies]}."""
    index = {"documents": [], "plan": [], "homes": {}}
    for name, text in docs:
        kind = classify(name, text)
        doc = {"name": name, "kind": kind, **facts(text)}
        if kind == "plan":
            index["plan"] += [dict(e, document=name) for e in parse_plan(text) or parse_freetext(text)]
        if kind == "script":
            doc["setup"] = script_setup(name, text)
            index["homes"] = homes(text) | index["homes"]  # earlier documents win
        index["documents"].append(doc)
    docs_ = index["documents"]
    known = {r["name"] for d in docs_ for r in d["roles"]} | {v["name"] for d in docs_ for v in (d.get("setup") or {}).get("voices") or []}
    known |= {p["name"] for e in index["plan"] for p in e.get("people") or []}
    index["folders"] = owners = folder_owners([d["name"] for d in docs_], known)
    for d in docs_:
        d["owner"] = next((owners[str(f)]["person"] for f in Path(d["name"]).parents if str(f) in owners), None)
        d["owner"] = d["owner"] or next((n for n in known if _named(n, set(tokenize_name(Path(d["name"]).stem)))), None)
    texts = dict(docs)
    index["families"] = script_families([d for d in docs_ if d["kind"] == "script"], texts)
    index["setup"] = project_setup([d["setup"] for d in docs_ if d.get("setup")])
    return index


# Words in file names that describe the take, not a person
NOT_PEOPLE = GENERIC_TOKENS | {"interview", "gespräch", "gespraech", "host", "guest", "gast", "moderation", "sprecher",
                               "atmo", "take", "intro", "outro", "teaser", "trailer", "folge", "episode"}


def _named(person: str, words: set[str]) -> bool:
    return any(t in words for t in tokenize_name(person) if len(t) >= 3 and t not in NOT_PEOPLE)


# Where a recording sounds like it was made (PANNs place and sounds) → words a plan uses for that place
PLACE_WORDS = {
    "outdoors_nature": r"garten|park|wald|see|wiese|feld|strand|ufer|deich|berg|draußen|garden|forest|lake|beach|field|outdoors?",
    "outdoors_urban": r"straße|strasse|stadt|markt|bahnhof|platz|hafen|street|city|market|station|square|harbou?r",
    "hall": r"kirche|halle|saal|church|hall",
    "public_space": r"café|cafe|restaurant|bar|kneipe|laden|shop|museum",
}
SOUND_PLACES = [(r"bird|chirp|wind|stream|rain|water|insect|cricket|rustl", "outdoors_nature"),
                (r"traffic|vehicle|car|bus|siren|train|crowd", "outdoors_urban")]


# What a device type says about the appointment: field recorders go on location, phones mean a memo or a call
SETTING_WORDS = {"studio": r"studio|kabine|booth", "voice_memo": r"memo|sprachnachricht|handy|telefon|phone",
                 "messenger": r"memo|sprachnachricht|whatsapp|signal|telegram|handy|phone", "remote": r"remote|online|call|video"}


def setting_fits(entry: dict, session_reports: list[dict]) -> bool:
    """Does the device type fit the plan entry? A field recorder fits any place but a studio, memo or call; a studio take,
    a phone memo or a call fits an entry whose place, kind or device says so."""
    kinds = {r.get("source_type") for r in session_reports}
    text = " ".join(str(entry.get(k) or "") for k in ("location", "kind", "device")).lower()
    if "field_recorder" in kinds:
        return not re.search("|".join(SETTING_WORDS.values()), text)
    return any(re.search(SETTING_WORDS[k], text) for k in kinds if k in SETTING_WORDS)


def heard_place(session_reports: list[dict]) -> str | None:
    """Place the session sounds like: PANNs environment class first, else typical sounds (birds = outdoors)."""
    for r in session_reports:
        if (place := (r.get("room") or {}).get("place")) in PLACE_WORDS:
            return place
    labels = " ".join(lb.lower() for r in session_reports for lb, _ in r.get("sounds") or [])
    return next((place for rx, place in SOUND_PLACES if re.search(rx, labels)), None)


def _place_fits(entry: dict, place: str | None) -> bool:
    return bool(place and entry.get("location") and re.search(PLACE_WORDS[place], entry["location"].lower()))


def name_candidates(session_reports: list[dict], plan: list[dict]) -> tuple[list[dict], set[str]]:
    """Plan entries the file names point to: a date in the name ("Aufnahme 2.2.26", "Aufnahme 2.2.") or a person in it
    ("Interview Kim"). Returns (entries, dates found in the names)."""
    names = " ".join(r.get("file", "") for r in session_reports)
    words = tokenize_name(names)
    days = {d for m in re.finditer(DATE_RX, names) if (d := _date(m.group()))}
    for m in re.finditer(YEARLESS_RX, " ".join(Path(r.get("file", "")).stem for r in session_reports)):
        md = f"{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        # the year from the plan entries on that day (the recording's time stamp picks among several), else this year
        planned = {e["date"][:4] for e in plan if (e["date"] or "")[5:] == md}  # entries from scripts have no date
        stamped = {r["recorded_at"][:4] for r in session_reports if r.get("recorded_at")}
        years = (planned & stamped) or planned or stamped or {str(date.today().year)}
        days |= {f"{y}-{md}" for y in years}
    hits = [e for e in plan if (not days or e["date"] in days)
            and (days or any(_named(p["name"], words) for p in e.get("people") or []))]
    if not hits and not days:  # nothing in the name, e.g. an atmo: the place it sounds like ("birds" = park/garden)
        hits = [dict(e, matched_by="place") for e in plan if _place_fits(e, heard_place(session_reports))]
    if len(hits) > 1:  # still several: keep the entries whose people fit the voices heard, then the device type
        heard = [g for r in session_reports if (g := register(r))]
        fit = [e for e in hits if heard and all(g in [p.get("register") for p in e.get("people") or []] for g in heard)]
        hits = fit if len(fit) == 1 else hits
    if len(hits) > 1:
        fit = [e for e in hits if setting_fits(e, session_reports)]
        hits = fit if len(fit) == 1 else hits
    return hits, days


def match_by_name(session_reports: list[dict], plan: list[dict], documents: list[dict] | None = None) -> dict | None:
    """Read the file names like an editor. A single plan entry the name points to wins (with nothing in the name:
    the only entry whose place fits how it sounds, matched_by "place"); failing that, a script
    whose voices include the named person tells who talks ("Interview Kim" = Noa and Kim). No guessing:
    several candidates or a date the plan does not know give None (plan_question() asks in the mail)."""
    hits, days = name_candidates(session_reports, plan)
    if len(hits) == 1:
        return dict(hits[0], matched_by=hits[0].get("matched_by") or "file_name")
    if hits or days:
        return None
    words = tokenize_name(" ".join(r.get("file", "") for r in session_reports))
    voices = lambda d: [v for v in (d.get("setup") or {}).get("voices") or [] if v["share"] >= 0.05]  # noqa: E731
    scripts = [voices(d) for d in documents or [] if len(voices(d)) >= 2 and any(_named(v["name"], words) for v in voices(d))]
    if len(scripts) != 1:
        return None
    people = [{"name": v["name"], "role": v["role"]} for v in scripts[0]]
    return {"date": None, "time": None, "location": None, "people": people, "planned_tracks": None, "device": None,
            "kind": "interview", "matched_by": "script"}


def label(entry: dict) -> str:
    """A plan entry in words, e.g. "2026-02-10 14:00 Noa & Lio"; a reply that picks it is stored under this label."""
    return " ".join(x for x in (entry.get("date"), entry.get("time"), " & ".join(p["name"] for p in entry.get("people") or [])) if x)


def plan_question(session_reports: list[dict], plan: list[dict]) -> dict | None:
    """A heads-up that asks, when the file name points to several plan entries or to a day without one."""
    hits, days = name_candidates(session_reports, plan)
    if len(hits) > 1:
        return {"code": "plan_ambiguous", "options": [label(e) for e in hits],
                "people": [[p["name"] for p in e.get("people") or []] for e in hits]}
    if days and not hits and plan:
        return {"code": "plan_unknown_day", "day": ", ".join(sorted(days))}
    return None


def match_plan(session_reports: list[dict], plan: list[dict], documents: list[dict] | None = None) -> dict | None:
    """Plan entry for a session: same day, and same device if the plan names one.
    Without a recording date, or nothing planned that day, the file names decide (match_by_name)."""
    when = next((r.get("recorded_at") for r in session_reports if r.get("recorded_at")), None)
    if not when:
        return match_by_name(session_reports, plan, documents)
    device = " ".join(x for r in session_reports for x in (r.get("device"), r.get("device_group")) if x)
    same_day = [e for e in plan if e["date"] == when[:10]]
    fits = [e for e in same_day if not e.get("device") or e["device"].lower() in device.lower()
            or device.lower() in e["device"].lower()] or same_day
    if fits:  # several appointments that day: closest planned start, then the place it sounds like, then the device type
        place = heard_place(session_reports)
        return dict(min(fits, key=lambda e: (_gap(e, when), not _place_fits(e, place), not setting_fits(e, session_reports))),
                    matched_by="recorded_at")
    return match_by_name(session_reports, plan, documents)  # e.g. the file date is an export date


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


def plan_check(session_reports: list[dict], entry: dict | None, library: dict | None = None) -> dict:
    """Display names per voice track and what is missing compared to the plan. library = known voices."""
    if not entry:
        return {}
    voices = [r for r in session_reports if r.get("content") == "speech"]
    people = entry.get("people") or []
    names = name_tracks(voices, people, library)
    missing = []
    # people known only from a script or the memory: one mic for two voices is fine, no track count to check
    planned = entry.get("planned_tracks") or (len(people) if entry.get("kind") == "interview"
                                              and entry.get("matched_by") not in ("script", "memory") else None)
    if planned and len(voices) < planned:
        missing.append({"code": "missing_tracks", "planned": planned, "found": len(voices)})
    return {"entry": entry, "names": names, "missing": missing, "kind": entry.get("kind"),
            "expected_speakers": len(people) or None}


def production_memory(index: dict, library: dict | None = None, archive: dict | None = None) -> dict:
    """avmapper's own production plan, derived from everything it has: the plan, role lines in any document,
    scripts, the voices it learned and the recordings so far. Every fact carries its source and a confidence;
    the real plan always wins (confidence 1). Also a timeline of planned and recorded sessions and, per script,
    what is still missing. Private project data: cached only in .cache/project_index.json."""
    plan, docs, archive = index.get("plan") or [], index.get("documents") or [], archive or {}
    found = [(1.0, "plan", p["name"], p.get("role")) for e in plan for p in e.get("people") or []]
    found += [(0.8, d["name"], r["name"], r["role"]) for d in docs for r in d.get("roles") or []]
    found += [(0.9 if p.get("role") else 0.6, "recordings", n, p.get("role")) for n, p in (library or {}).items()]
    found += [(0.7 if v["role"] == "host" else 0.5, d["name"], v["name"], "host" if v["role"] == "host" else "voice")
              for d in docs for v in (d.get("setup") or {}).get("voices") or [] if v["share"] >= 0.05]
    found += [(0.6, "folders", o["person"], None) for o in (index.get("folders") or {}).values()]  # "Skripte Person B"
    people: dict[str, dict] = {}
    conflicts = []
    for conf, src, name, role in sorted(found, key=lambda f: -f[0]):
        known = people.get(name)
        if not known:
            people[name] = {"role": role, "source": src, "confidence": conf}
        elif not known["role"] and role:
            known.update(role=role)
        elif known["source"] == "plan" and role not in (None, "voice", known["role"]) and src != "plan":
            conflicts.append({"code": "plan_conflict", "key": f"role {name} {role}", "name": name, "plan": known["role"],
                              "seen": role, "source": src})  # the plan stays right; flagged once
    for n, home in (index.get("homes") or {}).items():
        if n in people:
            people[n]["home"] = home  # from the scripts ("Kim aus Leipzig")
    places = {e["location"]: {"source": "plan", "confidence": 1.0} for e in plan if e.get("location")}
    for d in docs:
        for pl in d.get("places") or []:
            places.setdefault(pl, {"source": d["name"], "confidence": 0.8})
    codes = Counter(c for x in [d["name"] for d in docs] + [a.get("display_name") or "" for a in archive.values()]
                    if (c := (parse_name(Path(x).name)["code"] or "").split(" ")[0]))
    name = {"name": codes.most_common(1)[0][0], "source": "file names", "confidence": 0.7} if codes else None

    recorded = sorted((a for a in archive.values() if a.get("recorded_at")), key=lambda a: a["recorded_at"])
    picked = {a.get("plan") for a in archive.values()}  # plan entries a mail reply assigned recordings to
    timeline = [{"date": e["date"], "time": e.get("time"), "status": "recorded" if label(e) in picked or any(
                     a["recorded_at"][:10] == e["date"] and _gap(e, a["recorded_at"]) <= 180 for a in recorded) else "planned",
                 "people": [p["name"] for p in e.get("people") or []], "location": e.get("location"), "source": "plan"}
                for e in plan]
    sessions: dict[str, dict] = {}
    for a in recorded:
        s = sessions.setdefault(a.get("session") or a["recorded_at"], {"date": a["recorded_at"][:10], "status": "recorded",
                                                                        "people": [], "script": a.get("script"), "source": "recordings"})
        s["people"] = sorted(set(s["people"]) | set(a.get("people") or []))
    timeline = sorted(timeline + list(sessions.values()), key=lambda t: (t["date"], t.get("time") or ""))

    # copies of one script (one per person) count as one: a take of any copy is a take of the script
    family = {c["name"]: f for f in index.get("families") or [] for c in f["copies"]}
    scripts, open_points = [], []
    for d in docs:
        setup = d.get("setup")
        fam = family.get(d["name"])
        if not setup or (fam and fam["copies"][0]["name"] != d["name"]):
            continue
        stem = Path(d["name"]).stem.lower()
        stems = {Path(c["name"]).stem.lower() for c in fam["copies"]} if fam else {stem}
        takes = [a for a in archive.values() if Path(a.get("script") or "").stem.lower() in stems]
        heard = {p for a in takes for p in a.get("people") or []}
        spoken = set(re.findall(r"[a-zäöüß]{4,}", " ".join(a.get("transcript") or "" for a in takes).lower()))
        expected = [v for v in setup["voices"] if v["share"] >= 0.05]
        missing = [v for v in expected if heard and v["name"] not in heard]  # nobody named yet: no claim
        silent = [s["title"] for s in setup.get("sections") or []
                  if spoken and sum(w in spoken for w in s["words"]) < len(s["words"]) / 2]
        scripts.append({"script": d["name"], "takes": len(takes), "missing_voices": [v["name"] for v in missing],
                        "missing_sections": silent, "ready": setup.get("ready"),
                        "versions": [dict(c, role=people.get(c["owner"] or "", {}).get("role")) for c in fam["copies"]] if fam else []})
        script = Path(d["name"]).name
        if not takes and setup.get("ready"):
            open_points.append({"code": "script_not_recorded", "key": f"take {stem}", "script": script})
        open_points += [{"code": "script_missing_voice", "key": f"voice {stem} {v['name']}", "script": script,
                         "name": v["name"], "role": people.get(v["name"], {}).get("role") or v["role"]} for v in missing]
        open_points += [{"code": "script_missing_section", "key": f"section {stem} {t}", "script": script, "section": t}
                        for t in silent]
    # undated interview entries host + guest, so "Interview Kim" finds its people without a plan
    host = next((n for n, p in people.items() if p["role"] == "host"), None)
    entries = [{"date": None, "time": None, "location": None, "planned_tracks": None, "device": None, "kind": "interview",
                "people": [{"name": host, "role": "host"}, {"name": n, "role": p["role"]}], "source": p["source"],
                "confidence": p["confidence"]}
               for n, p in people.items() if host and p["role"] in ("guest", "protagonist") and p["source"] != "plan"]
    return {"name": name, "people": people, "places": places, "timeline": timeline, "scripts": scripts,
            "entries": entries, "open": conflicts + open_points}


def open_points(memory: dict, told: set[str], limit: int = 3) -> list[dict]:
    """At most `limit` points for the update mail's check list, each only once (told = keys already in a mail)."""
    return [p for p in memory.get("open") or [] if p["key"] not in told][:limit]
