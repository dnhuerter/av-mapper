"""Check list: the few questions whose answers teach avmapper the most, and the replies that answer them.

Every question gets an id (Q12). The update mail shows at most three, the ones that settle the most
recordings; the rest wait silently in .cache/questions.json. A reply such as "Q12 yes", "Q13 that's Person X"
or "Q14 2" assigns the recording, teaches the project memory (voices.json) and checks the other open
questions against what was just learned. Unclear replies are asked back, never guessed."""
from __future__ import annotations

import html
import json
import re
from datetime import date
from pathlib import Path

from storage import atomic_text

from detection import VOICE_MATCH, _sim, exclude, learn, remember, who

ASKED = ("memory_guess", "plan_ambiguous")  # heads-up codes that are questions, they move into the check list
LIMIT = 3  # more is more work than use

TEXT = {
    "en": {"head": "Check list", "intro": "Three answers that help avmapper the most. Reply e.g. “{id} yes” or “{id} that's Person X”.",
           "who": "{name}: who is speaking here?", "new": "new", "unsure": "unsure", "missing": "missing",
           "settles": "settles {n} recordings", "settles_one": "settles this recording",
           "thanks": "Thanks, noted:", "assigned": "{id}: “{file}” is {name}.", "options_set": "{id}: “{file}” is {option}.",
           "dismissed": "{id}: not {name}, the recording stays open.", "also": "{id}: “{file}” sounds like {name} too, assigned.",
           "unclear": "{id}: I did not get that. Please reply with “{id} yes”, “{id} no” or “{id} that's Person X”.",
           "unclear_option": "{id}: which one? Please reply with the number: {options}.",
           "which": "Which question is this about? Please start with its number, e.g. “{ids} yes”.",
           "unknown": "{id}: this question is already answered or unknown."},
    "de": {"head": "Prüfliste", "intro": "Drei Antworten, die avmapper am meisten weiterbringen. Antworte z. B. „{id} ja“ oder „{id} das ist Person X“.",
           "who": "{name}: wer spricht hier?", "new": "neu", "unsure": "unsicher", "missing": "fehlt",
           "settles": "klärt {n} Aufnahmen", "settles_one": "klärt diese Aufnahme",
           "thanks": "Danke, notiert:", "assigned": "{id}: „{file}“ ist {name}.", "options_set": "{id}: „{file}“ ist {option}.",
           "dismissed": "{id}: nicht {name}, die Aufnahme bleibt offen.", "also": "{id}: „{file}“ klingt auch nach {name}, zugeordnet.",
           "unclear": "{id}: Das habe ich nicht verstanden. Bitte antworte mit „{id} ja“, „{id} nein“ oder „{id} das ist Person X“.",
           "unclear_option": "{id}: Welche? Bitte antworte mit der Nummer: {options}.",
           "which": "Um welche Frage geht es? Bitte beginne mit ihrer Nummer, z. B. „{ids} ja“.",
           "unknown": "{id}: Diese Frage ist schon beantwortet oder unbekannt."},
}
YES = re.compile(r"^(ja|yes|jep|jo|yep|y|stimmt|richtig|genau|correct|right|ok|okay)\b", re.I)
NO = re.compile(r"^(nein|no|nope|n|falsch|wrong|stimmt nicht)\b[\s,.:;!-]*", re.I)
NAME = re.compile(r"^(?:das ist|das war|es ist|es war|ist|war|that's|that is|it's|it is|this is|it was)\s+(.+)$", re.I)
QID = re.compile(r"\bQ(\d+)\b", re.I)
WEEKDAYS = ("montag|monday", "dienstag|tuesday", "mittwoch|wednesday", "donnerstag|thursday", "freitag|friday",
            "samstag|saturday", "sonntag|sunday")


def load(cache: Path) -> dict:
    """Open questions of one archive (private, local only, gitignored with the rest of .cache)."""
    f = Path(cache) / "questions.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(cache: Path, store: dict) -> None:
    Path(cache).mkdir(parents=True, exist_ok=True)
    atomic_text(Path(cache) / "questions.json", json.dumps(store, ensure_ascii=False))


def _rep(rep: dict) -> dict:
    """The part of a report the project memory learns from: main voice, device, setting."""
    return {"_voices": (rep.get("_voices") or [])[:1], "device_group": rep.get("device_group"),
            "source_type": rep.get("source_type"), "room": {"place": (rep.get("room") or {}).get("place")}}


