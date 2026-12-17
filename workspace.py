"""The editor's own project folder, read only: which episode is in the edit, which is mastered, what is music.

The folder next to the recordings where the actual work happens, e.g.
    Project/  Edit/<one folder per episode with DAW sessions and bounces>  Master/  Music & SFX/  Ad/  Archive/
Nothing here is a new recording: no transcription, no rough cut, no mail. The result goes into the project memory
(.cache/project_index.json["workspace"]) so Recall can answer "is S5E1 mastered?".
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from daw import PROJECT_FILES

AUDIO = {".wav", ".aif", ".aiff", ".mp3", ".m4a", ".flac", ".aac", ".ogg"}
# folder name -> role; the first folder on a file's path that matches decides
ROLES = [("master", re.compile(r"master", re.I)), ("music", re.compile(r"musi[ck]|sfx|sound ?design|score", re.I)),
         ("ads", re.compile(r"(^|[^a-z])ads?([^a-z]|$)|werbung|sponsor", re.I)), ("archive", re.compile(r"archiv", re.I))]
CODE = re.compile(r"(?<![a-z])s0*(\d{1,2})[\s_.-]*e0*(\d{1,3})(?!\d)", re.I)
SHORT = re.compile(r"(?<![a-z])e(\d)(\d{2})(?!\d)", re.I)  # "E505" = season 5, episode 5


def code(text: str) -> str | None:
    """Episode code in a name, normalised: "SNE_S05_E01", "S5E1", "E501" -> "S5E1"."""
    m = CODE.search(text) or SHORT.search(text)
    return f"S{int(m[1])}E{int(m[2])}" if m else None


def scan(root: Path, skip: set[str] = frozenset()) -> dict:
    """Episodes with their sessions, audio in the edit folder and masters; music/SFX and ads as a library.
    skip: folder names avmapper writes itself (its "1 Recordings" and "2 Edit")."""
    episodes: dict[str, dict] = {}
    library: dict[str, list[str]] = {"music": [], "ads": [], "masters": [], "archive": []}
    for dirpath, dirs, files in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        sessions = [d for d in dirs if Path(d).suffix.lower() in PROJECT_FILES]  # .logicx is a folder
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in skip and d not in sessions]
        for name in sessions + [f for f in files if Path(f).suffix.lower() in AUDIO | set(PROJECT_FILES) | {".pdf"}]:
            path = str(rel / name)
            role = next((r for part in rel.parts for r, rx in ROLES if rx.search(part)), None)
            ep = code(name) or next((c for part in reversed(rel.parts) if (c := code(part))), None)
            daw = Path(name).suffix.lower() in PROJECT_FILES
            if name.lower().endswith(".pdf") and role != "archive":
                continue
            if role in ("music", "ads", "archive") or not ep:
                if role and not daw:
                    library["masters" if role == "master" else role].append(path)
                continue
            e = episodes.setdefault(ep, {"sessions": [], "audio": [], "masters": []})
            e["masters" if role == "master" and not daw else "sessions" if daw else "audio"].append(path)
    for e in episodes.values():
        e["status"] = "mastered" if e["masters"] else "in edit" if e["sessions"] else "recorded"
    return {"root": str(root), "episodes": dict(sorted(episodes.items())), "library": library}


STATE = re.compile(r"\b(stand|status|offen|fertig|gemastert|master|geschnitten|unbearbeitet|bearbeitet|schnitt|"
                   r"einzig|done|open|edit|mastered|finished|left)", re.I)
WORDS = {"en": {"mastered": "mastered", "in edit": "in the edit", "recorded": "recorded only", "none": "nothing in the editing folder yet",
                "line": "{c}: {status}. {s} DAW session(s), {a} audio file(s) in the edit, {m} master(s)."},
         "de": {"mastered": "gemastert", "in edit": "im Schnitt", "recorded": "nur aufgenommen", "none": "noch nichts im Schnittordner",
                "line": "{c}: {status}. {s} DAW-Session(s), {a} Audiodatei(en) im Schnitt, {m} Master."}}


def answer(ws: dict, question: str, lang: str = "en") -> str:
    """Status lines for every episode code in a Recall question; without a code, but asking where the work stands,
    one overview line per state ("mastered: S5E1, S5E2"). "" if the question is about neither."""
    w, eps = WORDS.get(lang, WORDS["en"]), ws.get("episodes") or {}
    codes = [c for c in dict.fromkeys(code(x) for x in re.findall(r"[\w.-]+", question)) if c]
    if not codes and STATE.search(question) and eps:
        groups = {st: [c for c, e in eps.items() if e["status"] == st] for st in ("recorded", "in edit", "mastered")}
        return "\n".join(f"{w[st][0].upper() + w[st][1:]}: {', '.join(cs)}" for st, cs in groups.items() if cs) + "\n\n"
    lines = [w["line"].format(c=c, status=w[eps[c]["status"]], s=len(eps[c]["sessions"]), a=len(eps[c]["audio"]),
                              m=len(eps[c]["masters"])) if c in eps else f"{c}: {w['none']}." for c in codes]
    return "\n".join(lines) + "\n\n" if lines else ""


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(scan(Path(sys.argv[1])), ensure_ascii=False, indent=2))
