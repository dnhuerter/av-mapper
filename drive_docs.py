"""Text of the plans and scripts in a Drive folder. Kept in .cache/document_texts/ (local only), so that a run fetches
only documents that are new or changed: a project folder can hold hundreds of them."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from googleapiclient.errors import HttpError
from httplib2 import HttpLib2Error

from problems import warn
from project_docs import read_text
from storage import atomic_text, read_json

EXPORTS = {"application/vnd.google-apps.document": ("text/plain", ".txt"),
           "application/vnd.google-apps.spreadsheet": ("text/csv", ".csv")}
READABLE = {".txt", ".md", ".csv", ".tsv", ".docx", ".pdf"}
LOST = 3  # documents in a row without a connection: the run stops and is tried again later


def read(service, files: list[dict], texts: Path, key, download, retries: int) -> list[tuple[str, str, dict]]:
    """(folder and name, text, Drive file) per readable document. key and download come from check_new_recordings.py."""
    readable = READABLE if shutil.which("pdftotext") else READABLE - {".pdf"}  # else fetched for nothing
    if readable != READABLE and any(Path(f.get("name", "")).suffix.lower() == ".pdf" for f in files):
        print("Note: PDFs are not read, pdftotext is missing (brew install poppler).", flush=True)
    documents = [f for f in files if f.get("mimeType") in EXPORTS or Path(f.get("name", "")).suffix.lower() in readable]
    keep = {f"{key(f['id'])}.json" for f in documents}
    for old in texts.glob("*.json"):  # no longer in the folder
        if old.name not in keep:
            old.unlink()
    out, lost = [], 0
    for number, f in enumerate(documents, 1):
        name, saved = f.get("name", ""), texts / f"{key(f['id'])}.json"
        kind, suffix = EXPORTS.get(f.get("mimeType"), (None, ""))
        try:
            known = read_json(saved, {})
            if not known or not f.get("modifiedTime") or known.get("modified") != f["modifiedTime"]:
                print(f"Document {number}/{len(documents)}: {name}", flush=True)  # a run that hangs shows where
                if kind:
                    data = service.files().export(fileId=f["id"], mimeType=kind).execute(num_retries=retries)
                    text = data.decode("utf-8", errors="ignore") if isinstance(data, bytes) else str(data)
                else:
                    with tempfile.TemporaryDirectory() as folder:
                        text = read_text(download(service, f["id"], Path(folder) / f"document{Path(name).suffix.lower()}"))
                known = {"modified": f.get("modifiedTime"), "text": text}
                if text.strip():
                    atomic_text(saved, json.dumps(known, ensure_ascii=False))
            out.append((f["folder"] + name + suffix, known["text"], f))
            lost = 0
        except Exception as exc:
            warn(f"project document skipped ({name})", exc)
            lost = lost + 1 if isinstance(exc, (OSError, HttpLib2Error)) and not isinstance(exc, HttpError) else 0
            if lost == LOST:
                raise
    return out
