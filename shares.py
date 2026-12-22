"""Shared projects: a team invites the avmapper Google account to its project folder, view only, like a colleague.

Every folder shared with that account ("Shared with me") becomes a project of its own: its own index, timeline,
voice memory and update-mail receivers (first the person who shared it). Recall answers a reply from that
project's index only, so no team ever sees another team's data. Everything stays local and gitignored:
.cache/projects.json (folder -> name, receivers) and .cache/projects/<folder id>/ (index, state, downloads).

python3 shares.py --login   one-time Google sign-in of the avmapper account (read only), token in Credentials/
python3 shares.py           find new shares, send the welcome mail, run check_new_recordings.py per project
                            (also runs at the end of every check_new_recordings.py run once the sign-in exists)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import config
import sources
from storage import atomic_text

BASE_DIR = Path(__file__).resolve().parent
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]  # read only: avmapper never changes a customer's folder
CLIENT_FILE = BASE_DIR / "Credentials" / "oauth_client.json"  # OAuth client (desktop app) from Google Cloud
TOKEN_FILE = BASE_DIR / "Credentials" / "oauth_token.json"
PROJECTS_FILE = config.cache_dir() / "projects.json"

WELCOME = {
    "en": ("[avmapper · {name}] avmapper is on board",
           "Hi,\n\nthanks for inviting avmapper to “{name}”. I can read the folder, never change it.\n\n"
           "From now on I map every recording, script and plan in it: who speaks, where, with which device, for which "
           "episode. Whenever new recordings arrive you get an update mail like a short session report.\n"),
    "de": ("[avmapper · {name}] avmapper ist dabei",
           "Hallo,\n\ndanke, dass du avmapper zu „{name}“ eingeladen hast. Ich kann den Ordner lesen, nie ändern.\n\n"
           "Ab jetzt ordne ich jede Aufnahme, jedes Skript und jeden Plan darin zu: wer spricht, wo, mit welchem Gerät, "
           "für welche Folge. Wenn neue Aufnahmen kommen, bekommst du eine Update-Mail wie einen kurzen Session-Bericht.\n"),
}


def check_paths(*paths: Path) -> None:
    sources.check_outputs([*config.source_folders(), config.get("AVMAPPER_PROJECT_DIR"),
                           config.get("AVMAPPER_RECORDINGS_DIR")], *paths)


def credentials():
    """The avmapper account's saved sign-in, refreshed when it has expired."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        check_paths(TOKEN_FILE)
        atomic_text(TOKEN_FILE, creds.to_json())
    return creds


def login() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES).run_local_server(port=0)
    check_paths(TOKEN_FILE)
    atomic_text(TOKEN_FILE, creds.to_json())
    print(f"Signed in. Token saved to {TOKEN_FILE}")


def shared_folders(service) -> list[dict]:
    """Folders shared directly with the avmapper account (their subfolders come with them)."""
    out, token = [], None
    while True:
        resp = service.files().list(
            q="sharedWithMe and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
            fields="nextPageToken, files(id, name, sharingUser(emailAddress), owners(emailAddress))",
            pageSize=100, pageToken=token).execute(num_retries=3)
        out += resp.get("files") or []
        token = resp.get("nextPageToken")
        if not token:
            return out