def collect(processed: list[dict]) -> list[dict]:
    """Take the questions out of the heads-ups of this run (they go to the check list instead), and ask who is
    speaking on speech tracks nobody could name. processed: check_new_recordings items with report and original."""
    out = []
    for p in processed:
        rep = p["report"]
        qs = [x for x in rep.get("tips") or [] if x["code"] in ASKED]
        rep["tips"] = [x for x in rep.get("tips") or [] if x["code"] not in ASKED]
        if not qs and rep.get("content") == "speech" and rep.get("speakers") and not rep["speakers"][0].get("name") \
                and not rep.get("script"):
            qs = [{"code": "who"}]
        files = [str(o["original"]) for o in processed
                 if (o["report"].get("session") or {}).get("id") == (rep.get("session") or {}).get("id")] \
            if rep.get("session") else [str(p["original"])]
        for x in qs:
            out.append(dict(x, original=str(p["original"]), files=files if x["code"] == "plan_ambiguous" else [str(p["original"])],
                            rep=_rep(rep), people=x.get("people")))
    return out


def settles(q: dict, others: list[dict], archive: dict, devices: bool = True) -> set[str]:
    """Recordings one answer settles: its own tracks, plus open questions with the same voice and unassigned
    recordings from the same device, which the learned voice and device profile will likely settle too."""
    vec = ((q.get("rep") or {}).get("_voices") or [{}])[0].get("vec")
    dev = (q.get("rep") or {}).get("device_group") or (q.get("rep") or {}).get("source_type")
    out = set(q["files"]) | {o["original"] for o in others if vec and o["code"] != "plan_ambiguous"
                             and ((o.get("rep") or {}).get("_voices") or [{}])[0].get("vec")
                             and _sim(vec, o["rep"]["_voices"][0]["vec"]) >= VOICE_MATCH}
    if devices and q["code"] != "plan_ambiguous" and dev:  # a learned device habit helps the unassigned ones from that device
        out |= {k for k, a in archive.items() if a.get("unassigned") and dev in (a.get("device"), a.get("source"))}
    return out


def pick(store: dict, new: list[dict], archive: dict, n: int = LIMIT) -> list[dict]:
    """File the new questions under ids, then the n not yet asked ones that settle the most, leaving out
    those another chosen answer settles anyway. They count as asked."""
    for q in new:
        store["next"] = store.get("next", 0) + 1
        store.setdefault("open", {})[f"Q{store['next']}"] = q
    opened = [dict(q, id=k) for k, q in store.get("open", {}).items() if not q.get("asked")]
    for q in opened:
        q["settles"] = settles(q, opened, archive)
    top, covered = [], set()
    for q in sorted(opened, key=lambda q: -len(q["settles"])):
        if len(top) < n and q["original"] not in covered:
            q["impact"] = len(q.pop("settles") - covered)
            covered |= settles(q, opened, archive, devices=False)  # same voice: that answer settles it, no need to ask
            top.append(q)
    for q in top:
        store["open"][q["id"]].update(asked=date.today().isoformat(), impact=q["impact"])
    return top


def _name(q: dict, archive: dict) -> str:
    return (archive.get(q["original"]) or {}).get("display_name") or q["original"].rsplit("/", 1)[-1]


def line(q: dict, archive: dict, lang: str) -> str:
    """The question in words, with the text of the old heads-up where there was one."""
    from report_mail import TEXT as MAIL, _fmt
    t = TEXT[lang]
    if q["code"] == "who":
        story = (archive.get(q["original"]) or {}).get("story")
        return t["who"].format(name=f"“{_name(q, archive)}”") + (f" {story}" if story else "")
    options = [f"{i}) {o}" for i, o in enumerate(q.get("options") or [], 1)]
    text = _fmt(MAIL[lang]["tips"][q["code"]], dict(q, options=options) if options else q)
    return f"“{_name(q, archive)}”: {text[0].upper()}{text[1:]}"


def counts(processed: list[dict], store: dict, missing: int) -> dict:
    """The three figures of the check list picture: new tracks, unsure (all open questions), missing."""
    return {"new": len(processed), "unsure": len(store.get("open", {})), "missing": missing}


def checklist_text(qs: list[dict], figures: dict, archive: dict, lang: str) -> str:
    t = TEXT[lang]
    if not qs:
        return ""
    out = [f"{t['head']} · {figures['new']} {t['new']} · {figures['unsure']} {t['unsure']} · {figures['missing']} {t['missing']}",
           t["intro"].format(id=qs[0]["id"])]
    out += [f"{q['id']}  {line(q, archive, lang)}" for q in qs]
    return "\n".join(out)


