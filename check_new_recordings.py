from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import smtplib
import subprocess
import sys
from time import perf_counter
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path

from google.auth.exceptions import GoogleAuthError
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload
from httplib2 import HttpLib2Error

import config
import daw
import editorial
import projectmap
import questions
import recall_delivery
import releases
import rendering
import search
import sources
import timeline
import workspace as workspace_scan
from detection import (ANALYSIS_PYTHON, FFMPEG, chain_takes, confidence, describe, group_sessions, guess_person, learn, link_double_enders,
                       multitrack_check, parse_name, remember, script_fidelity, speakers, tokenize_name, track_key)
from project_docs import (build_index, match_by_name, match_plan, missed_recordings, open_points, plan_check, plan_question,
                          production_memory, read_text, setup_check)
from report_mail import (LANG, TEXT, display_name, drives_text, feedback_digest, feedback_mail, headline,
                         mail_html, marks, missed_text, plain_html, session_text, status_text, story, subject,
                         update_summary)
from storage import atomic_text, staged_path

BASE_DIR = Path(__file__).resolve().parent

_env_first = config.get


def _default_key_file() -> str:
    # First JSON file in the local Credentials folder (the folder is excluded via .gitignore)
    found = sorted((BASE_DIR / "Credentials").glob("*.json"))
    return str(found[0]) if found else str(BASE_DIR / "Credentials/service-account.json")


KEY_FILE = Path(_env_first("AVMAPPER_KEY_FILE", "PODCAST_HELPER_KEY_FILE", default=_default_key_file()))
SCRIPTS_FOLDER_ID = _env_first("AVMAPPER_SCRIPTS_FOLDER_ID", "PODCAST_HELPER_SCRIPTS_FOLDER_ID")
RECORDINGS_FOLDER_ID = _env_first("AVMAPPER_RECORDINGS_FOLDER_ID", "PODCAST_HELPER_RECORDINGS_FOLDER_ID")
# Local mirror of the recordings folder (e.g. Google Drive for desktop): read originals there instead of downloading
RECORDINGS_DIR = _env_first("AVMAPPER_RECORDINGS_DIR")
# More sources as local folders, separated by ";": Dropbox/OneDrive sync folders, folders on external drives,
# or /Volumes for every external drive that is plugged in
SOURCES = config.source_folders()
CACHE_DIR = config.cache_dir()  # local only, gitignored
DRIVES_FILE = CACHE_DIR / "drives.json"  # drive memory: which external drive holds what, local only
ARCHIVE_INDEX = CACHE_DIR / "archive_index.json"  # display name -> original, local only
TIMELINE = CACHE_DIR / "timeline.html"  # open in a browser: all sessions, searchable
os.environ.setdefault("AVMAPPER_MAIL_LANG", LANG)  # the timeline picture runs as its own process
TIMELINE_PORT = int(_env_first("AVMAPPER_TIMELINE_PORT", default="8765"))
# Project folder with plans, scripts and outlines: a Drive folder ID and/or a local folder
PROJECT_FOLDER_ID = _env_first("AVMAPPER_PROJECT_FOLDER_ID")
PROJECT_DIR = _env_first("AVMAPPER_PROJECT_DIR")
ALLOWED_UPLOADER_EMAIL = _env_first("AVMAPPER_ALLOWED_UPLOADER", "PODCAST_HELPER_ALLOWED_UPLOADER")
STATE_FILE = Path(
    _env_first("AVMAPPER_STATE_FILE", "PODCAST_HELPER_STATE_FILE", default=str(BASE_DIR / "seen_recordings.json"))
)
FEEDBACK_STATE_FILE = Path(
    _env_first(
        "AVMAPPER_FEEDBACK_STATE_FILE",
        "PODCAST_HELPER_FEEDBACK_STATE_FILE",
        default=str(CACHE_DIR / "feedback_state.json"),
    )
)
DOWNLOAD_DIR = Path(
    _env_first("AVMAPPER_DOWNLOAD_DIR", "PODCAST_HELPER_DOWNLOAD_DIR", default=str(BASE_DIR / "downloads"))
)
SCHNITT_DIR = Path(
    _env_first("AVMAPPER_SCHNITT_DIR", "PODCAST_HELPER_SCHNITT_DIR", default=str(Path.home() / "Schnitt"))
)
# The project folder gets a fixed structure: links by display name in "1 Recordings", the DAW session in "2 Edit"
RECORDINGS_LINKS_DIR, EDIT_DIR = SCHNITT_DIR / "1 Recordings", SCHNITT_DIR / "2 Edit"
# The editor's own show folder (edit sessions, masters, music): read only as context, never as new recordings.
# Found on its own: the folder around the editing folder (or the project folder on a test drive); set it only to override.
_explicit_edit = _env_first("AVMAPPER_SCHNITT_DIR", "PODCAST_HELPER_SCHNITT_DIR")
WORKSPACE_DIR = _env_first("AVMAPPER_WORKSPACE_DIR") or (
    "" if os.environ.get("AVMAPPER_SHARED_FOLDER_ID") else _env_first("AVMAPPER_PROJECT_DIR") if os.environ.get("AVMAPPER_LOCAL_ONLY") == "1"
    else str(SCHNITT_DIR.parent) if _explicit_edit and SCHNITT_DIR.parent not in (Path.home(), Path(SCHNITT_DIR.anchor)) else "")
DAW = _env_first("AVMAPPER_DAW")  # logic, reaper, protools, ableton ...; empty: detected from the Mac
SHARE_AAF = _env_first("AVMAPPER_SHARE_AAF", default="1") != "0"  # AAF with embedded audio for collaborators
LOGIC_TEMPLATE_PATH = Path(
    _env_first(
        "AVMAPPER_LOGIC_TEMPLATE",
        "PODCAST_HELPER_LOGIC_TEMPLATE",
        default=str(BASE_DIR / "Template.logicx"),
    )
)

# A folder a customer shared with the avmapper account (set by shares.py, never in the config file):
# the whole folder tree is the project, and nothing of the local setup (sources, folders, receiver) applies
SHARED_FOLDER_ID = os.environ.get("AVMAPPER_SHARED_FOLDER_ID", "")
PROJECT_NAME = _env_first("AVMAPPER_PROJECT_NAME")  # mail subject tag; also from the config file, so Recall sees it
PROJECT_TITLE = _env_first("AVMAPPER_PROJECT_TITLE")  # full project name: subject "Title (TAG): ..." instead of "[avmapper · TAG] ..."
if SHARED_FOLDER_ID:
    WORKSPACE_DIR = PROJECT_TITLE = ""
    RECORDINGS_FOLDER_ID = SCRIPTS_FOLDER_ID = RECORDINGS_DIR = PROJECT_DIR = ALLOWED_UPLOADER_EMAIL = ""
    PROJECT_FOLDER_ID, SOURCES = SHARED_FOLDER_ID, []
# Test drive (testrun.py): local folders only, no Drive and no shared projects
LOCAL_ONLY = os.environ.get("AVMAPPER_LOCAL_ONLY") == "1"
if LOCAL_ONLY:
    RECORDINGS_FOLDER_ID = SCRIPTS_FOLDER_ID = RECORDINGS_DIR = PROJECT_FOLDER_ID = ALLOWED_UPLOADER_EMAIL = ""

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
AUDIO_EXTENSIONS = {".aac", ".m4a", ".mp3", ".ogg", ".opus", ".oga", ".wav", ".aiff", ".flac"}
# Video: only the sound is analysed (ffmpeg reads the audio stream), the original stays where it is
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".mts", ".avi", ".mkv"}
SCRIPT_EXTENSIONS = {".txt", ".md", ".rtf", ".docx", ".pdf", ".gdoc"}

SMTP_SERVER = _env_first("AVMAPPER_SMTP_SERVER", "PODCAST_HELPER_SMTP_SERVER", default="smtp.gmail.com")
SMTP_PORT = int(_env_first("AVMAPPER_SMTP_PORT", "PODCAST_HELPER_SMTP_PORT", default="465"))
EMAIL_SENDER = _env_first("AVMAPPER_EMAIL_SENDER", "PODCAST_HELPER_EMAIL_SENDER")
EMAIL_PASSWORD = _env_first("AVMAPPER_EMAIL_PASSWORD", "PODCAST_HELPER_EMAIL_PASSWORD")
EMAIL_RECEIVER = _env_first("AVMAPPER_EMAIL_RECEIVER", "PODCAST_HELPER_EMAIL_RECEIVER", default=EMAIL_SENDER)
RECEIVER_NAME = _env_first("AVMAPPER_RECEIVER_NAME")  # the receiver's first name: notes "for <someone else>" stay out of the mail

WHISPER_VENV_PYTHON = Path(
    _env_first(
        "AVMAPPER_WHISPER_PYTHON",
        "PODCAST_HELPER_WHISPER_PYTHON",
        default=str(BASE_DIR / ".venv-whisper/bin/python"),
    )
)
WHISPER_VENV_BIN = Path(
    _env_first(
        "AVMAPPER_WHISPER_BIN",
        "PODCAST_HELPER_WHISPER_BIN",
        default=str(BASE_DIR / ".venv-whisper/bin"),
    )
)
WHISPER_MODEL = _env_first(
    "AVMAPPER_WHISPER_MODEL",
    "PODCAST_HELPER_WHISPER_MODEL",
    default="mlx-community/whisper-small-mlx",
)

RETRIES = 3  # Drive hiccups (timeout, 5xx, rate limit, network): the client retries with backoff