def discover(folders: list[dict], projects: dict) -> list[str]:
    """Add new shares to projects (in place), mark unshared ones inactive. Returns the new project IDs.
    A folder shared (or else created) by a person who already has a project joins that project: person X = project X."""
    names = {p["name"] for p in projects.values()}
    current = {f["id"] for f in folders}
    for fid, p in projects.items():
        p["active"] = any(f in current for f in p.get("folders") or [fid])  # unshared: keep the index, stop reading and mailing
    known = {f: fid for fid, p in projects.items() for f in p.get("folders") or [fid]}
    new = []
    for f in folders:
        who = (((f.get("sharingUser") or {}).get("emailAddress")
                or ((f.get("owners") or [{}])[0]).get("emailAddress") or "")).lower()
        if f["id"] in known:
            projects[known[f["id"]]].setdefault("by", who)  # projects from before this rule learn their person
            continue
        mine = next((fid for fid, p in projects.items() if who and p.get("by") == who), None)
        if mine:
            projects[mine].setdefault("folders", [mine]).append(f["id"])
            projects[mine]["active"] = True
            known[f["id"]] = mine
            continue
        # the name goes into mail subjects: plain characters only, unique, so Recall can tell projects apart
        base = re.sub(r"[^\w .&-]", "", f.get("name") or "").strip(" .") or "Project"
        name, i = base, 2
        while name in names:
            name, i = f"{base} {i}", i + 1
        names.add(name)
        projects[f["id"]] = {"name": name, "recipients": [who] if who else [], "welcomed": False, "active": True, "by": who}
        known[f["id"]] = f["id"]
        new.append(f["id"])
    return new


def cache_dir(folder_id: str) -> Path:
    return config.cache_dir() / "projects" / re.sub(r"[^\w-]", "", folder_id)


def env_for(folder_id: str, p: dict, edit_dir: Path) -> dict:
    """Settings for one project's check_new_recordings.py run: everything it writes stays in its own folders."""
    d = cache_dir(folder_id)
    name = p["name"]
    if not name or Path(name).name != name or name == "..":
        raise ValueError("Invalid shared project folder name.")
    check_paths(d, Path(edit_dir) / name)
    return {"AVMAPPER_SHARED_FOLDER_ID": ",".join(p.get("folders") or [folder_id]), "AVMAPPER_PROJECT_NAME": p["name"],
            "AVMAPPER_EMAIL_RECEIVER": ", ".join(p["recipients"]), "AVMAPPER_CACHE_DIR": str(d),
            "AVMAPPER_STATE_FILE": str(d / "seen_recordings.json"),
            "AVMAPPER_FEEDBACK_STATE_FILE": str(d / "feedback_state.json"),
            "AVMAPPER_DOWNLOAD_DIR": str(d / "downloads"), "AVMAPPER_SCHNITT_DIR": str(Path(edit_dir) / p["name"])}


def load() -> dict:
    return json.loads(PROJECTS_FILE.read_text(encoding="utf-8")) if PROJECTS_FILE.exists() else {}


def save(projects: dict) -> None:
    check_paths(PROJECTS_FILE)
    atomic_text(PROJECTS_FILE, json.dumps(projects, ensure_ascii=False, indent=2))


def main() -> None:
    import check_new_recordings as c
    import search
    from googleapiclient.discovery import build
    from report_mail import LANG
    projects = load()
    for fid in discover(shared_folders(build("drive", "v3", credentials=credentials())), projects):
        print(f"New shared project: {projects[fid]['name']}")
    for p in projects.values():
        if p["active"] and p["recipients"] and not p.get("welcomed"):  # unsent: retried next run
            subj, body = WELCOME.get(LANG, WELCOME["en"])
            p["welcomed"] = c.send_email(subj.format(name=p["name"]), body.format(name=p["name"]) + f"\n{search.FOOTER}\n",
                                         to=", ".join(p["recipients"]))
    save(projects)
    for fid, p in projects.items():
        if not (p["active"] and p["recipients"]):  # no receiver: never fall back to the local receiver
            continue
        print(f"Project {p['name']}")
        subprocess.run([sys.executable, str(BASE_DIR / "check_new_recordings.py")],
                       env={**os.environ, **env_for(fid, p, c.SCHNITT_DIR)}, check=False)


def cli(*, login_requested: bool):
    from google.auth.exceptions import GoogleAuthError
    from googleapiclient.errors import HttpError
    from httplib2 import HttpLib2Error
    try:
        login() if login_requested else main()
    except (GoogleAuthError, HttpError, HttpLib2Error, OSError, ValueError) as exc:
        from check_new_recordings import error_hint
        sys.exit(f"Drive shares failed: {error_hint(exc)}.")


if __name__ == "__main__":
    cli(login_requested=sys.argv[1:2] == ["--login"])
