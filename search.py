"""Recall: find recordings in everyday language, e.g. "where is the voice memo of Person A in the car".

search(archive, question) -> hits with the path of the untouched original, ranked by how many words they match.
Person, place, source and transcript all count: every track carries describing words (tags) in English and German.

python3 search.py "memo Person A car"   prints the hits (also: the "Search recordings.command" double-click script)
python3 search.py --mail                answers replies to the update mail with the hits (run every few minutes by launchd),
                                        for shared projects (shares.py) from that project's own index only
"""
from __future__ import annotations

import copy
import email
import fcntl
import imaplib
import json
import os
import re
import sys
from email.header import decode_header, make_header
from email.utils import parseaddr
from pathlib import Path

import recall_delivery
from storage import atomic_text, index_lock
from report_mail import LANG

ARCHIVE_INDEX = Path(__file__).resolve().parent / ".cache" / "archive_index.json"
IMAP_SERVER = os.environ.get("AVMAPPER_IMAP_SERVER", "imap.gmail.com")
ANSWER_HEAD = "Recall"  # every answer starts with it, so our own answer landing in the inbox is never answered again
RECALL = {
    "en": {"footer": "Recall: looking for a recording or have a question? Just reply to this email.",
           "none": "Recall: nothing in the archive matches „{q}“ yet.",
           "found": "Recall: here is what I found for „{q}“.", "close": " Nothing matches every word, these come closest.",
           "undated": "no date", "offline": "on the external drive „{drive}“, not connected right now",
           "request": "That is a job I can't do by mail yet. I can find recordings and tell you where each "
                      "episode stands or when the next cut is due, e.g. „which episodes are mastered?“"},
    "de": {"footer": "Recall: Du suchst eine Aufnahme oder hast eine Frage? Antworte einfach auf diese Mail.",
           "none": "Recall: Zu „{q}“ habe ich im Archiv noch nichts gefunden.",
           "found": "Recall: Das habe ich zu „{q}“ gefunden.", "close": " Nichts passt zu allen Wörtern, das hier kommt am nächsten.",
           "undated": "ohne Datum", "offline": "auf der externen Platte „{drive}“, gerade nicht angeschlossen",
           "request": "Diesen Auftrag kann ich per Mail noch nicht erledigen. Ich kann dir Aufnahmen suchen und "
                      "sagen, wo jede Folge steht und wann der nächste Schnitt fällig ist, z. B. „Welche Folgen sind gemastert?“"},
}
FOOTER = RECALL.get(LANG, RECALL["en"])["footer"]
# a job ("make me a plan") or a question about the state of the work, not a search for recordings
REQUEST = re.compile(r"\b(erstell|mach|schreib|plan(e|st)?\b|baue?|create|make|write|build|draft)", re.I)
FIND = re.compile(r"\b(wo\b|find|such|zeig|where|search|show|gibt es)", re.I)

# Filler words of a question; everything else must match. English and German, since replies come in both.
STOP = set("""where find finde found is are the a an of with from in on at by to my me show give which what when was were
recording recordings take takes file files please can could i do does there any
wo ich die der das den dem des ein eine einer einen eines aufnahme aufnahmen datei dateien von vom im in am an auf
mit aus bei zu zum zur mein meine mir mich zeig zeige gib bitte kann könnte gibt es ist sind war welche welcher
welches wann was hat haben und oder noch mal""".split())

SOURCE = {"voice_memo": "memo voice memo sprachmemo phone handy smartphone",
          "messenger": "memo messenger voice message sprachnachricht whatsapp signal telegram phone handy smartphone",
          "field_recorder": "field recorder feldrekorder feldaufnahme", "studio": "studio",
          "remote": "remote call online", "camera": "camera kamera video"}
PLACE = {"small_room": "indoors inside drinnen room raum", "hall": "indoors inside drinnen hall halle saal",
         "public_space": "indoors inside drinnen public öffentlich",
         "outdoors_urban": "outdoors outside draußen street straße city stadt",
         "outdoors_nature": "outdoors outside draußen nature natur forest wald park"}
KIND = {"memo": SOURCE["voice_memo"], "interview": "interview gespräch", "ambience": "ambience atmo atmosphäre",
        "field": SOURCE["field_recorder"], "studio": "studio"}
# shortcut: car only from PANNs sound labels (engine, vehicle); a quiet parked car is missed, add a scene class later
CAR = re.compile(r"\b(car|vehicle|engine|motor)", re.I)


