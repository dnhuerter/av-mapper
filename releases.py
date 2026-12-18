"""Production plan from real releases: the show's public podcast feed says when each episode came out.

plan(cache)  -> {"every": 14, "weekday": 4, "released": [...], "next": [{"episode", "release", "recording", "script", "cut"}]}
                or None without a feed. The rhythm (e.g. every 2 weeks on Fridays) comes from the latest season's releases,
                the deadlines from the lead times before each release.
answer(p, question, lang) -> a short reply for Recall ("wann muss der nächste Schnitt stehen?", "Produktionsplan"), or "".

Local config only (avmapper.local.json or environment), never in the repo:
  AVMAPPER_FEED_URL   RSS feed of the show, or its Apple Podcasts page (the feed is looked up)
  AVMAPPER_LEAD_DAYS  days before release for script, recording, final cut; default "21,14,7"
python3 releases.py   prints the plan
"""
from __future__ import annotations

import json
import os
import re
import statistics
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
STEPS = ("script", "recording", "cut")  # the script comes before its recording


def _config(name: str, default: str = "") -> str:
    """Environment first, else avmapper.local.json (like the mail language), so every launchd job sees the same feed."""
    if os.environ.get(name):
        return os.environ[name]
    config = os.environ.get("AVMAPPER_CONFIG_FILE") or Path(__file__).resolve().parent / "avmapper.local.json"
    try:
        return json.loads(Path(config).read_text(encoding="utf-8")).get(name) or default
    except (OSError, ValueError, AttributeError):
        return default


def lead_days() -> dict:
    days = [int(d) for d in re.findall(r"\d+", _config("AVMAPPER_LEAD_DAYS", "21,14,7"))]
    return dict(zip(STEPS, days + [21, 14, 7][len(days):]))


def feed_url(url: str) -> str:
    """An Apple Podcasts page has no dates itself: its feed comes from Apple's public lookup."""
    m = re.search(r"podcasts\.apple\.com/.*\bid(\d+)", url)
    if not m:
        return url
    with urllib.request.urlopen(f"https://itunes.apple.com/lookup?id={m[1]}&entity=podcast", timeout=20) as r:
        return json.load(r)["results"][0]["feedUrl"]


TITLE = re.compile(r"\bS(?:taffel|eason)?\s*0*(\d+)\s*[,/·-]?\s*(?:E|Folge|Episode|Ep\.?)\s*0*(\d+)|\b(?:Staffel|Season)\s*0*(\d+)", re.I)


def releases(xml: str) -> list[dict]:
    """Episodes of the latest season, oldest first: {date, season, episode}, episode counted within the season.
    Many feeds number all episodes in a row (itunes:episode 45), so that number is never the episode of the season.
    Season from itunes:season, else the title ("S5E4", "Staffel 5"); without either, a pause longer than the
    rhythm starts a new season and its number stays unknown."""
    out = []
    for item in ET.fromstring(xml).iter("item"):
        try:
            day = parsedate_to_datetime(item.findtext("pubDate") or "").date()
        except (TypeError, ValueError):
            continue
        tag = (item.findtext(ITUNES + "season") or "").strip()
        m = TITLE.search(item.findtext("title") or "")
        season = int(tag) if tag.isdigit() else int(m[1] or m[3]) if m else None
        if (item.findtext(ITUNES + "episodeType") or "full") == "full":  # trailers and bonus episodes don't set the rhythm
            out.append({"date": day.isoformat(), "season": season, "in_title": int(m[2]) if m and m[2] else None})
    out.sort(key=lambda r: r["date"])
    if out and out[-1]["season"] is not None:
        out = [r for r in out if r["season"] == out[-1]["season"]]
    else:  # no season anywhere: the latest run of releases without a long pause
        ds = [date.fromisoformat(r["date"]) for r in out]
        gap = (ds[-1] - ds[-2]).days if len(ds) > 1 else 0
        k = len(out) - 1
        while k > 0 and (ds[k] - ds[k - 1]).days <= gap * 1.5:
            k -= 1
        out = out[k:]
    for i, r in enumerate(out, 1):
        r["episode"] = r.pop("in_title") or i
    return out


def rhythm(days: list[str]) -> int | None:
    """Days between releases: the median of the last gaps, so one late episode doesn't move the plan."""
    ds = [date.fromisoformat(d) for d in days[-5:]]
    gaps = [(b - a).days for a, b in zip(ds, ds[1:])]
    return round(statistics.median(gaps)) if gaps else None


def make_plan(released: list[dict], today: date, lead: dict, count: int = 3) -> dict | None:
    every = rhythm([r["date"] for r in released])
    if not every:
        return None
    last = released[-1]
    nxt, day, n = [], date.fromisoformat(last["date"]), last["episode"]
    while len(nxt) < count:
        day, n = day + timedelta(days=every), n + 1
        if day > today:
            nxt.append({"episode": n, "season": last["season"], "release": day.isoformat(),
                        **{s: (day - timedelta(days=lead[s])).isoformat() for s in STEPS}})
    return {"every": every, "weekday": date.fromisoformat(last["date"]).weekday(), "released": released, "next": nxt}


