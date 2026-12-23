"""Private, per-project outbox for Recall. Only the original sender's reply can resume it."""
from __future__ import annotations

import hashlib
import imaplib
import json
import re
import time
from datetime import date, timedelta
from email.utils import make_msgid
from pathlib import Path

from problems import warn
from storage import atomic_text


class DeliveryUnknown(Exception):
    """The SMTP connection broke while submitting a message."""


def search_since(folder: Path) -> str:
    """Keep unfinished replies in the IMAP search even after the usual two-day window."""
    since = date.today() - timedelta(days=1)
    for path in folder.glob("*.json"):
        since = min(since, date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["since"]))
    return since.strftime("%d-%b-%Y")


def in_sent(server: str, account: str, password: str, message_id: str) -> bool | None:
    """A second connection keeps the inbox selected and its sequence numbers intact."""
    try:
        with imaplib.IMAP4_SSL(server, timeout=30) as mail:
            mail.login(account, password)
            result, folders = mail.list()
            if result != "OK":
                return None
            for line in folders:
                match = re.match(rb'^\(([^)]*)\)\s+(?:"[^"]*"|NIL)\s+(.+)$', line or b"")
                if not match or b"\\sent" not in match[1].lower().split():
                    continue
                if mail.select(match[2], readonly=True)[0] != "OK":
                    return None
                result, ids = mail.search(None, "HEADER", "Message-ID", f'"{message_id}"')
                return bool(ids[0]) if result == "OK" else None
    except (OSError, imaplib.IMAP4.error) as exc:
        warn("Recall: Sent mailbox not reachable", exc)
        return None
    return None


def deliver(folder: Path, raw: bytes, receiver: str, subject: str, build_reply, send, check_sent) -> Path | None:
    """Persist the prepared reply before SMTP. Return its receipt only after acceptance."""
    key = hashlib.sha256(receiver.lower().encode() + b"\0" + raw).hexdigest()
    path = folder / (key + ".json")
    if path.exists():
        job = json.loads(path.read_text(encoding="utf-8"))
    else:
        job = {"state": "ready", "body": build_reply(), "id": make_msgid(domain="avmapper.invalid"),
               "since": (date.today() - timedelta(days=1)).isoformat()}

    def save(state):
        job["state"] = state
        atomic_text(path, json.dumps(job))

    if job["state"] == "accepted":
        return path
    if job["state"] == "sending":
        found = check_sent(job["id"])
        if found is None:
            warn("Recall: delivery uncertain, cannot check the Sent mailbox. Keeping the reply pending.")
            return None
        if found:
            job.pop("body", None)
            save("accepted")
            return path
        if time.time() - job["attempt"] < 600:  # allow the Sent index to catch up
            return None
    job["attempt"] = time.time()
    save("sending")
    try:
        accepted = send(subject, job["body"], to=receiver, message_id=job["id"])
    except DeliveryUnknown as exc:
        warn("Recall: connection lost while sending, checked on the next run", exc)
        return None
    if not accepted:
        save("ready")
        return None
    job.pop("body")
    save("accepted")
    return path