def checklist_html(qs: list[dict], figures: dict, archive: dict, lang: str) -> str:
    """Calm block for the HTML mail: one thin bar new / unsure / missing, then the questions as numbered rows.
    Tables and inline styles only, so mail clients keep it."""
    t, e = TEXT[lang], html.escape
    if not qs:
        return ""
    colours = {"new": "#141413", "unsure": "#c0633c", "missing": "#d8d3c6"}
    total = sum(figures.values()) or 1
    bar = "".join(f'<td width="{max(2, round(100 * v / total))}%" style="height:8px;background:{colours[k]};'
                  f'font-size:0;line-height:0">&nbsp;</td>' for k, v in figures.items() if v)
    legend = "".join(f'<td style="padding:8px 18px 0 0;font-size:13px;color:#6b675e;white-space:nowrap">'
                     f'<span style="display:inline-block;width:8px;height:8px;border-radius:4px;background:{colours[k]};'
                     f'margin-right:6px"></span>{v} {e(t[k])}</td>' for k, v in figures.items())
    rows = "".join(
        f'<tr><td style="padding:14px 14px 14px 0;vertical-align:top;font:13px Menlo,\'SF Mono\',monospace;color:#c0633c;'
        f'white-space:nowrap">{e(q["id"])}</td><td style="padding:14px 0;vertical-align:top;border-top:1px solid #e3dfd4">'
        f'{e(line(q, archive, lang))}<div style="font-size:13px;color:#6b675e;margin-top:4px">'
        f'{e(t["settles"].format(n=q["impact"]) if q["impact"] > 1 else t["settles_one"])}</div></td></tr>' for q in qs)
    return (f'<h2 style="font:400 22px/1.2 Georgia,serif;margin:8px 0 14px">{e(t["head"])}</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-radius:4px;'
            f'overflow:hidden"><tr>{bar}</tr></table>'
            f'<table role="presentation" cellpadding="0" cellspacing="0"><tr>{legend}</tr></table>'
            f'<p style="margin:18px 0 4px;color:#6b675e;font-size:14px">{e(t["intro"].format(id=qs[0]["id"]))}</p>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table>'
            '<hr style="border:0;border-top:1px solid #e3dfd4;margin:12px 0 28px">')


def _assign(store: dict, qid: str, name: str, archive: dict, library: dict, t: dict, done: list[str],
            follow: bool = False) -> None:
    """One certain answer: the recording gets the person, the memory learns voice and habits,
    then every other open question that now sounds like that person is settled too."""
    q = store["open"].pop(qid)
    rep, shown = q.get("rep") or {}, _name(q, archive)
    if (rep.get("_voices") or [{}])[0].get("vec"):
        learn(library, name, rep["_voices"][0]["vec"])
    remember(library, {"name": name, "role": (library.get(name) or {}).get("role")}, rep)
    for k in q["files"]:
        if a := archive.get(k):
            a["people"] = sorted(set(a.get("people") or []) | {name})
            a["unassigned"] = False
            if not (a.get("display_name") or "").startswith(name):
                a["display_name"] = f"{name}, {a.get('display_name') or ''}".rstrip(", ")
    done.append(t["also" if follow else "assigned"].format(id=qid, file=shown, name=name))
    for oid, o in list(store["open"].items()):
        vec = ((o.get("rep") or {}).get("_voices") or [{}])[0].get("vec")
        if oid in store["open"] and o["code"] != "plan_ambiguous" and vec and who(vec, library) == name:
            _assign(store, oid, name, archive, library, t, done, follow=True)


def _rule_out(store: dict, q: dict, library: dict) -> None:
    """A "no" is learned: the guessed person is ruled out for this voice, and open guesses of the same
    person for the same voice are dropped, so the question never comes back."""
    vec = ((q.get("rep") or {}).get("_voices") or [{}])[0].get("vec")
    if not vec:
        return  # shortcut: without a voice sample only this one question is dropped
    exclude(library, q["name"], vec)
    for oid, o in list(store.get("open", {}).items()):
        ov = ((o.get("rep") or {}).get("_voices") or [{}])[0].get("vec")
        if o["code"] == "memory_guess" and o.get("name") == q["name"] and ov and _sim(vec, ov) >= VOICE_MATCH:
            store["open"].pop(oid)