def tags(a: dict) -> str:
    """Describing words for one archive entry, from what detection found."""
    sounds = [s[0] if isinstance(s, (list, tuple)) else s for s in a.get("sounds") or []]
    words = [KIND.get(a.get("kind"), ""), SOURCE.get(a.get("source"), ""), a.get("source_app") or "",
             " ".join(a.get("people") or []), " ".join(sounds),
             "car auto fahrt drive" if any(CAR.search(s) for s in sounds) else "",
             "outdoors outside draußen" if a.get("outdoors") else ""]
    words += [PLACE.get(p, "") for p in a.get("places") or []]
    return " ".join(w for w in words if w).lower()


def _norm(text: str) -> str:
    return " " + re.sub(r"[^\wäöüß]+", " ", text.lower()) + " "


def words(question: str) -> list[str]:
    return [w for w in re.findall(r"[\wäöüß]+", question.lower()) if w not in STOP]


def search(archive: dict, question: str, limit: int = 10) -> list[dict]:
    """Tracks that match the most question words, best first. A word matches the start of a word in name,
    tags, script or transcript ("memo" finds "memos")."""
    ws = words(question)
    hits = []
    for original, a in archive.items():
        meta = _norm(" ".join([a.get("display_name") or "", tags(a)]))
        hay = meta + _norm(" ".join([a.get("script") or "", a.get("transcript") or ""]))
        found = [w for w in ws if " " + w in hay]
        if found:
            hits.append({"name": a.get("display_name") or Path(original).name, "original": original,
                         "drive_link": a.get("drive_link"), "drive": a.get("drive"), "recorded_at": a.get("recorded_at"),
                         "matched": found, "all": len(found) == len(ws), "meta": sum(" " + w in meta for w in ws)})
    # most words first; then words in name and tags (person, place, source) over transcript words; then newest
    hits.sort(key=lambda h: h["recorded_at"] or "", reverse=True)
    hits.sort(key=lambda h: (-len(h["matched"]), -h["meta"]))
    return hits[:limit]


def answer_text(question: str, hits: list[dict], paths: bool = True, lang: str = LANG) -> str:
    """paths=False for shared projects: Drive links only, never paths on this Mac."""
    t = RECALL.get(lang, RECALL["en"])
    if not hits:
        return t["none"].format(q=question) + "\n"
    lines = [t["found"].format(q=question) + ("" if hits[0]["all"] else t["close"]), ""]
    for h in hits:
        when = h["recorded_at"]
        when = f"{when[8:10]}.{when[5:7]}.{when[:4]}" if when and lang == "de" else (when or t["undated"])[:10]
        import workspace
        ep = workspace.code(Path(h["original"]).name)  # tells apart tracks with the same display name
        lines.append(f"{h['name']}{' · ' + ep if ep else ''} ({when})")
        if paths and not h["drive_link"]:  # a Drive file's local copy is only avmapper's download cache: the link counts
            lines.append(h["original"])
        lines += [f"Link: {h['drive_link']}"] if h["drive_link"] else []  # the mail shows it as the word "Link"
        if paths and h.get("drive") and not Path(h["original"]).exists():
            lines.append(t["offline"].format(drive=h["drive"]))
        lines.append("")
    return "\n".join(lines)


def reply_text(archive: dict, question: str, cache: Path, paths: bool = True) -> str:
    """Where the work stands, or an honest "can't do that yet" for a job; recordings only when they are searched."""
    import releases  # deadlines from the release rhythm; the feed is the local show's, so never for shared projects
    if paths and releases.ASK.search(question) and (plan := releases.answer(releases.plan(cache), question, LANG)):
        return f"{ANSWER_HEAD}: " + plan
    # A shared cache created by an older version may still contain the operator's workspace.
    state = status(question, cache, archive) if paths else ""
    job = REQUEST.search(question)
    if FIND.search(question) or not (state or job):
        return state + answer_text(question, search(archive, question), paths=paths)
    return f"{ANSWER_HEAD}: " + state + (RECALL.get(LANG, RECALL["en"])["request"] + "\n" if job else "")


OPEN = re.compile(r"\b(unbearbeitet|ungeschnitten|offen|einzig|noch nicht|unedited|untouched|open|left|only)", re.I)
OPEN_TEXT = {"en": ("Still open, with no edit session yet: {open}.", "Everything else is in the edit or mastered: {done}.",
                    "Every recording is already in the edit or mastered."),
             "de": ("Noch offen, ohne Schnitt-Session: {open}.", "Alles andere liegt schon im Schnitt oder ist gemastert: {done}.",
                    "Alle Aufnahmen liegen schon im Schnitt oder sind gemastert.")}