def plan(cache: Path, today: date | None = None, fetch: bool = True) -> dict | None:
    """Plan from the feed; offline (or fetch=False), from the last feed saved in the cache."""
    url, saved = _config("AVMAPPER_FEED_URL"), cache / "feed.xml"
    if not url:
        return None
    try:
        if not fetch:
            raise OSError("not fetched")
        with urllib.request.urlopen(feed_url(url), timeout=20) as r:
            xml = r.read().decode("utf-8", "replace")
        cache.mkdir(parents=True, exist_ok=True)
        saved.write_text(xml, encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - no network must not stop the nightly run
        if fetch:
            print(f"Note: feed not reachable ({e!r}), using the last saved one.")
        if not saved.exists():
            return None
        xml = saved.read_text(encoding="utf-8")
    return make_plan(releases(xml), today or date.today(), lead_days())


def events(p: dict | None, today: date | None = None) -> list[dict]:
    """Planned dates from today on, for the timeline page: {at, step, episode}."""
    today = (today or date.today()).isoformat()
    return [{"at": e[s], "step": s, "episode": e["episode"]} for e in (p or {}).get("next", [])
            for s in (*STEPS, "release") if e[s] >= today]


ASK = re.compile(r"produktionsplan|production plan|deadline|spätestens|latest|release|erschein|veröffentlich|"
                 r"nächste[nrs]? (folge|episode|schnitt|aufnahme|skript)|next (episode|cut|edit|recording|script)", re.I)
WHICH = {"cut": r"schnitt|\bcut|\bedit|final", "script": r"skript|script", "recording": r"aufnahme|aufnehmen|record"}
WORDS = {"de": {"day": "Mo Di Mi Do Fr Sa So".split(), "recording": "Die Aufnahme", "script": "Das Skript", "cut": "Der Schnitt",
                "today": " Das ist heute.", "past": " Der Termin ist schon vorbei.", "ep": "Folge",
                "rhythm": "Laut Feed erscheint alle {w} Tage eine Folge, zuletzt {ep} am {last}",
                "weekly": "Laut Feed erscheint {n} {day} eine Folge, zuletzt {ep} am {last}",
                "due": "{step} für {ep} (Release {rel}) muss spätestens {when} stehen.",
                "line": "{ep}: Release {rel} · Skript bis {script} · Aufnahme bis {recording} · Schnitt bis {cut}",
                "every": {7: "jede Woche", 14: "alle 2 Wochen", 21: "alle 3 Wochen", 28: "alle 4 Wochen"},
                "days": "montags dienstags mittwochs donnerstags freitags samstags sonntags".split()},
         "en": {"day": "Mon Tue Wed Thu Fri Sat Sun".split(), "recording": "recording", "script": "script", "cut": "final cut",
                "today": " That is today.", "past": " That date has passed.", "ep": "episode",
                "rhythm": "The feed shows an episode every {w} days, last {ep} on {last}",
                "weekly": "The feed shows an episode {n} {day}, last {ep} on {last}",
                "due": "The {step} for {ep} (release {rel}) is due {when}.",
                "line": "{ep}: release {rel} · script {script} · recording {recording} · final cut {cut}",
                "every": {7: "every week on", 14: "every 2 weeks on", 21: "every 3 weeks on", 28: "every 4 weeks on"},
                "days": "Mondays Tuesdays Wednesdays Thursdays Fridays Saturdays Sundays".split()}}


def answer(p: dict | None, question: str, lang: str = "en", today: date | None = None) -> str:
    """"Wann muss der nächste Schnitt stehen?" -> that one deadline; "Produktionsplan" -> the next releases in one line each."""
    if not p or not ASK.search(question):
        return ""
    t, today = WORDS.get(lang, WORDS["en"]), today or date.today()
    fmt = lambda d: (f"{t['day'][date.fromisoformat(d).weekday()]} {d[8:10]}.{d[5:7]}." if lang == "de"  # noqa: E731
                     else f"{t['day'][date.fromisoformat(d).weekday()]} {d[5:7]}/{d[8:10]}")
    ep = lambda e: (f"S{e['season']}E{e['episode']}" if e.get("season") else f"{t['ep']} {e['episode']}")  # noqa: E731
    last = p["released"][-1]
    every = t["every"].get(p["every"])
    head = (t["weekly"].format(n=every, day=t["days"][p["weekday"]], ep=ep(last), last=fmt(last["date"]))
            if every else t["rhythm"].format(w=p["every"], ep=ep(last), last=fmt(last["date"])))
    head += "" if head.endswith(".") else "."  # a German date already ends with its dot
    step = next((s for s, rx in WHICH.items() if re.search(rx, question, re.I)), None)
    if step and not re.search(r"produktionsplan|production plan", question, re.I):
        e = next((e for e in p["next"] if e[step] >= today.isoformat()), p["next"][0])  # the next one still to do
        extra = t["today"] if e[step] == today.isoformat() else t["past"] if e[step] < today.isoformat() else ""
        return f"{t['due'].format(step=t[step], ep=ep(e), rel=fmt(e['release']), when=fmt(e[step]))}{extra} {head}\n\n"
    lines = [t["line"].format(ep=ep(e), rel=fmt(e["release"]), **{s: fmt(e[s]) for s in STEPS}) for e in p["next"]]
    return head + "\n" + "\n".join(lines) + "\n\n"


if __name__ == "__main__":
    import sys
    p = plan(Path(_config("AVMAPPER_CACHE_DIR") or Path(__file__).resolve().parent / ".cache"))
    print(answer(p, " ".join(sys.argv[1:]) or "Produktionsplan", _config("AVMAPPER_MAIL_LANG", "en")) or "No feed (AVMAPPER_FEED_URL) set.")