def get_drive_service():
    if SHARED_FOLDER_ID:  # the avmapper Google account, view only
        import shares
        return build("drive", "v3", credentials=shares.credentials())
    try:
        creds = service_account.Credentials.from_service_account_file(str(KEY_FILE), scopes=SCOPES)
    except (OSError, ValueError, GoogleAuthError) as exc:
        raise GoogleAuthError("Drive credentials unavailable") from exc
    return build("drive", "v3", credentials=creds)


def list_files(service, folder_id: str) -> list[dict]:
    if not folder_id:
        return []
    files: list[dict] = []
    page_token = None
    while True:
        resp = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                pageSize=100,
                pageToken=page_token,
                fields="nextPageToken, files(id, name, mimeType, createdTime, modifiedTime, size, md5Checksum, webViewLink, owners(emailAddress, displayName))",
            )
            .execute(num_retries=RETRIES)
        )
        files.extend(resp.get("files", []) or [])
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return files


def walk(service, folder_id: str) -> list[dict]:
    """All files in the folder tree, each with its folder path ("Scripts/Episode 3/") under "folder"."""
    roots = [r for r in folder_id.split(",") if r]  # several folders one person shared form one project
    files, folders = [], [(r, "") for r in roots]
    if len(roots) > 1:  # keep each folder's name, it is context ("Skripte Person A")
        folders = [(r, service.files().get(fileId=r, fields="name").execute(num_retries=RETRIES).get("name", "") + "/") for r in roots]
    while folders:  # whole tree: plans often sit in subfolders; the folder path is context ("scripts for ...")
        folder_id, path = folders.pop()
        for f in list_files(service, folder_id):
            if f.get("mimeType") == "application/vnd.google-apps.folder":
                folders.append((f["id"], f"{path}{f.get('name', '')}/"))
            else:
                files.append(dict(f, folder=path, parent_id=folder_id))  # not "path": that key means a local file
    return files


def check_outputs(*paths: Path) -> None:
    sources.check_outputs([*SOURCES, PROJECT_DIR, RECORDINGS_DIR], *paths)


def document_path(item: dict, name: str) -> Path:
    # Drive names may contain slashes, absolute paths and duplicate file names.
    root = DOWNLOAD_DIR / "documents" / recording_key(item["id"])
    path = root / re.sub(r"[\\/:]+", "_", name)
    check_outputs(path)
    return path


