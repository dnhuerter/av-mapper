"""Recall: find recordings in everyday language, e.g. "where is the voice memo of Person A in the car".

search(archive, question) -> hits with the path of the untouched original, ranked by how many words they match.
Person, place, source and transcript all count: every track carries describing words (tags) in English and German.

python3 search.py "memo Person A car"   prints the hits (also: the "Search recordings.command" double-click script)
python3 search.py --mail                answers replies to the update mail with the hits (run every few minutes by launchd),
                                        for shared projects (shares.py) from that project's own index only
"""
from __future__ import annotations

import email
import imaplib
import json
import os
import re
import sys
from datetime import date, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr
from pathlib import Path

ARCHIVE_INDEX = Path(__file__).resolve().parent / ".cache" / "archive_index.json"
IMAP_SERVER = os.environ.get("AVMAPPER_IMAP_SERVER", "imap.gmail.com")
FOOTER = "Recall: looking for a recording or have a question? Just reply to this email."
ANSWER_HEAD = "Recall"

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


def answer_text(question: str, hits: list[dict], paths: bool = True) -> str:
    """paths=False for shared projects: Drive links only, never paths on this Mac."""
    if not hits:
        return f"{ANSWER_HEAD}: nothing in the archive matches \"{question}\" yet.\n"
    lead = "" if hits[0]["all"] else " No track matches every word; these come closest."
    lines = [f"{ANSWER_HEAD}: {len(hits)} recording(s) for \"{question}\".{lead}", ""]
    for h in hits:
        when = (h["recorded_at"] or "undated")[:16].replace("T", " ")
        lines += [f"{h['name']} ({when})"] + ([f"  {h['original']}"] if paths else [])
        lines += [f"  {h['drive_link']}"] if h["drive_link"] else []
        if paths and h.get("drive") and not Path(h["original"]).exists():
            lines.append(f"  on the external drive \"{h['drive']}\", not connected right now")
        lines.append("")
    return "\n".join(lines)


def status(question: str, cache: Path = ARCHIVE_INDEX.parent) -> str:
    """"Is S5E1 mastered?": the episode's state in the editor's own folder (workspace.py), if the question names one."""
    index = cache / "project_index.json"
    ws = json.loads(index.read_text(encoding="utf-8")).get("workspace") if index.exists() else None
    if not ws:
        return ""
    import workspace
    return workspace.answer(ws, question)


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
    subject = str(make_header(decode_header(msg.get("Subject", ""))))
    tagged = "[avmapper · " in subject
    local = "avmapper" in subject and (not tagged or bool(own) and f"[avmapper · {own}]" in subject) \
        or bool(own) and f"({own}): " in subject  # "Show Title (TAG): ..." with AVMAPPER_PROJECT_TITLE set
    return (parseaddr(msg.get("From", ""))[1].lower() == receiver.lower()
            and (f"[avmapper · {project}]" in subject if project else local))


def learned(archive: dict, q: str, full: str, cache: Path) -> str | None:
    """A reply that answers check list questions (Q12 yes): apply it, save index, memory and timeline, return the reply."""
    import questions
    import timeline
    from report_mail import LANG
    store, voices = questions.load(cache), cache / "voices.json"
    library = json.loads(voices.read_text(encoding="utf-8")) if voices.exists() else {}
    text = questions.reply(store, q, full, archive, library, LANG)
    if text:
        questions.save(cache, store)
        voices.write_text(json.dumps(library), encoding="utf-8")
        (cache / "archive_index.json").write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
        (cache / "timeline.html").write_text(timeline.html(archive), encoding="utf-8")
        if (index := cache / "project_index.json").exists():  # the answer also corrects avmapper's own production plan
            from project_docs import production_memory
            project = json.loads(index.read_text(encoding="utf-8"))
            project["memory"] = production_memory(project, library, archive)
            index.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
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
    n = 0
    with imaplib.IMAP4_SSL(IMAP_SERVER) as m:
        m.login(c.EMAIL_SENDER, c.EMAIL_PASSWORD)
        m.select("INBOX")
        for receiver in receivers:
            # only the receivers' own mails: nobody else can query the archive (From is not signed, Gmail spam checks apply)
            # replies only (In-Reply-To): update mails sent to the same address stay untouched
            # UNANSWERED, not UNSEEN: with sender = receiver Gmail marks the reply read at once; SINCE yesterday keeps old replies out
            since = (date.today() - timedelta(days=1)).strftime("%d-%b-%Y")
            _, ids = m.search(None, "UNANSWERED", "SINCE", since, "FROM", f'"{receiver}"', "HEADER", "In-Reply-To", '""')
            for i in ids[0].split():
                _, data = m.fetch(i, "(BODY.PEEK[])")
                msg = email.message_from_bytes(data[0][1])
                if not mine(msg, receiver, project, c.PROJECT_NAME):  # another project's reply: stays unread for its own pass
                    continue
                q = question_of(msg)
                m.store(i, "+FLAGS", "(\\Seen \\Answered)")
                if not q or q.startswith(ANSWER_HEAD):  # empty, or our own answer landing in the inbox
                    continue
                subject = str(make_header(decode_header(msg.get("Subject", "[avmapper]"))))
                text = learned(archive, q, plain(msg), cache) or status(q, cache) + answer_text(q, search(archive, q), paths=not project)
                c.send_email(subject if subject.lower().startswith("re:") else "Re: " + subject,
                             text + "\n" + FOOTER + "\n", to=receiver)
                n += 1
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
        print(status(q) + answer_text(q, search(archive, q)))