def open_recordings(archive: dict, ws: dict, lang: str = LANG) -> str:
    """"Is this the only unedited recording?": each recording counts as done once its episode has a DAW session or a
    master in the editor's folder (workspace.py), else it is open."""
    import workspace
    eps = ws.get("episodes") or {}
    by_ep: dict[str, list[str]] = {}
    known = set(eps) | {c for o in archive if (c := workspace.code(Path(o).name))}
    for original, a in archive.items():
        ep = workspace.code(Path(original).name) or workspace.code(a.get("display_name") or "")
        if not ep and (m := re.search(r"(?<![a-z])e0*(\d{1,3})(?!\d)", Path(original).name, re.I)):
            same = [k for k in known if k.endswith(f"E{int(m[1])}")]  # "E05" without a season: the one known S?E5
            ep = same[0] if len(same) == 1 else None
        ep = ep or "?"
        by_ep.setdefault(ep, []).append(a.get("display_name") or Path(original).name)
    is_open = lambda ep: (eps.get(ep) or {}).get("status", "recorded") == "recorded"  # noqa: E731
    t = OPEN_TEXT.get(lang, OPEN_TEXT["en"])
    still = [f"{ep} ({', '.join(dict.fromkeys(names))})" if ep != "?" else ", ".join(names)
             for ep, names in sorted(by_ep.items()) if is_open(ep)]
    done = sorted(ep for ep in by_ep if ep != "?" and not is_open(ep))
    if not still:
        return t[2] + "\n\n"
    return t[0].format(open="; ".join(still)) + (" " + t[1].format(done=", ".join(done)) if done else "") + "\n\n"


def status(question: str, cache: Path = ARCHIVE_INDEX.parent, archive: dict | None = None) -> str:
    """"Is S5E1 mastered?": the episode's state in the editor's own folder (workspace.py), if the question names one."""
    index = cache / "project_index.json"
    ws = json.loads(index.read_text(encoding="utf-8")).get("workspace") if index.exists() else None
    if not ws:
        return ""
    import workspace
    if archive and OPEN.search(question) and not workspace.code(question):
        return open_recordings(archive, ws, LANG)
    return workspace.answer(ws, question, LANG)


def plain(msg) -> str:
    """The whole plain text of a mail, quoted update mail included."""
    part = next((p for p in msg.walk() if p.get_content_type() == "text/plain"), None)
    return (part.get_payload(decode=True) or b"").decode(part.get_content_charset() or "utf-8", "ignore") if part else ""


def question_of(msg) -> str:
    """The new text of a reply: plain-text lines above the quoted update mail."""
    out = []
    for line in plain(msg).splitlines():
        if line.startswith(">") or line.strip() == "--" or re.match(r"^(On|Am) .+(wrote|schrieb)", line.strip()):
            break
        out.append(line.strip())
    return " ".join(x for x in out if x)


def mine(msg, receiver: str, project: str | None, own: str = "") -> bool:
    """A reply belongs to one archive only: the sender must be exactly a receiver of it, and a shared project's
    tag must be in the subject. Replies to shared-project mails never reach the local archive.
    own: the local archive's own tag (AVMAPPER_PROJECT_NAME), so its tagged mails still count as local."""
    subject = str(make_header(decode_header(msg.get("Subject", "")))).replace("[avmapper", "[audiomap")  # mails sent before the rename
    tagged = "[audiomap · " in subject
    local = "audiomap" in subject and (not tagged or bool(own) and f"[audiomap · {own}]" in subject) \
        or bool(own) and f"({own}): " in subject  # "Show Title (TAG): ..." with AVMAPPER_PROJECT_TITLE set
    return (parseaddr(msg.get("From", ""))[1].lower() == receiver.lower()
            and (f"[audiomap · {project}]" in subject if project else local))


class Busy(Exception):
    """The nightly run is working on the index. The answer stays unread until the next pass."""


def learned(archive: dict, q: str, full: str, cache: Path) -> str | None:
    """A reply that answers check list questions (Q12 yes): apply it, save index, memory and timeline, return the reply."""
    with index_lock(cache, wait=False) as free:
        index = cache / "archive_index.json"
        if not free:  # only find out whether it is an answer, without keeping anything
            archive = copy.deepcopy(archive)
        elif index.exists():  # a run may have finished since the archive was loaded
            fresh = json.loads(index.read_text(encoding="utf-8"))
            archive.clear()
            archive.update(fresh)
        return _learn(archive, q, full, cache, free)


def _learn(archive: dict, q: str, full: str, cache: Path, free: bool) -> str | None:
    import questions
    import releases
    import timeline
    from report_mail import LANG
    store, voices = questions.load(cache), cache / "voices.json"
    library = json.loads(voices.read_text(encoding="utf-8")) if voices.exists() else {}
    text = questions.reply(store, q, full, archive, library, LANG)
    if text and not free:
        raise Busy
    if text:
        questions.save(cache, store)
        atomic_text(voices, json.dumps(library))
        atomic_text(cache / "archive_index.json", json.dumps(archive, ensure_ascii=False, indent=2))
        atomic_text(cache / "timeline.html", timeline.html(archive, releases.events(releases.plan(cache, fetch=False))))
        if (index := cache / "project_index.json").exists():  # the answer also corrects avmapper's own production plan
            from project_docs import production_memory
            project = json.loads(index.read_text(encoding="utf-8"))
            project["memory"] = production_memory(project, library, archive)
            atomic_text(index, json.dumps(project, ensure_ascii=False, indent=2))
    return text