def download_file(service, file_id: str, dest_path: Path) -> Path:
    dest_path = Path(dest_path)
    check_outputs(dest_path)
    request = service.files().get_media(fileId=file_id)
    with staged_path(dest_path) as tmp, tmp.open("wb") as fh:
        downloader = MediaIoBaseDownload(fh, request, chunksize=4 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk(num_retries=RETRIES)
    return dest_path


def format_mm_ss(seconds: float) -> str:
    sec = max(0, int(round(float(seconds or 0.0))))
    hours = sec // 3600
    minutes = (sec % 3600) // 60
    rem_sec = sec % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{rem_sec:02d}"
    return f"{minutes:02d}:{rem_sec:02d}"


def parse_mm_ss_to_seconds(ts: str) -> float:
    parts = [int(p) for p in (ts or "").strip().split(":") if p.isdigit()]
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    return 0.0


def build_episode_names(audio_path: Path, script_path: Path | None = None) -> tuple[str, str]:
    base = unicodedata.normalize("NFC", script_path.stem if script_path else audio_path.stem)
    safe_base = re.sub(r"[^\w\-.äöüÄÖÜß ]+", "_", base).strip(" .") or audio_path.stem
    return f"{safe_base}.logicx", safe_base


def copy_template_with_retry(src: Path, dst: Path, attempts: int = 3) -> tuple[bool, str]:
    last_err = ""
    for _ in range(max(1, attempts)):
        try:
            if dst.exists():
                if dst.is_dir():
                    shutil.rmtree(dst)
                else:
                    dst.unlink()
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            return True, ""
        except Exception as exc:
            last_err = str(exc)
    return False, last_err


def create_episode_logic_workspace(episode_dir: Path, audio_path: Path, script_path: Path | None = None,
                                   with_template: bool = True) -> dict:
    if not SCHNITT_DIR.exists():
        return {"error": f"Editing folder not found: {SCHNITT_DIR}"}
    if not with_template:  # another DAW: its session is written once the tracks have display names
        Path(episode_dir).mkdir(parents=True, exist_ok=True)
        return {"episode_dir": str(episode_dir), "logic_path": None,
                "script_in_episode": _copy_script(Path(episode_dir), script_path)}
    template_path = LOGIC_TEMPLATE_PATH
    if not template_path.exists():
        # Fallback: template in the editing folder, e.g. "01 My Template.logicx"
        found = sorted(SCHNITT_DIR.glob("*Template*.logicx"))
        if not found:  # no template: the session folder and the FCPXML rough cut still come
            print(f"Note: no Logic template ({LOGIC_TEMPLATE_PATH}, no *Template*.logicx in {SCHNITT_DIR})")
            return create_episode_logic_workspace(episode_dir, audio_path, script_path, with_template=False)
        template_path = found[0]

    target_logic_name, _ = build_episode_names(audio_path, script_path)
    ep_dir = Path(episode_dir)
    ep_dir.mkdir(parents=True, exist_ok=True)

    staged_dir = ep_dir / ".staging_logic"
    if staged_dir.exists():
        shutil.rmtree(staged_dir)
    staged_dir.mkdir(parents=True, exist_ok=True)

    staged_logic = staged_dir / target_logic_name
    ok, err = copy_template_with_retry(template_path, staged_logic)
    if not ok:
        shutil.rmtree(staged_dir, ignore_errors=True)
        return {"error": f"Template-Kopie fehlgeschlagen: {err}"}

    if staged_logic.is_dir():
        resolved_logic_path = staged_logic
    else:
        logic_candidates = list(staged_dir.rglob("*.logicx"))
        if logic_candidates:
            resolved_logic_path = logic_candidates[0]
        else:
            shutil.rmtree(staged_dir, ignore_errors=True)
            return {"error": f"Unbekanntes Template-Format: {template_path}"}

    final_logic_path = ep_dir / resolved_logic_path.name
    if final_logic_path.exists():
        if final_logic_path.is_dir():
            shutil.rmtree(final_logic_path)
        else:
            final_logic_path.unlink()
    shutil.move(str(resolved_logic_path), str(final_logic_path))
    shutil.rmtree(staged_dir, ignore_errors=True)

    return {
        "episode_dir": str(ep_dir),
        "logic_path": str(final_logic_path),
        "script_in_episode": _copy_script(ep_dir, script_path),
    }


def _copy_script(ep_dir: Path, script_path: Path | None) -> str | None:
    if not (script_path and Path(script_path).exists()):
        return None
    src_script = Path(script_path)
    script_in_episode = ep_dir / src_script.name
    if src_script.resolve() != script_in_episode.resolve():
        shutil.copy2(src_script, script_in_episode)
    return str(script_in_episode)


def find_episode_dir(slug: str, code: str | None) -> Path | None:
    """Newest existing folder of the same episode: same name after the date prefix, or same episode code."""
    dirs = [d for d in EDIT_DIR.glob("*_*") if d.is_dir() and not d.is_symlink()] if EDIT_DIR.exists() else []
    same = [d for d in dirs if d.name.split("_", 1)[1] == slug or (code and parse_name(d.name.split("_", 1)[1])["code"] == code)]
    return max(same, default=None)  # folder names start with the date


def link_original(folder: Path, original: Path, name: str) -> Path | None:
    """Symlink named after the display name, pointing to the original. Never copies, never overwrites a real file."""
    target, safe = original.resolve(), re.sub(r'[/:]+', "-", name)
    check_outputs(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for link in (folder / f"{safe}{original.suffix}", folder / f"{safe} ({original.stem}){original.suffix}",
                 folder / f"{safe} ({recording_key(str(target))[:12]}){original.suffix}"):
        if link.is_symlink() and link.resolve() == target:
            return link
        if not link.exists() and not link.is_symlink():
            link.symlink_to(target)
            return link
    return None


def recording_key(source_id: str) -> str:
    """A path-safe, opaque ID for Drive IDs and the file/volume IDs from sources.scan."""
    return hashlib.sha256(source_id.encode("utf-8")).hexdigest()


def transcribe_with_segments(audio_path: Path, recording_id: str | None = None) -> list[dict]:
    # Old stem-only entries cannot reliably be attributed to an original. Leave them untouched.
    key = recording_id or recording_key(f"file:{audio_path.resolve()}")
    version = {"file": sources.file_version(audio_path.stat()), "model": WHISPER_MODEL, "language": "de"}
    cache_dir = CACHE_DIR / "transcripts" / "by-id"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{key}.segments.json"
    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version") == version and isinstance(data.get("segments"), list):
                if all(isinstance(s, dict) for s in data["segments"]):
                    return data["segments"]
        except (OSError, ValueError):
            pass

    if not WHISPER_VENV_PYTHON.exists():
        return []

    code = (
        "import json, sys, av, numpy as np, mlx_whisper\n"
        "audio_path, model_repo = sys.argv[1], sys.argv[2]\n"
        "chunks = []\n"
        "with av.open(audio_path) as container:\n"
        "    stream = next((s for s in container.streams if s.type == 'audio'), None)\n"
        "    if stream is not None:\n"
        "        resampler = av.AudioResampler(format='flt', layout='mono', rate=16000)\n"
        "        for frame in container.decode(stream):\n"
        "            for r_frame in resampler.resample(frame):\n"
        "                arr = r_frame.to_ndarray()\n"
        "                chunks.append(np.asarray(arr, dtype=np.float32).reshape(-1))\n"
        "audio_16k = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)\n"
        "res = mlx_whisper.transcribe(audio_16k, path_or_hf_repo=model_repo, language='de')\n"
        "segs = []\n"
        "for s in (res.get('segments') or []):\n"
        "    segs.append({'start': float(s.get('start', 0.0) or 0.0), 'end': float(s.get('end', 0.0) or 0.0), 'text': str(s.get('text', '') or '').strip(), 'no_speech_prob': float(s.get('no_speech_prob', 0.0) or 0.0)})\n"
        "print(json.dumps(segs, ensure_ascii=False))\n"
    )
    env = os.environ.copy()
    if WHISPER_VENV_BIN.exists():
        env["PATH"] = f"{WHISPER_VENV_BIN}:{env.get('PATH', '')}"

    try:
        proc = subprocess.run(
            [str(WHISPER_VENV_PYTHON), "-c", code, str(audio_path), WHISPER_MODEL],
            capture_output=True,
            text=True,
            env=env,
            timeout=3600,
            check=True,
        )
        last_line = (proc.stdout or "").strip().splitlines()[-1] if (proc.stdout or "").strip() else "[]"
        segments = json.loads(last_line)
        if isinstance(segments, list):
            if sources.file_version(audio_path.stat()) != version["file"]:
                print("Note: audio changed during transcription. Discarding result.")
                return []
            atomic_text(cache_file, json.dumps({"version": version, "segments": segments}, ensure_ascii=False))
            return segments
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Transcription skipped ({error_hint(exc)}).")
    return []


def _extract_script_anchor_quote(comment_text: str, script_text: str | None) -> str:
    if not script_text or not comment_text:
        return ""
    comment_tokens = tokenize_name(comment_text)
    if not comment_tokens:
        return ""

    candidates = [
        chunk.strip()
        for chunk in re.split(r"(?:\n\s*\n|(?<=[.!?])\s+)", script_text)
        if len(chunk.strip()) >= 12
    ]
    if not candidates:
        return ""

    best_chunk = ""
    best_score = 0.0
    for chunk in candidates:
        c_tokens = tokenize_name(chunk)
        if not c_tokens:
            continue
        overlap = len(comment_tokens & c_tokens)
        if overlap == 0:
            continue
        score = overlap / max(len(comment_tokens), 1)
        if score > best_score:
            best_score = score
            best_chunk = chunk

    return best_chunk[:240] if best_score >= 0.25 else ""


def estimate_time_window(
    quote_text: str,
    segments: list[dict],
    fallback_comment: str = "",
    script_text: str | None = None,
) -> tuple[str, float, str]:
    effective_quote = (quote_text or "").strip()
    source_tag = "quote"
    if not effective_quote and script_text:
        script_quote = _extract_script_anchor_quote(fallback_comment, script_text)
        if script_quote:
            effective_quote = script_quote
            source_tag = "script match"
    if not effective_quote:
        effective_quote = (fallback_comment or "").strip()
        source_tag = "comment"

    if not effective_quote:
        return "[00:00 - 00:00]", 0.0, "no anchor"

    quote_tokens = tokenize_name(effective_quote)
    total_end = max([float(s.get("end", 0.0) or 0.0) for s in (segments or [])] or [0.0])
    if not quote_tokens or not segments:
        start_s = 0.0
        end_s = min(60.0, total_end) if total_end > 0 else 60.0
        return f"ca. [{format_mm_ss(start_s)} - {format_mm_ss(end_s)}]", start_s, f"ca. ({source_tag})"

    best_idx = -1
    best_score = -1.0
    for idx, seg in enumerate(segments):
        seg_tokens = tokenize_name(seg.get("text", ""))
        if not seg_tokens:
            continue
        overlap = len(quote_tokens & seg_tokens)
        if overlap == 0:
            continue
        neighbor_tokens = set()
        if idx > 0:
            neighbor_tokens |= tokenize_name(segments[idx - 1].get("text", ""))
        if idx + 1 < len(segments):
            neighbor_tokens |= tokenize_name(segments[idx + 1].get("text", ""))
        neighbor_overlap = len(quote_tokens & neighbor_tokens) * 0.25

        ratio = overlap / max(len(quote_tokens), 1)
        score = overlap + neighbor_overlap + ratio
        if score > best_score:
            best_score = score
            best_idx = idx

    if best_idx < 0:
        start_s = 0.0
        end_s = min(60.0, total_end) if total_end > 0 else 60.0
        return f"ca. [{format_mm_ss(start_s)} - {format_mm_ss(end_s)}]", start_s, f"ca. ({source_tag})"

    seg_start = float(segments[best_idx].get("start", 0.0) or 0.0)
    seg_end = float(segments[best_idx].get("end", seg_start) or seg_start)
    if (seg_end - seg_start) < 8.0 and (best_idx + 1) < len(segments):
        next_end = float(segments[best_idx + 1].get("end", seg_end) or seg_end)
        seg_end = max(seg_end, next_end)

    start_s = max(0.0, seg_start - 2.0)
    end_s = max(start_s + 5.0, seg_end + 3.0)
    if total_end > 0:
        end_s = min(end_s, total_end)

    return f"[{format_mm_ss(start_s)} - {format_mm_ss(end_s)}]", start_s, source_tag


def fetch_doc_comments(service, file_id: str) -> list[dict]:
    if not file_id:
        return []
    all_comments: list[dict] = []
    page_token = None
    while True:
        resp = (
            service.comments()
            .list(
                fileId=file_id,
                pageSize=100,
                pageToken=page_token,
                includeDeleted=False,
                fields="nextPageToken,comments(id,content,author(displayName),createdTime,resolved,quotedFileContent(value))",
            )
            .execute(num_retries=RETRIES)
        )
        all_comments.extend(resp.get("comments", []) or [])
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return all_comments


def format_feedback_block(entry: dict) -> str:
    tags = []
    if entry.get("resolved"):
        tags.append("[RESOLVED]")
    elif entry.get("is_new"):
        tags.append("[NEW]")
    tag_str = f" {' '.join(tags)}" if tags else ""

    author = entry.get("author") or "Author"
    content = (entry.get("content") or "").replace("\r\n", "\n").replace("\n", " ").strip()
    quote = (entry.get("quote") or "").replace("\r\n", "\n").replace("\n", " ").strip()
    window = entry.get("window") or "[00:00 - 00:00]"
    anchor_note = f" [{entry['anchor_source']}]" if entry.get("anchor_source") else ""

    who = f"{author}, in {entry['for']}'s copy" if entry.get("for") else author
    lines = [f'{window}{tag_str}{anchor_note} ({who}) — Comment: "{content}"']
    if quote:
        lines.append(f'  Quoted / matched passage: "{quote}"')
    return "\n".join(lines)


def parse_existing_feedback_blocks(txt_path: Path) -> list[dict]:
    if not txt_path.exists():
        return []
    raw = txt_path.read_text(encoding="utf-8")
    blocks: list[str] = []
    current: list[str] = []
    for line in raw.splitlines():
        if re.match(r"^(?:ca\.\s*)?\[\d{2}:\d{2}(?::\d{2})?\s*-\s*\d{2}:\d{2}(?::\d{2})?\]", line.strip()):
            if current:
                blocks.append("\n".join(current).strip())
                current = []
            current.append(line)
        else:
            if current:
                current.append(line)
    if current:
        blocks.append("\n".join(current).strip())

    parsed: list[dict] = []
    for blk in blocks:
        m_ts = re.search(r"\[(\d{2}:\d{2}(?::\d{2})?)\s*-", blk)
        sort_sec = parse_mm_ss_to_seconds(m_ts.group(1)) if m_ts else 0.0
        parsed.append({"text": blk, "sort_sec": sort_sec})
    return parsed


def write_sorted_feedback_file(txt_path: Path, entries_or_blocks: list) -> None:
    normalized: list[dict] = []
    for item in entries_or_blocks:
        if isinstance(item, dict) and "text" in item:
            m_ts = re.search(r"\[(\d{2}:\d{2}(?::\d{2})?)\s*-", item["text"])
            sort_sec = item.get("sort_sec")
            if sort_sec is None:
                sort_sec = parse_mm_ss_to_seconds(m_ts.group(1)) if m_ts else 0.0
            normalized.append({"text": item["text"].strip(), "sort_sec": float(sort_sec)})
        elif isinstance(item, str) and item.strip():
            m_ts = re.search(r"\[(\d{2}:\d{2}(?::\d{2})?)\s*-", item)
            sort_sec = parse_mm_ss_to_seconds(m_ts.group(1)) if m_ts else 0.0
            normalized.append({"text": item.strip(), "sort_sec": float(sort_sec)})

    normalized.sort(key=lambda x: x["sort_sec"])
    header = (
        "Feedback points from script & transcript (in timeline order)\n"
        "========================================================================\n\n"
    )
    body = "\n\n".join(x["text"] for x in normalized)
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_text(txt_path, header + (body + "\n" if body else ""))


def load_feedback_state() -> dict:
    if not FEEDBACK_STATE_FILE.exists():
        return {"episodes": {}}
    try:
        data = json.loads(FEEDBACK_STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("episodes", {})
            return data
    except Exception:
        pass
    return {"episodes": {}}


def save_feedback_state(state: dict) -> None:
    FEEDBACK_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_text(FEEDBACK_STATE_FILE, json.dumps(state, ensure_ascii=False, indent=2))


def notify_macos(title: str, message: str) -> None:
    safe_title = title.replace('"', '\\"')
    safe_msg = message.replace('"', '\\"')
    try:
        subprocess.run(
            ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
            check=False,
        )
    except Exception:
        pass


def subject_line(subject: str) -> str:
    """The project's tag in the subject, so Recall answers a reply from that project's index only (search.mine)."""
    if PROJECT_NAME and PROJECT_TITLE:
        return re.sub(r"^\[avmapper\]\s*", f"{PROJECT_TITLE} ({PROJECT_NAME}): ", subject)
    return subject.replace("[avmapper]", f"[avmapper · {PROJECT_NAME}]") if PROJECT_NAME else subject


def send_email(subject: str, body: str, picture: bytes | None = None, html_body: str | None = None,
               to: str | None = None, *, chart: bytes | None = None,
               message_id: str | None = None) -> bool:
    to = to or EMAIL_RECEIVER
    if not (SMTP_SERVER and EMAIL_SENDER and EMAIL_PASSWORD and to):
        print("Note: email skipped, AVMAPPER_EMAIL_SENDER / _PASSWORD / _RECEIVER not set.")
        return False
    msg = EmailMessage()
    # The incoming subject of a Recall reply already carries the correct project tag.
    msg["Subject"] = subject if message_id else subject_line(subject)
    if message_id:
        msg["Message-ID"] = message_id
    msg["From"] = EMAIL_SENDER
    msg["To"] = to
    msg.set_content(body)
    html_body = html_body or rendering.optional("mail formatting", lambda: plain_html(body))  # no mail as a bare text dump
    if html_body:  # same text in the look of the timeline page, with the picture inline
        msg.add_alternative(html_body, subtype="html")
        for cid, data in (("timeline", picture), ("distribution", chart)):
            if data:
                msg.get_payload()[1].add_related(data, "image", "png", cid=f"<{cid}>")
    accepted = False
    try:
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, timeout=60) as smtp:
            smtp.login(EMAIL_SENDER, EMAIL_PASSWORD)
            try:
                refused = smtp.send_message(msg)
            except OSError as exc:
                # A definite SMTP rejection can be retried. A lost connection needs reconciliation.
                if message_id and (isinstance(exc, smtplib.SMTPServerDisconnected)
                                   or not isinstance(exc, smtplib.SMTPException)):
                    raise recall_delivery.DeliveryUnknown from exc
                raise
            accepted = not refused
    except (OSError, ValueError) as exc:
        # SMTP may fail on QUIT after the server has already accepted the message.
        print(f"Mail transport error ({error_hint(exc)}).")
    return accepted


def load_project_index(service, script_texts: list | None = None, scripts: list | None = None) -> dict:
    """Read the project folder (Drive and/or local), classify the documents, parse the plan.
    The result holds private project data and is cached only locally in .cache/ (gitignored)."""
    sources: list[tuple[str, str, dict | None]] = []
    exports = {"application/vnd.google-apps.document": "text/plain", "application/vnd.google-apps.spreadsheet": "text/csv"}
    for f in walk(service, PROJECT_FOLDER_ID):
        name, mime = f.get("name", ""), f.get("mimeType") or ""
        try:
            if mime in exports:
                data = service.files().export(fileId=f["id"], mimeType=exports[mime]).execute(num_retries=RETRIES)
                text = data.decode("utf-8", errors="ignore") if isinstance(data, bytes) else str(data)
                sources.append((f["folder"] + name + (".csv" if mime.endswith("spreadsheet") else ".txt"), text, f))
            elif Path(name).suffix.lower() in {".txt", ".md", ".csv", ".tsv", ".docx", ".pdf"}:
                local = download_file(service, f["id"], document_path(f, name))
                sources.append((f["folder"] + name, read_text(local), f))
        except Exception as exc:
            print(f"Drive document skipped ({error_hint(exc)}).")
    if PROJECT_DIR and Path(PROJECT_DIR).is_dir():
        sources += [(str(p.relative_to(PROJECT_DIR)), read_text(p), None)
                    for p in sorted(Path(PROJECT_DIR).rglob("*")) if p.is_file()]
    sources = [entry for entry in sources if entry[1].strip()]
    index = build_index([(name, text) for name, text, _ in sources])
    known = {s["id"]: s for s in scripts or [] if s.get("id")}
    for d, (name, text, source) in zip(index["documents"], sources, strict=True):
        d["id"] = source["id"] if source else None
        if d["kind"] != "script":
            continue
        if script_texts is not None:
            script_texts.append((name, text))  # never put raw text in the project index
        if source and scripts is not None and (source.get("mimeType") == "application/vnd.google-apps.document"
                                               or Path(name).suffix.lower() in SCRIPT_EXTENSIONS):
            if source["id"] in known:
                known[source["id"]]["folder"] = source["folder"]
            else:
                candidate = dict(source, project_only=True)
                scripts.append(candidate)
                known[source["id"]] = candidate
    cache = CACHE_DIR / "project_index.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    atomic_text(cache, json.dumps(index, ensure_ascii=False, indent=2))
    return index


def timeline_kind(rep: dict) -> str:
    """Colour family on the timeline."""
    if rep.get("content") == "ambience":
        return "ambience"
    if rep.get("source_type") in ("voice_memo", "messenger"):
        return "memo"
    if rep.get("source_type") == "remote" or (rep.get("session") or {}).get("kind") == "multitrack_interview":
        return "interview"
    return {"studio": "studio", "field_recorder": "field"}.get(rep.get("source_type"), "other")


def local_time(created: str) -> str:
    """Drive's createdTime (UTC, "…Z") as local time in the archive's format."""
    return datetime.fromisoformat(created.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%dT%H:%M:%S")


def upload_dates(archive: dict, items: list[dict]) -> bool:
    """Archive entries without a recording date get their upload date (Drive id from the link, or the local path).
    True if anything changed."""
    uploaded = {k: f["createdTime"] for f in items if f.get("createdTime") for k in (f.get("id"), str(f.get("path") or "")) if k}
    changed = False
    for original, a in archive.items():
        m = re.search(r"/d/([\w-]+)", a.get("drive_link") or "")
        created = uploaded.get(m[1] if m else None) or uploaded.get(original)
        if not a.get("recorded_at") and created:
            a["recorded_at"], changed = local_time(created), True
    return changed


def timeline_link() -> str:
    """Gmail drops file:// links, so the page is served on this Mac: http://localhost stays clickable in the mail.
    Starts a tiny server on first use; it lives until the Mac restarts, the next mail starts it again.
    A port another app already uses is skipped: only a server that really returns the page counts."""
    for port in range(TIMELINE_PORT, TIMELINE_PORT + 10):
        url = f"http://localhost:{port}/{TIMELINE.name}"
        try:
            if urllib.request.urlopen(url.replace("localhost", "127.0.0.1"), timeout=1).read(15).startswith(b"<!DOCTYPE"):
                return url
        except urllib.error.HTTPError:
            continue  # someone else's server on this port
        except OSError:  # port free: start ours, bound to 127.0.0.1 only, nobody else on the network sees the page
            subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                              "--directory", str(TIMELINE.parent)], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return url
    return ""


def mail_graphics(archive: dict, new: list[str]) -> tuple[bytes | None, bytes | None]:
    return rendering.optional("update graphics", lambda: rendering.images(archive, new, ANALYSIS_PYTHON, LANG),
                              (None, None))


def notify_new_recordings(processed: list[dict], archive: dict | None = None, project: dict | None = None,
                          checks: list[dict] | None = None, missing: int = 0, *, timeline_ready: bool = True) -> bool:
    by_session: dict[str, list[dict]] = {}
    for p in processed:
        key = ((p.get("report") or {}).get("session") or {}).get("id") or p["file"].get("id") or p["file"].get("name")
        by_session.setdefault(key, []).append(p)
    parts = [session_text([p.get("report") or {"file": p["file"].get("name")} for p in group],
                          {} if SHARED_FOLDER_ID else group[0].get("workspace") or {},  # no local paths for customers
                          [p["file"].get("webViewLink", "") for p in group],
                          plan=group[0].get("plan"))
             for group in by_session.values()]
    if not SHARED_FOLDER_ID:
        reviews = {r["episode"]: r for p in processed if (r := p["report"].get("script_review"))}
        parts.extend(f"{key} · {note}" for key, r in reviews.items() if (note := editorial.notice(r, LANG)))
    shown = [p["report"].get("display_name") or p["file"].get("name") for p in processed]
    body = "\n\n――――――――――\n\n".join(parts) + "\n"
    if not archive:
        return send_email(subject(shown), body + f"\n{search.FOOTER}\n")
    new = []
    for group in by_session.values():  # who recorded what with whom: plan names, else known voices, in track order
        reps = [p["report"] for p in group]
        names = (group[0].get("plan") or {}).get("names") or {}
        people = list(dict.fromkeys([(names.get(track_key(r)) or {}).get("name") for r in reps]
                                    + [v.get("name") for r in reps for v in r.get("speakers") or []]))
        kind = next((timeline_kind(r) for r in reps if timeline_kind(r) != "ambience"), "ambience")
        if kind == "interview" and any(r.get("source_type") == "studio" for r in reps):
            kind = "studio_interview"
        if all(r.get("source_app") == "whatsapp" for r in reps):
            kind = "whatsapp"
        new.append((kind, [n for n in people if n], reps[0].get("recorded_at")))
    figures = rendering.optional("timeline totals", lambda: timeline.status(archive))
    store = questions.load(CACHE_DIR)
    counts = questions.counts(processed, store, missing + sum(len((p.get("plan") or {}).get("missing") or []) for p in processed))
    url = "" if SHARED_FOLDER_ID or not timeline_ready else rendering.optional("timeline link", timeline_link, "")
    rows = rendering.optional("recording types", lambda: timeline.distribution(archive, LANG), [])
    checklist = questions.checklist_text(checks or [], counts, archive, LANG)
    if figures is None:
        return send_email(subject(shown), f"{checklist}\n\n{body}\n{search.FOOTER}\n")
    body += f"\n{status_text(figures, project or {}, date.today())}\n"
    if rows:
        caption = "Dateilaufzeit" if LANG == "de" else "File duration"
        body += caption + ": " + ", ".join(f"{r['label']} {timeline.minutes(r['seconds'])} min" for r in rows) + "\n"
    body += f"{url}\n\n{search.FOOTER}\n"
    picture, chart = mail_graphics(archive, [str(p["original"]) for p in processed])
    title = headline(figures["sessions"], new)
    # the check list right under the headline: at most three questions, the rest waits silently in .cache/questions.json
    body = title + "\n\n" + (checklist + "\n\n――――――――――\n\n" if checklist else "") + body
    html_text = "\n\n――――――――――\n\n".join(parts) + "\n\n" + status_text(figures, project or {}, date.today(), archive=False)

    def formatted_mail():
        return mail_html(title, html_text, figures, url, bool(picture), lang=LANG,
                          extra=questions.checklist_html(checks or [], counts, archive, LANG),
                          summary=update_summary([k for k, _, _ in new], len(processed), LANG),
                          rows=rows, chart=bool(chart))

    html_body = rendering.optional("HTML mail", formatted_mail)
    if html_body:
        return send_email(subject(shown), body, picture, html_body, chart=chart)
    return send_email(subject(shown), body)


def notify_feedback_email(episode_name: str, entries: list[dict]) -> None:
    items = feedback_digest(entries, RECEIVER_NAME)
    if not items:  # only resolved points or notes for someone else: no mail
        return
    subj, text, html_body = feedback_mail(episode_name, items)
    send_email(subj, text, html_body=html_body)


def sync_episode_feedback(
    service,
    script_file_info: dict | None,
    episode_dir: Path,
    audio_path: Path,
    is_initial_run: bool = False,
    script_text: str | None = None,
    versions: list[dict] | None = None,
    recording_id: str | None = None,
) -> dict:
    """versions: the script's copies [{id, owner}] (one per person); each comment is filed under its copy's owner."""
    ep_dir = Path(episode_dir)
    feedback_file = ep_dir / "Feedback_Marker.txt"
    new_count = 0

    if not script_file_info or not script_file_info.get("id"):
        return {"feedback_file": str(feedback_file) if feedback_file.exists() else None, "new_count": 0}

    state = load_feedback_state()
    ep_key = str(ep_dir.resolve())
    ep_state = state.setdefault("episodes", {}).setdefault(ep_key, {"known_comment_ids": []})
    known_ids = set(ep_state.get("known_comment_ids", []))

    raw_comments = [dict(c, _for=v.get("owner")) for v in versions or [{"id": script_file_info["id"]}]
                    for c in fetch_doc_comments(service, v["id"])]
    new_raw = [c for c in raw_comments if c.get("id") and c.get("id") not in known_ids]
    if not new_raw:
        return {"feedback_file": str(feedback_file) if feedback_file.exists() else None, "new_count": 0}

    segments = transcribe_with_segments(audio_path, recording_id)

    resolved_script_text = script_text
    if not resolved_script_text and ep_dir.exists():
        for candidate in ep_dir.iterdir():
            if candidate.is_file() and candidate.suffix.lower() in {".txt", ".md"} and candidate.name != "Feedback_Marker.txt":
                try:
                    resolved_script_text = candidate.read_text(encoding="utf-8", errors="ignore")
                    break
                except Exception:
                    pass

    newly_formatted: list[dict] = []
    entries: list[dict] = []
    seen: set[tuple] = set()
    for c in new_raw:
        known_ids.add(c["id"])
        # Drive returns the quoted passage HTML-escaped (&#252;)
        quote = html.unescape(((c.get("quotedFileContent") or {}).get("value") or "").strip())
        content = html.unescape((c.get("content") or "").strip())
        if (quote, content, bool(c.get("resolved"))) in seen:  # the same comment in another person's script copy
            continue
        seen.add((quote, content, bool(c.get("resolved"))))
        window, sort_sec, anchor_source = estimate_time_window(
            quote,
            segments,
            fallback_comment=content,
            script_text=resolved_script_text,
        )
        entry = {
            "id": c.get("id"),
            "author": ((c.get("author") or {}).get("displayName")) or "Author",
            "content": content,
            "quote": quote,
            "window": window,
            "anchor_source": anchor_source,
            "resolved": bool(c.get("resolved", False)),
            "is_new": not is_initial_run,
            "sort_sec": sort_sec,
            "for": c.get("_for"),
        }
        newly_formatted.append({"text": format_feedback_block(entry), "sort_sec": sort_sec})
        entries.append(entry)
        if not is_initial_run:
            new_count += 1

    ep_state["known_comment_ids"] = sorted(known_ids)
    ep_state["script_id"] = script_file_info["id"]
    ep_state["episode_dir"] = str(ep_dir.resolve())
    existing_blocks = parse_existing_feedback_blocks(feedback_file)
    # A previous run may have published the marker file just before it stopped.
    written = {block["text"].strip() for block in existing_blocks}
    combined = existing_blocks + [b for b in newly_formatted if b["text"].strip() not in written]
    write_sorted_feedback_file(feedback_file, combined)
    save_feedback_state(state)

    if not is_initial_run and new_count > 0:
        notify_feedback_email(ep_dir.name, entries)
        notify_macos("avmapper", f"{new_count} new feedback markers for {ep_dir.name}")

    return {
        "feedback_file": str(feedback_file),
        "new_count": new_count,
    }


def load_seen_state() -> dict:
    if not STATE_FILE.exists():
        return {"seen_ids": []}
    # Do not silently replace an unreadable state with an empty archive.
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    if isinstance(data, list):  # old format: plain list of IDs
        data = {"seen_ids": data}
    if (not isinstance(data, dict) or not isinstance(data.get("seen_ids", []), list)
            or not all(isinstance(item, str) for item in data.get("seen_ids", []))):
        raise ValueError(f"Invalid recording state: {STATE_FILE}")
    data.setdefault("seen_ids", [])
    return data


def save_seen_state(state: dict) -> None:
    atomic_text(STATE_FILE, json.dumps(state, ensure_ascii=False, indent=2))


def gather_sources(service) -> tuple[list[dict], list[dict], dict]:
    """Step 1: recordings (Drive, local folders, external drives) and scripts. Returns (audio_items, scripts, mounted)."""
    recordings = walk(service, RECORDINGS_FOLDER_ID)  # subfolders too (e.g. "done")
    scripts = list_files(service, SCRIPTS_FOLDER_ID)
    if SHARED_FOLDER_ID:  # recordings and scripts anywhere in the shared folder
        recordings = walk(service, SHARED_FOLDER_ID)
        scripts = [f for f in recordings if Path(f.get("name", "")).suffix.lower() in SCRIPT_EXTENSIONS
                   or f.get("mimeType") == "application/vnd.google-apps.document"]

    audio_items = []
    for f in recordings:
        name = f.get("name", "")
        ext = Path(name).suffix.lower()
        mime = (f.get("mimeType") or "").lower()
        if ext in AUDIO_EXTENSIONS | VIDEO_EXTENSIONS or mime.startswith(("audio/", "video/")):
            owner_email = ""
            owners = f.get("owners") or []
            if owners:
                owner_email = (owners[0].get("emailAddress") or "").lower()
            if ALLOWED_UPLOADER_EMAIL and owner_email and owner_email != ALLOWED_UPLOADER_EMAIL.lower():
                continue
            audio_items.append(f)
    local_items, mounted = sources.scan(SOURCES, AUDIO_EXTENSIONS | VIDEO_EXTENSIONS)
    audio_items += local_items

    # Check the whole listing, including previously seen files, for ambiguous mirror paths.
    if RECORDINGS_DIR:
        resolve_mirrors(audio_items)
    return audio_items, scripts, mounted


def load_context(service, scripts: list[dict], audio_items: list[dict],
                 script_texts: list | None = None) -> tuple[dict, list[dict], list[dict], dict]:
    """Step 2: project documents, plan, release rhythm and archive; adds local scripts. Returns (project, plan, planned, archive)."""
    project = load_project_index(service, script_texts, scripts) if (PROJECT_FOLDER_ID or PROJECT_DIR) else {}
    if WORKSPACE_DIR and Path(WORKSPACE_DIR).is_dir():
        project["workspace"] = workspace_scan.scan(Path(WORKSPACE_DIR), {RECORDINGS_LINKS_DIR.name, EDIT_DIR.name},
                                                   [d["name"] for d in project.get("documents") or [] if d.get("kind") == "script"])
        (CACHE_DIR / "project_index.json").parent.mkdir(parents=True, exist_ok=True)
        atomic_text(CACHE_DIR / "project_index.json", json.dumps(project, ensure_ascii=False, indent=2))
    plan = project.get("plan") or []
    if PROJECT_DIR:  # scripts in a local project folder (e.g. on an external drive) count like the Drive ones
        scripts += [{"name": Path(d["name"]).name, "folder": str(Path(d["name"]).parent) + "/",
                     "path": Path(PROJECT_DIR) / d["name"]}
                    for d in project.get("documents") or [] if d["kind"] == "script" and (Path(PROJECT_DIR) / d["name"]).is_file()]
    # release rhythm from the show's public feed: planned recordings and deadlines on the timeline page
    planned = [] if SHARED_FOLDER_ID else releases.events(releases.plan(CACHE_DIR))
    archive = json.loads(ARCHIVE_INDEX.read_text(encoding="utf-8")) if ARCHIVE_INDEX.exists() else {}
    if upload_dates(archive, audio_items):  # older undated entries: place them on their upload day once
        atomic_text(ARCHIVE_INDEX, json.dumps(archive, ensure_ascii=False, indent=2))
        rendering.page(TIMELINE, lambda: timeline.html(archive, planned))
    return project, plan, planned, archive


def send_heads_ups(state: dict, plan: list[dict], archive: dict, audio_items: list[dict], mounted: dict) -> list[dict]:
    """Heads-ups that need no new recording: missed appointments and unplugged drives. Returns the missed ones."""
    # Heads-up once per planned appointment that has no recording (also on days without new files)
    alerted = set(state.get("missed_alerted", []))
    missed = [e for e in missed_recordings(plan, [a["recorded_at"] for a in archive.values() if a.get("recorded_at")],
                                           [f["createdTime"] for f in audio_items if f.get("createdTime")], date.today())
              if f"{e['date']} {e.get('time')}" not in alerted]
    if missed and send_email(*missed_text(missed)):
        state["missed_alerted"] = sorted(alerted | {f"{e['date']} {e.get('time')}" for e in missed})
        save_seen_state(state)

    drives = json.loads(DRIVES_FILE.read_text(encoding="utf-8")) if DRIVES_FILE.exists() else {}
    away = sources.update_memory(drives, mounted, archive)
    if not away or send_email(*drives_text(away)):  # unsent: stays unreported, retried next run
        DRIVES_FILE.parent.mkdir(parents=True, exist_ok=True)
        atomic_text(DRIVES_FILE, json.dumps(drives, ensure_ascii=False, indent=2))
    return missed


def resolve_mirrors(items: list[dict]) -> None:
    """Use a Drive mirror only for a unique relative path. Drive permits duplicate names."""
    root = Path(RECORDINGS_DIR).expanduser().resolve()
    candidates = {}
    for item in items:
        if item.get("path"):
            continue
        item["mirror"] = None
        item.pop("mirror_version", None)
        candidate = (root / item.get("folder", "") / item["name"]).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            st = candidate.stat()
            if item.get("size") is not None and str(st.st_size) != str(item["size"]):
                continue
            candidates.setdefault((st.st_dev, st.st_ino), []).append((item, candidate, sources.file_version(st)))
    for matches in candidates.values():
        if len({item["id"] for item, _, _ in matches}) == 1:
            for item, path, version in matches:
                item["mirror"], item["mirror_version"] = path, version


def process_new(service, new_items: list[dict], scripts: list[dict], seen_ids: set) -> list[dict]:
    """Step 3: prepare new recordings. Completion is recorded only after indexing."""
    seen_ids = set(seen_ids)  # deduplicate this batch without acknowledging it on disk
    processed: list[dict] = []
    failed: list[str] = []
    if RECORDINGS_DIR and any("mirror" not in f and not f.get("path") for f in new_items):
        resolve_mirrors(new_items)
    for item in new_items:
        file_id = item["id"]
        if file_id in seen_ids:
            continue
        key = recording_key(file_id)
        name = item["name"]
        mirrored = item.get("mirror")
        is_video = Path(name).suffix.lower() in VIDEO_EXTENSIONS or (item.get("mimeType") or "").startswith("video/")
        if is_video and not item.get("path") and not (mirrored and mirrored.is_file()):
            print(f"Skipping video {name}: read only from a local source or the Drive mirror, never downloaded")
            continue  # stays unseen: picked up once the mirror has it
        local_audio = item.get("path") or mirrored
        if not local_audio:
            # One directory per Drive file. Preserve recorder naming patterns for detection.
            filename = name.replace("/", "_") if name not in ("", ".", "..") else "recording"
            try:
                local_audio = download_file(service, file_id, DOWNLOAD_DIR / "by-id" / key / filename)
            except (HttpError, HttpLib2Error, OSError) as exc:
                print(f"Drive download failed ({error_hint(exc)}). Retrying on the next scan.")
                failed.append(name)
                continue
        expected = item.get("local_version") or item.get("mirror_version")
        try:
            segments = transcribe_with_segments(local_audio, key)
            report = describe(local_audio, scripts, segments)
            if expected and sources.file_version(local_audio.stat()) != expected:
                print("Note: audio changed during analysis. Retrying next scan.")
                continue
        except (FileNotFoundError, PermissionError):
            if sources.availability(local_audio) == "available":
                raise
            print(f"Note: recording {sources.availability(local_audio)}. Retrying next scan.")
            continue
        report["recording_id"] = key
        report["_source_folder"] = str(local_audio.parent) if item.get("path") else item.get("parent_id") or item.get("folder", "")
        if not report.get("recorded_at") and item.get("createdTime"):  # no date in the file or its name: the upload day
            report["recorded_at"], report["time_source"] = local_time(item["createdTime"]), "upload"
        matched_script = report.pop("_script")
        local_script: Path | None = None
        script_text: str | None = None

        if matched_script and matched_script.get("id"):
            try:
                s_name = matched_script.get("name", "script")
                s_ext = Path(s_name).suffix.lower() or ".txt"
                if (matched_script.get("mimeType") or "") == "application/vnd.google-apps.document":
                    safe = re.sub(r'[\\/:]+', "_", s_name)
                    target_script = document_path(matched_script, f"{safe}.txt")
                    target_script.parent.mkdir(parents=True, exist_ok=True)
                    data = service.files().export(fileId=matched_script["id"], mimeType="text/plain").execute(num_retries=RETRIES)
                    atomic_text(target_script, data.decode("utf-8") if isinstance(data, bytes) else str(data))
                    local_script = target_script
                else:
                    target_script = document_path(matched_script, s_name if Path(s_name).suffix else f"{s_name}{s_ext}")
                    local_script = download_file(service, matched_script["id"], target_script)
            except (HttpError, HttpLib2Error, OSError) as exc:
                print(f"Drive script download failed ({error_hint(exc)}). Retrying on the next scan.")
                failed.append(name)
                continue
            if local_script.suffix.lower() in {".txt", ".md"}:
                script_text = local_script.read_text(encoding="utf-8", errors="ignore")
        elif matched_script and matched_script.get("path"):
            local_script = matched_script["path"]
            script_text = read_text(local_script) or None

        report["script_fidelity"] = script_fidelity(segments, script_text)
        seen_ids.add(file_id)
        processed.append({"file": item, "script": matched_script, "local_script": local_script, "script_text": script_text,
                          "report": report, "original": local_audio,
                          "transcript": " ".join(s.get("text", "") for s in segments)})

    if failed:
        notify_macos("avmapper: Drive error", f"{len(failed)} file(s) skipped, retried next run: {', '.join(failed)}"[:180])
    return processed


def pending_edit(session: dict) -> Path:
    """Only reuse unfinished work for exactly the same set of recordings."""
    key = recording_key(json.dumps(sorted(session["files"])))
    return CACHE_DIR / "pending_edits" / f"{key}.json"


def resume_edit(checkpoint: Path) -> dict | None:
    if checkpoint.is_file():
        workspace = json.loads(checkpoint.read_text(encoding="utf-8"))
        folder = Path(workspace["episode_dir"])
        if folder.is_dir() and not folder.is_symlink() and folder.parent == EDIT_DIR:
            return workspace
    return None


def assign_sessions(service, processed: list[dict], project: dict, plan: list[dict], archive: dict,
                    is_initial_run: bool) -> tuple[list[dict], dict, str | None]:
    """Step 4: sessions, episode folders, plan and voice matching. Returns (sessions, library, daw_name)."""
    # Project memory: known people with voice fingerprint, role, register, usual device, setting and plan locations.
    # Real names: private, local only, gitignored
    voices_file = CACHE_DIR / "voices.json"
    home = project.get("homes") or {}  # where people live, read from the scripts
    library = json.loads(voices_file.read_text(encoding="utf-8")) if voices_file.exists() else {}
    memory = production_memory(project, library, archive)
    for p in processed:
        p["report"]["speakers"] = speakers(p["report"], library)
    link_double_enders([p["report"] for p in processed])
    sessions = chain_takes(group_sessions([p["report"] for p in processed]), [p["report"] for p in processed])
    # the editor's DAW: the newest project file on this Mac, else the installed app
    daw_name = DAW or daw.detect([SCHNITT_DIR, Path(PROJECT_DIR) if PROJECT_DIR else None,
                                  Path.home() / "Music", Path.home() / "Documents"])
    by_track = {track_key(p["report"]): p for p in processed}
    for g in sessions:
        members = [by_track[key] for key in g["files"]]
        # one folder and one Logic project per session: all its tracks (other mics, recorders, camera) link in there
        lead = next((p for p in members if p["script"]), None) or max(  # a sound track leads, the camera follows
            members, key=lambda p: (p["report"].get("source_type") != "camera", p["report"].get("duration_s") or 0))
        lead_audio, local_script = lead["original"], lead["local_script"]
        _, episode_slug = build_episode_names(lead_audio, local_script)
        parts = lead["report"]["name_parts"]
        # Retake, pickup, part 2 ...: into the existing episode folder, never a new one
        existing = find_episode_dir(episode_slug, parts["code"]) if parts["addition"] else None
        checkpoint = pending_edit(g)
        workspace = resume_edit(checkpoint)
        if workspace:
            episode_dir = Path(workspace["episode_dir"])
            workspace["_resuming"] = True
        elif existing:
            episode_dir, logic = existing, next(existing.glob("*.logicx"), None)
            workspace = {"episode_dir": str(existing), "logic_path": str(logic) if logic else None, "added": parts["addition"]}
        else:
            episode_dir = EDIT_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_{episode_slug}"
            # Importing another take on the same day must never replace a previous edit.
            base, number = episode_dir, 1
            while episode_dir.exists() or episode_dir.is_symlink():
                number += 1
                episode_dir = base.with_name(f"{base.name} ({number})")
            workspace = create_episode_logic_workspace(episode_dir, lead_audio, local_script,
                                                       with_template=daw_name in (None, "logic"))
        if workspace.get("error"):
            print(f"Logic setup error for {lead['file']['name']}: {workspace['error']}")
        elif not workspace.get("_resuming"):
            atomic_text(checkpoint, json.dumps(workspace))
        if not workspace.get("added"):  # the markers belong to the first take
            sid = (lead["script"] or {}).get("id")
            fam = next((f for f in project.get("families") or [] if sid and any(
                d.get("id") == sid and d["name"] in {c["name"] for c in f["copies"]} for d in project.get("documents") or [])), None)
            ids = {d["name"]: d.get("id") for d in project.get("documents") or []}
            versions = [{"id": ids[c["name"]], "owner": c["owner"]} for c in fam["copies"] if ids.get(c["name"])] if fam else None
            sync_episode_feedback(service, lead["script"], episode_dir, lead_audio,
                                  is_initial_run=is_initial_run, script_text=lead["script_text"], versions=versions,
                                  recording_id=lead["report"].get("recording_id"))
        for p in members:
            p["workspace"], p["episode_dir"] = workspace, episode_dir
        reps = [p["report"] for p in members]
        # no plan entry: fall back to the setup read from the scripts (e.g. a solo show with one host)
        entry = match_plan(reps, plan, project.get("documents"))
        if not entry and (mem := match_by_name(reps, memory["entries"])) and mem["matched_by"] == "file_name":
            entry = dict(mem, matched_by="memory")  # no plan entry: the people avmapper derived itself
        check = plan_check(reps, entry, library) or setup_check(reps, project.get("setup"), library)
        ask = None if entry else plan_question(reps, plan)
        if ask:  # ambiguous: ask in the update mail instead of guessing
            reps[0].setdefault("tips", []).append(ask)
        for r in reps:  # found through the file name it stays the name signal; date or sound make it a second one
            r["stage"], r["signals"] = confidence(r, planned=bool(entry) and entry["matched_by"] in ("recorded_at", "place"))
        for p in members:  # only voice-confirmed or unambiguous names teach the memory, never plan order
            rep = p["report"]
            n = (check.get("names") or {}).get(track_key(rep))
            if n and n.get("by") in ("voice", "deduced"):
                if rep.get("_voices"):
                    learn(library, n["name"], rep["_voices"][0]["vec"])
                remember(library, n, rep, (check.get("entry") or {}).get("location") or home.get(n["name"]))
            elif not n and rep.get("content") == "speech":
                main = (rep.get("speakers") or [{}])[0]
                if main.get("name") and main.get("share", 0) >= 0.8:  # recognised by voice alone: certain too
                    remember(library, {"name": main["name"]}, rep, home.get(main["name"]))
                elif not main.get("name") and (hint := guess_person(rep, library, p["transcript"])):
                    t = TEXT[LANG]  # a hint with confidence: the update mail asks instead of assigning
                    rep.setdefault("tips", []).append(dict(hint, role=t["roles"].get(hint["role"], ""),
                                                           why=[t["why"].get(w, w) for w in hint["why"]]))
        if g.get("parts"):
            reps[0].setdefault("tips", []).append({"code": "parts", "parts": len(g["parts"])})
        mt = multitrack_check([p["report"] for p in members], g.get("sync"))
        g["lead_share"], g["bleed"] = mt.get("lead_share"), mt.get("bleed") or []
        for p in members:
            p["report"]["session"], p["plan"] = g, check
            p["report"]["plan_match"] = {"kind": check.get("kind"), "missing": check.get("missing")} if check else None
            # for speaker diarization: how many voices this production usually has
            p["report"]["expected_speakers"] = (check.get("expected_speakers")
                                                or (project.get("setup") or {}).get("expected_speakers"))
    return sessions, library, daw_name


def analysis_fields(item: dict) -> dict:
    """Derived values only. Keep editorial corrections and session links on refresh."""
    rep, source = item["report"], item["file"]
    drive = source.get("drive") or {}
    room = (rep.get("room") or {}).get("place")
    return {
        "recording_id": rep.get("recording_id"), "source_version": sources.version(source),
        "drive_link": source.get("webViewLink"), "drive": drive.get("name"), "drive_id": drive.get("id"),
        "folder": source.get("folder"), "recorded_at": rep.get("recorded_at"), "duration_s": rep.get("duration_s"),
        "kind": timeline_kind(rep), "outdoors": (room or "").startswith("outdoors"),
        "score": (rep.get("quality") or {}).get("score"), "script": rep.get("script"), "transcript": item["transcript"],
        "source": rep.get("source_type"), "source_app": rep.get("source_app"), "device": rep.get("device"),
        "sounds": [lb for lb, _ in rep.get("sounds") or []], "places": rep.get("places") or [room],
        "story": story(rep, TEXT[LANG])}


def refresh_versions(service, audio_items, scripts, archive, indexed):
    """Refresh changed originals without re-exporting edits, learning voices or sending new-recording mail."""
    changed, baseline = [], False
    for item in audio_items:
        if not item.get("id") or not (version := sources.version(item)):
            continue
        old = indexed.get(recording_key(item["id"]))
        if old is None:
            continue
        entry = archive[old]
        if not entry.get("source_version"):
            # Avoid a one-off full archive transcription on upgrade.
            entry["source_version"] = version
            baseline = True
        elif entry["source_version"] != version:
            changed.append(item)
    updates = process_new(service, changed, scripts, set()) if changed else []
    for item in updates:
        old = indexed[item["report"]["recording_id"]]
        entry = archive.pop(old)
        fields = analysis_fields(item)
        if entry.get("kind") == "interview" and entry.get("session"):
            fields["kind"] = "interview"
        entry.update(fields)
        archive[str(item["original"])] = entry
    if updates or baseline:
        atomic_text(ARCHIVE_INDEX, json.dumps(archive, ensure_ascii=False, indent=2))
    if updates:
        print(f"Updated analysis for {len(updates)} changed recording(s).")
    return updates


def write_index(processed: list[dict], sessions: list[dict], archive: dict, planned: list[dict], daw_name: str | None) -> bool:
    """Step 5: display names, links to the originals, reports, archive index, rough cuts and timeline page."""
    # Resolve labels before writing any report. Separate simultaneous same-name tracks
    # in the DAW, while keeping consecutive parts of a stopped recorder on one lane.
    labels = {}
    for p in processed:
        rep = p["report"]
        label = display_name(rep, ((p.get("plan") or {}).get("names") or {}).get(track_key(rep)))
        group = rep.get("session") or {}
        k = (group.get("id"), rep["file"].casefold(), label)
        labels[k] = labels.get(k, 0) + 1
        rep["display_name"] = label if labels[k] == 1 else f"{label} ({labels[k]})"
        group.setdefault("display_names", {})[track_key(rep)] = rep["display_name"]
    for p in processed:
        rep, ws, original = p["report"], p["workspace"], p["original"]
        rep["original"], rep["drive_link"] = str(original), p["file"].get("webViewLink")
        if p["episode_dir"].exists():
            link_original(RECORDINGS_LINKS_DIR / p["episode_dir"].name, original, rep["display_name"])
            logic = Path(ws.get("logic_path") or "")
            if ws.get("logic_path") and logic.is_dir():
                link_original(logic / "Media" / "Audio Files", original, rep["display_name"])
            several = len((rep.get("session") or {}).get("files") or []) > 1  # one report per track in a shared folder
            report_name = f"avmapper_report ({Path(rep['file']).stem}).json" if several else "avmapper_report.json"
            target = p["episode_dir"] / report_name
            if ws.get("added") or (target.exists() and
                    json.loads(target.read_text(encoding="utf-8")).get("recording_id") != track_key(rep)):
                target = p["episode_dir"] / f"avmapper_report ({Path(rep['file']).stem} {track_key(rep)[:12]}).json"
            atomic_text(target, json.dumps({k: v for k, v in rep.items() if not k.startswith("_")},
                                           ensure_ascii=False, indent=2))
        named = ((p.get("plan") or {}).get("names") or {}).get(track_key(rep))
        archive[str(original)] = {
            **analysis_fields(p), "display_name": rep["display_name"], "session": (rep.get("session") or {}).get("id"),
            "episode_dir": str(p["episode_dir"]),
            "people": sorted({v["name"] for v in rep.get("speakers") or [] if v.get("name")}
                             | ({named["name"]} if (named or {}).get("name") else set())),
            "unassigned": not rep.get("script") and not named}
    # rough cut: every track of a session in place, in the editor's DAW, plus an AAF to share
    by_track = {track_key(p["report"]): p for p in processed}
    for g in sessions:
        members = [by_track[key] for key in g["files"]]
        folder, ws = members[0]["episode_dir"], members[0]["workspace"]
        if not folder.exists():
            continue
        title = folder.name.split("_", 1)[-1] + (f" {ws['added']} ({g['id'][:12]})" if ws.get("added") else "")  # a retake never overwrites
        for p in members:  # places, speakers and heads-ups as markers on the timeline
            person = (((p.get("plan") or {}).get("names") or {}).get(track_key(p["report"])) or {}).get("name")
            p["report"]["_marks"] = marks(p["report"], person)
        try:
            ws["daw"], ws["rough_cut"] = daw_name, [str(x) for x in daw.write(
                daw_name, folder, title, daw.layout(g, [p["report"] for p in members]), SHARE_AAF, FFMPEG,
                resume=ws.get("_resuming", False))]
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"Rough cut error ({error_hint(exc)}).")
            raise
    # Publish the archive last. Its recording IDs are the commit record if saving
    # seen_recordings.json is interrupted immediately afterwards.
    timeline_ready = rendering.page(TIMELINE, lambda: timeline.html(archive, planned))
    atomic_text(ARCHIVE_INDEX, json.dumps(archive, ensure_ascii=False, indent=2))
    for group in sessions:
        try:
            pending_edit(group).unlink(missing_ok=True)
        except OSError as exc:
            print(f"Could not remove edit checkpoint: {exc}")
    return timeline_ready


def report(state: dict, processed: list[dict], project: dict, library: dict, archive: dict, missed: list[dict],
           *, timeline_ready: bool = True) -> None:
    """Step 6: check list, avmapper's own production plan, project map, notification and update mail."""
    # questions out of the heads-ups into the check list: the three that settle the most get asked
    store = questions.load(CACHE_DIR)
    checks = questions.pick(store, questions.collect(processed), archive)
    questions.save(CACHE_DIR, store)

    # avmapper's own production plan, refreshed with this run's recordings; at most 3 new points for the mail, each once
    if project:
        project["memory"] = memory = production_memory(project, library, archive)
        atomic_text(CACHE_DIR / "project_index.json", json.dumps(project, ensure_ascii=False, indent=2))
        told = set(state.get("memory_told", []))
        points = open_points(memory, told)
        if points and processed:
            word = lambda r: TEXT[LANG]["roles"].get(r, f", {r}")[2:]  # noqa: E731
            points = [dict(x, plan=word(x["plan"]), seen=word(x["seen"])) if x["code"] == "plan_conflict" else x for x in points]
            processed[0].setdefault("plan", {}).setdefault("missing", []).extend(points)
            state["memory_told"] = sorted(told | {p["key"] for p in points})
            save_seen_state(state)
    # one map that links episodes, recordings, scripts, people and places, and shows what is still loose
    rendering.page(CACHE_DIR / "map.html", lambda: projectmap.html(archive, project))

    if processed:
        names = ", ".join(p["report"].get("display_name") or p["file"].get("name", "") for p in processed)
        notify_macos("avmapper: episode created", names[:180])
        if notify_new_recordings(processed, archive, project, checks, len(missed), timeline_ready=timeline_ready):
            print("Update mail accepted by SMTP.")


def review_scripts(script_texts: list, archive: dict, processed: list[dict]) -> None:
    """Refresh local results even on quiet scans. New reports share one result per episode."""
    docs = list(script_texts)
    recordings = archive.copy()
    for item in processed:
        name = item["report"].get("script")
        if name and item.get("script_text"):
            docs.append(((item.get("script") or {}).get("folder", "") + name, item["script_text"]))
        recordings[str(item["original"])] = {"script": name, "transcript": item.get("transcript")}
    if not docs:
        return
    results = editorial.review(docs, recordings)
    for key, result in results.items():
        note = editorial.notice(result, LANG)
        if note:
            print(f"{key} · {note}")
    atomic_text(CACHE_DIR / "script_review.json", json.dumps(results, indent=2))
    for item in processed:
        rep = item["report"]
        key = editorial.episode(str(item["original"]), rep.get("script"))
        if key in results:
            rep["script_review"] = dict(results[key], episode=key)


def error_hint(exc: Exception) -> str:
    """Never include server replies, credentials or subprocess arguments."""
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "timeout, check the connection or available resources"
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "SMTP login failed, check the sender and app password"
    if isinstance(exc, GoogleAuthError):
        return "Drive authentication failed, check credentials or sign in again"
    if isinstance(exc, HttpError):
        return f"Drive HTTP {exc.resp.status}, check access and connection"
    if isinstance(exc, sources.OutputConflict):
        return "output overlaps a read-only source, choose separate output folders"
    if isinstance(exc, ValueError):
        return "invalid configuration or saved data, check the local JSON files"
    if isinstance(exc, FileNotFoundError):
        return "file or program missing, check configured paths"
    if isinstance(exc, PermissionError):
        return "access denied, check folder permissions"
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror.splitlines()[0]
    return type(exc).__name__


class RunTimes:
    def __init__(self):
        self.seconds = dict.fromkeys(("Scan", "Transcription/analysis", "QA", "Export/mail"), 0.0)
        self.phase = "Scan"
        self.start = perf_counter()

    def switch(self, phase):
        now = perf_counter()
        self.seconds[self.phase] += now - self.start
        self.phase, self.start = phase, now

    def summary(self):
        self.switch(self.phase)
        return "Timing | " + " | ".join(f"{key} {value:.3f}s" for key, value in self.seconds.items())


def main() -> None:
    times = RunTimes()
    try:
        run(times)
    except (GoogleAuthError, HttpError, HttpLib2Error, OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"{times.phase} failed: {error_hint(exc)}.", file=sys.stderr)
        raise
    finally:
        print(times.summary())


def run(times: RunTimes) -> None:
    check_outputs(*(Path(os.environ[key]) for key in ("TMPDIR", "TMP", "TEMP") if os.environ.get(key)))
    check_outputs(CACHE_DIR, CACHE_DIR / "transcripts/by-id", CACHE_DIR / "pending_edits",
                  ARCHIVE_INDEX, TIMELINE, DRIVES_FILE, STATE_FILE, FEEDBACK_STATE_FILE,
                  DOWNLOAD_DIR, EDIT_DIR, RECORDINGS_LINKS_DIR)
    service = None if LOCAL_ONLY else get_drive_service()
    audio_items, scripts, mounted = gather_sources(service)
    state = load_seen_state()
    seen_ids = set(state.get("seen_ids", []))
    script_texts = []
    project, plan, planned, archive = load_context(service, scripts, audio_items, script_texts)
    # An interrupted state save must not cause another DAW export or voice sample.
    # Older archive entries have no recording_id. Never guess from a file name.
    indexed = {a["recording_id"]: path for path, a in archive.items() if a.get("recording_id")}
    recovered = {f["id"] for f in audio_items if f.get("id") and f["id"] not in seen_ids
                 and recording_key(f["id"]) in indexed}
    if recovered:
        seen_ids.update(recovered)
        state["seen_ids"] = sorted(seen_ids)
        save_seen_state(state)
        print(f"Recovered {len(recovered)} already indexed recording(s).")
    is_initial_run = not seen_ids
    times.switch("Export/mail")
    missed = send_heads_ups(state, plan, archive, audio_items, mounted)

    times.switch("Transcription/analysis")
    updates = refresh_versions(service, audio_items, scripts, archive, indexed)
    new_items = [item for item in audio_items if item.get("id") and item["id"] not in seen_ids]
    processed = process_new(service, new_items, scripts, seen_ids) if new_items else []
    times.switch("QA")
    if not processed:
        review_scripts(script_texts, archive, updates)
        if updates:
            times.switch("Export/mail")
            rendering.page(TIMELINE, lambda: timeline.html(archive, planned))
            rendering.page(CACHE_DIR / "map.html", lambda: projectmap.html(archive, project))
        print("No new audio recordings found.")
        return

    sessions, library, daw_name = assign_sessions(service, processed, project, plan, archive, is_initial_run)
    review_scripts(script_texts, archive, updates + processed)
    times.switch("Export/mail")
    timeline_ready = write_index(processed, sessions, archive, planned, daw_name)
    if library:
        atomic_text(CACHE_DIR / "voices.json", json.dumps(library))
    state["seen_ids"] = sorted(seen_ids.union(p["file"]["id"] for p in processed))
    save_seen_state(state)
    report(state, processed, project, library, archive, missed, timeline_ready=timeline_ready)


if __name__ == "__main__":
    try:
        main()
    except (GoogleAuthError, HttpError, HttpLib2Error, OSError, subprocess.SubprocessError, ValueError):
        sys.exit(1)  # main already reported the affected step
    import shares
    if not (SHARED_FOLDER_ID or LOCAL_ONLY) and shares.TOKEN_FILE.exists():
        shares.cli(login_requested=False)