def _option(q: dict, answer: str) -> int | None:
    """Index of the plan option an answer means: its number, or a date, weekday or name that fits only one."""
    opts, low = q.get("options") or [], answer.lower()
    if m := re.match(r"^\(?(\d)\)?(?:[\s.,]|$)", answer):
        return int(m.group(1)) - 1 if 1 <= int(m.group(1)) <= len(opts) else None

    def fits(o: str) -> bool:
        day = re.match(r"\d{4}-\d{2}-\d{2}", o)
        weekday = day and re.search(rf"\b({WEEKDAYS[date.fromisoformat(day.group()).weekday()]})\b", low)
        return bool(weekday or (day and day.group() in low)
                    or any(re.search(rf"\b{re.escape(w)}\b", low) for w in re.findall(r"[^\W\d_]{3,}", o.lower())))
    hits = [i for i, o in enumerate(opts) if fits(o)]
    return hits[0] if len(hits) == 1 else None


def answer(store: dict, qid: str, text: str, archive: dict, library: dict, lang: str) -> tuple[str, bool]:
    """Apply one answer. Returns the reply line and whether it was understood."""
    t, q = TEXT[lang], store.get("open", {}).get(qid)
    text = text.strip(" :,.-–")
    if not q:
        return t["unknown"].format(id=qid), False
    if q["code"] == "plan_ambiguous":
        i = _option(q, text)
        if i is None:
            return t["unclear_option"].format(id=qid, options="; ".join(f"{n}) {o}" for n, o in enumerate(q["options"], 1))), False
        option, people = q["options"][i], (q.get("people") or [None] * len(q["options"]))[i] or []
        store["open"].pop(qid)
        for k in q["files"]:
            if a := archive.get(k):
                a.update(plan=option, unassigned=False, people=sorted(set(a.get("people") or []) | set(people)))
        return t["options_set"].format(id=qid, file=_name(q, archive), option=option), True
    rest = NO.sub("", text, count=1) if NO.match(text) else None
    if q["code"] == "memory_guess" and YES.match(text):
        name = q["name"]
    elif m := NAME.match((rest if rest is not None else text).strip()):
        name = m.group(1)
    elif rest is not None and q["code"] == "memory_guess" and not rest.strip():
        store["open"].pop(qid)
        _rule_out(store, q, library)
        return t["dismissed"].format(id=qid, name=q["name"]), True
    elif rest is not None and len(rest.split()) <= 3 and rest[:1].isupper():  # "nein, Person Y"
        name = rest
    elif q["code"] == "who" and 0 < len(text.split()) <= 3 and text[:1].isupper() and not YES.match(text):
        name = text  # "Q14 Person X"
    else:
        return t["unclear"].format(id=qid), False
    name = re.split(r"[.,;!?\n]", name)[0].strip()
    if not name or len(name.split()) > 3:
        return t["unclear"].format(id=qid), False
    done: list[str] = []
    _assign(store, qid, name, archive, library, t, done)
    if q["code"] == "memory_guess" and name != q["name"]:  # "nein, Person Y": Y it is, and never X for this voice
        _rule_out(store, q, library)
    return "\n".join(done), True


def reply(store: dict, new_text: str, quoted: str, archive: dict, library: dict, lang: str) -> str | None:
    """Answer a reply to the update mail if it answers check list questions, else None (then it is a Recall search).
    new_text: the reply's own words, quoted: the whole mail including the quoted update mail."""
    t = TEXT[lang]
    parts = QID.split(new_text)
    if len(parts) > 1:  # "Q12 yes Q13 that's Person X": text after each id belongs to it
        pairs = [(f"Q{parts[i]}", parts[i + 1]) for i in range(1, len(parts), 2)]
    else:
        asked = list(dict.fromkeys(f"Q{n}" for n in QID.findall(quoted)))
        if not (YES.match(new_text.strip()) or NO.match(new_text.strip()) or NAME.match(new_text.strip())
                or re.match(r"^\(?\d\)?$", new_text.strip())):
            return None
        if len(asked) != 1:
            return t["which"].format(ids=asked[0] if asked else "Q1") if asked else None
        pairs = [(asked[0], new_text)]
    lines = [answer(store, qid.upper(), a, archive, library, lang) for qid, a in pairs]
    ok = [s for s, good in lines if good]
    return "\n".join(([t["thanks"]] + ok if ok else []) + [s for s, good in lines if not good])