def answer_mail(archive: dict, receivers: list[str] | None = None, project: str | None = None,
                cache: Path = ARCHIVE_INDEX.parent) -> int:
    """Answer unread replies from the receivers of this archive. Returns how many were answered.
    A reply to a check list question teaches avmapper (questions.py); anything else is a Recall search.
    project: name of a shared project (shares.py); its answers carry Drive links only. cache: that archive's .cache."""
    import check_new_recordings as c  # mail settings and sender; imported here so plain search needs no Drive libraries
    receivers = receivers or [r for r in [c.EMAIL_RECEIVER] if r]
    if not (c.EMAIL_SENDER and c.EMAIL_PASSWORD and receivers):
        print("Note: mail search skipped, AVMAPPER_EMAIL_SENDER / _PASSWORD / _RECEIVER not set.")
        return 0
    folder = cache / "recall-outbox"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0  # another scheduled run is already answering this project
        return _answer_pending(archive, receivers, project, cache, folder, c)


def _answer_pending(archive, receivers, project, cache, folder, c) -> int:
    def check_sent(message_id):
        return recall_delivery.in_sent(IMAP_SERVER, c.EMAIL_SENDER, c.EMAIL_PASSWORD, message_id)

    n = 0
    with imaplib.IMAP4_SSL(IMAP_SERVER, timeout=60) as m:
        m.login(c.EMAIL_SENDER, c.EMAIL_PASSWORD)
        if m.select("INBOX")[0] in ("NO", "BAD"):
            return 0
        for receiver in receivers:
            # only the receivers' own mails: nobody else can query the archive (From is not signed, Gmail spam checks apply)
            # replies only (In-Reply-To): update mails sent to the same address stay untouched
            # UNANSWERED, not UNSEEN: with sender = receiver Gmail marks the reply read at once; SINCE yesterday keeps old replies out
            since = recall_delivery.search_since(folder)
            result, ids = m.search(None, "UNANSWERED", "SINCE", since, "FROM", f'"{receiver}"', "HEADER", "In-Reply-To", '""')
            if result != "OK":
                continue
            for i in ids[0].split():
                result, data = m.fetch(i, "(UID BODY.PEEK[])")
                if result != "OK" or not data or not isinstance(data[0], tuple):
                    continue
                header, raw = data[0]
                msg = email.message_from_bytes(raw)
                if not mine(msg, receiver, project, c.PROJECT_NAME):
                    continue
                q = question_of(msg)
                if not q or q.startswith(ANSWER_HEAD):
                    continue
                subject = str(make_header(decode_header(msg.get("Subject", "[audiomap]"))))
                if not subject.lower().startswith("re:"):
                    subject = "Re: " + subject

                def build_reply(q=q, msg=msg):
                    text = learned(archive, q, plain(msg), cache) or reply_text(archive, q, cache, paths=not project)
                    return text + "\n" + FOOTER + "\n"

                try:
                    receipt = recall_delivery.deliver(folder, raw, receiver, subject, build_reply, c.send_email, check_sent)
                except Busy:
                    continue
                if receipt is None:
                    continue
                n += 1
                uid = re.search(rb"\bUID (\d+)", header)
                flags = "(\\Seen \\Answered)"
                result = m.uid("STORE", uid[1], "+FLAGS", flags) if uid else m.store(i, "+FLAGS", flags)
                if result[0] == "OK":
                    receipt.unlink(missing_ok=True)
    return n


if __name__ == "__main__":
    archive = json.loads(ARCHIVE_INDEX.read_text(encoding="utf-8")) if ARCHIVE_INDEX.exists() else {}
    if sys.argv[1:2] == ["--mail"]:
        import shares
        for folder_id, p in shares.load().items():  # each shared project from its own index, to its own receivers
            index = shares.cache_dir(folder_id) / "archive_index.json"
            if p.get("active") and p.get("recipients") and index.exists():
                answer_mail(json.loads(index.read_text(encoding="utf-8")), p["recipients"], p["name"], index.parent)
        answer_mail(archive)
    else:
        q = " ".join(sys.argv[1:]) or input("What are you looking for? ")
        print(reply_text(archive, q, ARCHIVE_INDEX.parent))
