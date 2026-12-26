"""Recording detection and script matching: metadata, source type, recording time, content, quality, sessions."""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path

import workers
from problems import warn
from storage import atomic_text, read_json

FFPROBE = os.environ.get("AVMAPPER_FFPROBE") or shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
FFMPEG = os.environ.get("AVMAPPER_FFMPEG") or shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
# Separate venv for the analysis models (PANNs, Brouhaha, DNSMOS), setup in the README
ANALYSIS_PYTHON = Path(os.environ.get("AVMAPPER_ANALYSIS_PYTHON")
                       or Path(__file__).resolve().parent / ".venv-analysis/bin/python")
# Thresholds, overridable via environment: noise floor in dBFS (stricter for studio), C50 in dB (below = audible room)
NOISE_FLOOR_STUDIO = float(os.environ.get("AVMAPPER_NOISE_FLOOR_STUDIO", "-60"))
NOISE_FLOOR_OTHER = float(os.environ.get("AVMAPPER_NOISE_FLOOR", "-50"))
C50_MIN = float(os.environ.get("AVMAPPER_C50_MIN", "15"))
# Phones and messengers compress hard: judge them by their own, milder standard
NOISE_FLOOR_MOBILE = float(os.environ.get("AVMAPPER_NOISE_FLOOR_MOBILE", "-40"))
MOBILE_MAX_S = float(os.environ.get("AVMAPPER_MOBILE_MAX_S", "120"))  # longer than this: heads-up for broadcast use


def noise_limit(kind: str | None) -> float:
    return {"studio": NOISE_FLOOR_STUDIO, "messenger": NOISE_FLOOR_MOBILE, "voice_memo": NOISE_FLOOR_MOBILE}.get(
        kind or "", NOISE_FLOOR_OTHER)

# Words that devices and apps put into file names; they say nothing about the episode
GENERIC_TOKENS = {
    "neue", "aufnahme", "new", "recording", "audio", "ptt", "voice", "memo", "sprachmemo",
    "zoom", "tascam", "wav", "m4a", "mp3", "opus", "final", "export", "bounce", "mix",
    # additions: they say which kind of take it is, not which episode
    "nachaufnahme", "neuaufnahme", "retake", "pickup", "feedback", "fix", "part", "teil",
}

# Naming convention "<show> S<season> E<episode> <title> <status>", e.g. "ABC S01 E03 Title Aufnahme Host".
# Real show codes stay in local files; any 2-8 letter/digit prefix counts.
NAME_RX = re.compile(r"^(?:\d{1,3}[ ._-]+)?(?P<show>[a-z0-9äöü]{2,8})!?[ ._-]+s(?P<season>\d{1,2})[ ._-]*e(?P<episode>\d{1,3})(?![0-9])[ _-]*(?P<rest>.*)$", re.I)
STATUS_RX = re.compile(r"\b(aufnahme|recording|master|version|mix|rohschnitt|rough cut)\b.*$", re.I)
# A take with one of these words joins the existing episode folder instead of starting a new one
ADDITION_RX = re.compile(r"\b(nachaufnahme|neuaufnahme|retake|pick-?up|feedback|fix|(part|teil)[ _-]?(\d+))\b", re.I)


def parse_name(name: str) -> dict:
    """Episode code, title, status and addition from a file or folder name. code is None off-convention."""
    stem = re.sub(r"\.[a-z][a-z0-9]{1,4}$", "", name.strip(), flags=re.I)  # file extension, if any
    stem = unicodedata.normalize("NFC", stem).replace("_", " ")
    stem = re.sub(r"^(?:(?:kopie von|copy of)\s+)+", "", stem, flags=re.I)
    add = ADDITION_RX.search(stem)
    out = {"code": None, "title": None, "status": None,
           "addition": ("part" if add.group(2) else "retake") if add else None}
    m = NAME_RX.match(stem)
    if add and add.group(2):
        out["part"] = add.group(3)
    if m:
        rest = ADDITION_RX.sub("", m["rest"]).strip(" _-")
        status = STATUS_RX.search(rest)
        out.update(code=f"{m['show'].upper()} S{int(m['season']):02d} E{int(m['episode']):02d}",
                   title=rest[:status.start()].strip(" _-") if status else rest or None,
                   status=status.group(0).strip() if status else None)
    return out


PART = re.compile(r"(?:part|teil)[ _-]*0*(\d+)", re.I)


def part_number(name: str) -> int | None:
    """Which part of a longer recording a file is, from "Part 2" or "Teil2" in its name."""
    m = PART.search(name)
    return int(m[1]) if m else None


CODE = re.compile(r"(?<![a-z])s0*(\d{1,2})[\s_.-]*e0*(\d{1,3})(?!\d)", re.I)
SHORT = re.compile(r"(?<![a-z])e(\d)(\d{2})(?!\d)", re.I)  # "E505" = season 5, episode 5


def code(text: str) -> str | None:
    """Episode code in a name, normalised: "SHOW_S05_E01", "S5E1", "E501" -> "S5E1"."""
    m = CODE.search(text) or SHORT.search(text)
    return f"S{int(m[1])}E{int(m[2])}" if m else None


# "Folge 12", "Ep12", "E05", "Staffel 5 Folge 4": an episode without the S05E04 code
SEASON = re.compile(r"(?<![a-z])(?:staffel|season)[\s_.-]*0*(\d{1,2})(?!\d)", re.I)
EPISODE = re.compile(r"(?<![a-z])(?:(?:folge|episode|ep)[\s_.-]*|e)0*(\d{1,3})(?!\d)", re.I)


def episode_key(name: str) -> tuple[str | None, int | None, int] | None:
    """(show, season, episode) as far as the name says, None without an episode number."""
    show = (parse_name(name)["code"] or "").split(" ")[0] or None
    if c := code(name):
        season, episode = c[1:].split("E")
        return show, int(season), int(episode)
    m, s = EPISODE.search(name), SEASON.search(name)
    return (show, int(s[1]) if s else None, int(m[1])) if m else None


def tokenize_name(text: str) -> set[str]:
    cleaned = re.sub(r"[^a-zA-Z0-9äöüÄÖÜß]+", " ", unicodedata.normalize("NFC", text or "").lower())
    return {tok for tok in cleaned.split() if len(tok) >= 2}


def _name_tokens(name: str) -> set[str]:
    # Default names of voice memo apps: the number is a counter, not an episode number
    if re.fullmatch(r"(neue aufnahme|new recording|recording|voice memo|sprachmemo)\s*\d*", Path(name).stem.lower()):
        return set()
    # Device words, counters like tr1/wa0001 and long digit runs (date, time) are no episode signals
    return {
        t for t in tokenize_name(Path(name).stem)
        if t not in GENERIC_TOKENS and not re.fullmatch(r"(tr|wa|take)?\d{4,}|tr\d+", t)
    }


def bext(path: Path) -> dict:
    """Recording time and device from a broadcast WAV, named like ffprobe's tags. ffprobe misses them in files from
    Logic, which leaves out the pad byte after audio of odd length."""
    with open(path, "rb") as f:
        head, long = f.read(12), 0
        if head[:4] not in (b"RIFF", b"RF64", b"BW64") or head[8:] != b"WAVE":
            return {}
        while len(chunk := f.read(8)) == 8 and all(32 <= c < 127 for c in chunk[:4]):
            size, at = int.from_bytes(chunk[4:], "little"), f.tell()
            if chunk[:4] == b"bext":
                data = f.read(338)
                text = lambda a, b: data[a:b].split(b"\0")[0].decode("latin-1").strip()  # noqa: E731
                tags = {"originator": text(256, 288), "date": re.sub(r"\D", "-", text(320, 330)),
                        "creation_time": re.sub(r"\D", ":", text(330, 338))}
                return {k: v for k, v in tags.items() if v}
            if chunk[:4] == b"ds64":  # over 4 GB: the length of the audio is here
                long = int.from_bytes(f.read(16)[8:], "little")
            if chunk[:4] == b"data" and size == 0xFFFFFFFF:
                size = long
            f.seek(at + size)
            if size % 2 and f.read(1) != b"\0":
                f.seek(at + size)
    return {}


def probe(path: Path) -> dict:
    """ffprobe data as a flat dict. Empty if ffprobe is missing or fails."""
    try:
        out = subprocess.run(
            [FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, check=True, timeout=60,
        ).stdout
        data = json.loads(out)
        own = bext(path)
    except Exception as exc:
        warn(f"no metadata for {path.name}", exc)
        return {}
    fmt = data.get("format") or {}
    audio = next((s for s in data.get("streams") or [] if s.get("codec_type") == "audio"), {})
    seconds, unclosed = float(fmt["duration"]) if fmt.get("duration") else None, False
    if seconds and (audio.get("codec_name") or "").startswith("pcm") and int(audio.get("bit_rate") or 0):
        there = path.stat().st_size * 8 / int(audio["bit_rate"])  # never closed: the header holds a placeholder, 12 hours for a few seconds
        if there < seconds * 0.99 - 1:
            seconds, unclosed = there, True
    tags = {**own, **{k.lower(): v for k, v in (fmt.get("tags") or {}).items()}}
    return {
        "codec": audio.get("codec_name"),
        "sample_rate": int(audio["sample_rate"]) if audio.get("sample_rate") else None,
        "channels": audio.get("channels"),
        "bit_rate": int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
        "duration_s": round(seconds, 2) if seconds is not None else None,
        "unclosed": unclosed,
        "video": any(s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")
                     for s in data.get("streams") or []),  # cover art in an M4A is no video
        "tags": tags,
    }


def recorded_at(name: str, info: dict) -> tuple[str | None, str]:
    """Recording time as ISO text and where it came from. Deliberately never the file system date."""
    tags = info.get("tags") or {}
    date, ctime = tags.get("date", ""), tags.get("creation_time", "")
    # For BWF, ffprobe puts origination_date into "date" and origination_time into "creation_time"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return (f"{date}T{ctime}" if re.fullmatch(r"\d{2}:\d{2}:\d{2}", ctime) else date), "bwf"
    if re.match(r"\d{4}-\d{2}-\d{2}T", ctime):
        return ctime[:19], "embedded"
    m = re.search(r"(20\d{2})-?(\d{2})-?(\d{2})(?:[-_ ]?(\d{2})-?(\d{2})-?(\d{2}))?", Path(name).stem)
    if m:
        y, mo, d, h, mi, s = m.groups()
        return (f"{y}-{mo}-{d}" + (f"T{h}:{mi}:{s}" if h else "")), "file_name"
    return None, "unknown"


# (app, source type, file name pattern); first match wins
APP_PATTERNS = [
    ("whatsapp", "messenger", r"^(ptt|aud)-\d{8}-wa\d+|^whatsapp (audio|ptt)"),
    ("telegram", "messenger", r"^(audio|voice)_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}|telegram"),
    ("signal", "messenger", r"^signal-\d{4}-\d{2}-\d{2}"),
    ("imessage", "messenger", r"^audio message"),
    ("riverside", "remote", r"riverside"),
    ("zencastr", "remote", r"zencastr"),
    ("squadcast", "remote", r"squadcast"),
    ("cleanfeed", "remote", r"cleanfeed"),
    ("zoom", "remote", r"^gmt\d{8}-\d{6}|^audio_only|^audio[a-z]+\d{5,}|zoom meeting"),
    ("teams", "remote", r"meeting recording|teams"),
    ("iphone_memo", "voice_memo", r"^(neue aufnahme|new recording)\b"),
    ("android_recorder", "voice_memo", r"^(recording_\d{8}|voice ?\d+|sprachmemo)"),
]


def source_app(name: str, info: dict) -> tuple[str | None, str | None]:
    """(app, source type) from file name, extension and encoder tag. (None, None) if nothing fits."""
    stem, ext = Path(name).stem.lower(), Path(name).suffix.lower()
    encoder = ((info.get("tags") or {}).get("encoder") or "").lower()
    if "voicememos" in encoder:
        return "iphone_memo", "voice_memo"
    for app, kind, rx in APP_PATTERNS:
        if re.search(rx, stem):
            return app, kind
    if ext == ".oga":
        return "telegram", "messenger"
    if ext == ".caf" or info.get("codec") in ("amr_nb", "amr_wb"):
        return "imessage", "messenger"
    return None, None


# Device groups: patterns for the embedded device name (BWF bext originator, encoder tag) and for the file names
# the devices write out of the box. Name patterns marked "manual" are taken from the maker's manual (see
# docs/devices.md); groups without a documented default name rely on the embedded name only.
# Real files can differ (renamed takes, user-defined names): adjust per group in devices.local.json next to this
# file (gitignored), e.g. {"rode": {"name": "^interview_\\d+"}}.
DEVICE_GROUPS = {  # first match wins: a Zoom F2 or DR-10L counts as lavalier, a Zoom Q2n as camera
    "lavalier": {"device": r"dji ?mic|dr-10l|\bf2\b|\blav"},  # names: user-defined or undocumented
    "camera": {"device": r"canon|nikon|panasonic|blackmagic|ilce|fx\d|pxw|xf\d|zoom q\d|osmo|gopro hero",
               # manual: Sony "C0001" and Cam ID + reel ("A001C001"), Canon "MVI_0001"; iPhone video "IMG_0001"
               "name": r"^(c\d{4}|[a-z]\d{3}c\d{3}|mvi[_scp]\d{4}|img_\d{4})"},
    "zoom": {"device": r"\bzoom\b|\bh[1-6](n|essential|studio)?\b|podtrak|livetrak|\bf[1-8]n?\b",
             # manual: H5/H6 "ZOOM0002_Tr1", F3 "210101_001_Tr1", F6/F8 "Scene001-001_Tr1", P4next "260101_143000"
             # with MIC1/PHONES/USB tracks, H6essential multitrack "TR_1" / "PRJ001_MIX"
             "name": r"^zoom\d{4}|^\d{6}_\d{3}(_tr\d+)?$|\d{3}-\d{3}(_tr\d+(_\d+)?|_32fp)?$|^\d{6}_\d{6}|"
                     r"^(mic\d|phones|usb)$|^tr_(mic|\d)$|^prj\d{3}(_mix)?$"},
    # manual: DR series "DR0000_0001" (word mode) or "230123_0003" (date mode), DR-10L Pro adds "[001]" on clashes
    "tascam": {"device": r"tascam|\bdr-\d+|portacapture|fr-av2", "name": r"^dr\d{4}_\d{4}|^\d{6}_\d{4}(\[\d{3}\])?$"},
    # manual: MixPre "MIXPRE-001" (name up to 20 characters, dash, 3-digit number)
    "field_recorder": {"device": r"sound ?devices|mixpre|\b8-?series|scorpio|cantar|aaton|nagra|marantz|roland|sony pcm",
                       "name": r"^mixpre-\d{3}$"},
    "rode": {"device": r"r(ø|o)de|rodecaster|wireless (go|pro)|interview pro"},  # names: transmitter name + number
    "smartphone": {"device": r"iphone|ipad|android|samsung|pixel|shure mv|motiv|am7|videomic me|voicememos",
                   "name": r"^(neue aufnahme|new recording|recording_\d{8}|voice ?\d+)"},
}
_LOCAL_DEVICES = Path(__file__).resolve().parent / "devices.local.json"
if _LOCAL_DEVICES.exists():
    for _g, _p in json.loads(_LOCAL_DEVICES.read_text(encoding="utf-8")).items():
        DEVICE_GROUPS.setdefault(_g, {}).update(_p)
RECORDER_GROUPS = {"zoom", "tascam", "field_recorder", "rode", "lavalier"}


def device_group(name: str, device: str = "") -> str | None:
    """Device group: embedded device name first, then the factory file name pattern."""
    stem = Path(name).stem.lower()
    for key, text in (("device", (device or "").lower()), ("name", stem)):
        hit = next((g for g, p in DEVICE_GROUPS.items() if text and p.get(key) and re.search(p[key], text)), None)
        if hit:
            return hit
    return None


def source_type(name: str, info: dict) -> tuple[str, str]:
    """(source type, device). Order: embedded device data, technical profile, file name."""
    tags = info.get("tags") or {}
    stem = Path(name).stem.lower()
    device = tags.get("encoded_by") or tags.get("originator") or ""
    app_kind = source_app(name, info)[1]
    if app_kind:
        return app_kind, device
    if info.get("video"):  # a video file: its sound is camera sound, reference or backup
        return "camera", device
    codec, channels, rate = info.get("codec"), info.get("channels"), info.get("bit_rate") or 0
    group = device_group(name, device) if device else None
    if group == "camera":
        return "camera", device
    if group in RECORDER_GROUPS or (device and re.search(r"sony|olympus", device.lower())):
        return "field_recorder", device
    if codec == "opus" and channels == 1 and rate and rate < 64000:
        return "messenger", device
    if re.match(r"(ptt-\d{8}|audio-\d{4}-\d{2}-\d{2})", stem):
        return "messenger", device
    group = device_group(name)
    if group == "camera":
        return "camera", device
    if group in RECORDER_GROUPS:
        return "field_recorder", device
    if re.match(r"(neue aufnahme|new recording|recording_\d{8}|voice ?\d+)", stem) or (codec == "aac" and channels == 1):
        return "voice_memo", device
    if codec and codec.startswith("pcm") and (info.get("sample_rate") or 0) >= 44100:
        return "studio", device
    return "unknown", device


def script_rank(name: str) -> tuple[bool, bool]:
    ready = bool(re.search(r"aufnahmebereit|recording[ _-]?ready|ready to record", name, re.I))
    copy = bool(re.search(r"kopie|copy|feedback|entwurf|draft", name, re.I))
    return ready, not copy


def match_script(audio_name: str, scripts: list[dict], min_score: float = 0.4) -> dict:
    """Best script match by file name. Stage C = file name only, D = tie or no match.
    The episode code (show, season, episode) wins over word overlap; it is still only the name signal."""
    key = episode_key(audio_name)
    candidates, same = [], []
    for script in scripts:
        other = episode_key(script.get("name", ""))
        if key and other:  # an unknown show or season does not contradict, a different one does
            if all(a == b or None in (a, b) for a, b in zip(key, other)):
                same.append(script)
            continue  # never let title overlap override a conflicting show or episode
        if not script.get("project_only"):
            candidates.append(script)
    if same:
        ranks = [script_rank(s.get("folder", "") + s["name"]) for s in same]
        best_rank = max(ranks)
        winners = [s for s, rank in zip(same, ranks) if rank == best_rank]
        if len(winners) > 1:
            return {"script": None, "stage": "D", "score": 1.0,
                    "reason": {"code": "tie", "names": [s["name"] for s in winners]}}
        return {"script": winners[0], "stage": "C", "score": 1.0,
                "reason": {"code": "episode_code", "words": [parse_name(audio_name)["code"] or f"E{key[2]}"]}}
    audio_tokens = _name_tokens(audio_name)
    scored = []
    for s in candidates:
        overlap = audio_tokens & _name_tokens(s.get("name", ""))
        if overlap:
            scored.append((len(overlap) / len(audio_tokens), s, sorted(overlap)))
    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored or scored[0][0] < min_score:
        return {"script": None, "stage": "D", "score": scored[0][0] if scored else 0.0,
                "reason": {"code": "no_match"}}
    best_score, best, words = scored[0]
    rivals = [s.get("name") for sc, s, _ in scored[1:] if sc == best_score]
    if rivals:
        return {"script": None, "stage": "D", "score": best_score,
                "reason": {"code": "tie", "names": [best.get("name"), *rivals]}}
    return {"script": best, "stage": "C", "score": round(best_score, 2),
            "reason": {"code": "file_name", "score": round(best_score, 2), "words": words}}


# shortcut: measured on one project (12 matches with 425 to 1948 sequences, all others 19 or fewer), check on the next ones
SPOKEN_MIN = 200


def match_spoken(audio_name: str, segments: list[dict] | None, scripts: list[dict]) -> dict | None:
    """The script that was read, by the sequences of five words the transcript shares with it. For names that say nothing.
    scripts: with their "text". "also": a second script read in the same recording. None if nothing was clearly read."""
    grams = lambda text: set(zip(*(re.findall(r"[^\W_]+", text.casefold())[i:] for i in range(5))))  # noqa: E731
    heard, key = grams(" ".join(s.get("text") or "" for s in segments or [])), episode_key(audio_name)
    if len(heard) < SPOKEN_MIN:
        return None
    fits = []
    for s in scripts:
        other = episode_key(s.get("name", ""))
        if key and other and any(None not in (a, b) and a != b for a, b in zip(key, other)):
            continue  # the name says a different show or episode
        if len(hits := heard & grams(s.get("text") or "")) >= SPOKEN_MIN:
            fits.append((hits, s))
    if not fits:
        return None

    def most_read(fits: list) -> tuple:
        top = max((hits for hits, _ in fits), key=len)  # versions of a script share its passages: take the one ready to record
        return max((f for f in fits if len(f[0] & top) >= 0.95 * len(top)),
                   key=lambda f: (script_rank(f[1].get("folder", "") + f[1]["name"]), len(f[0])))

    found, best = most_read(fits)
    # another version shares most of its words with the best one, a second script hardly any
    rest = [(hits - found, s) for hits, s in fits if len(hits - found) >= max(SPOKEN_MIN, len(hits) / 2)]
    return {"script": best, "stage": "C", "score": 1.0, "reason": {"code": "spoken", "sequences": len(found)},
            "also": most_read(rest)[1]["name"] if rest else None}


FIDELITY_MIN = 0.5  # transcript follows the script at least this much: content confirms the match


def confidence(rep: dict, planned: bool = False) -> tuple[str, list[str]]:
    """Stage A-D from independent signals. Name and folder count as one signal (same person names both).
    planned = a production plan entry matches date/people. A = plan and content agree, B = two signals,
    C = one signal, D = none or a tie between scripts."""
    spoken = (rep.get("reason") or {}).get("code") == "spoken"
    signals = [s for s, ok in (("name", bool(rep.get("script")) and not spoken),
                               ("content", spoken or (rep.get("script_fidelity") or 0) >= FIDELITY_MIN),
                               ("plan", planned)) if ok]
    if (rep.get("reason") or {}).get("code") == "tie":
        return "D", signals
    stage = "A" if {"plan", "content"} <= set(signals) else "B" if len(signals) >= 2 else "C" if signals else "D"
    return stage, signals


def analyse(audio_path: Path, checkpoint: Path | None = None) -> dict:
    """Models from analyse_audio.py (PANNs, Brouhaha, DNSMOS) in their venv. Empty if the venv is missing.
    checkpoint: keeps a complete result, so a run that was interrupted does not compute it again."""
    if not ANALYSIS_PYTHON.exists():
        return {}
    try:
        size = audio_path.stat().st_size  # still being copied during the first try: analyse it again
        if checkpoint and (saved := _saved_analysis(checkpoint)).get("size") == size:
            return saved["found"]
        found = workers.ask(ANALYSIS_PYTHON, "analyse_audio.py", str(audio_path), FFMPEG, timeout=3600)
        if found.get("errors"):
            warn(f"sound analysis incomplete for {audio_path.name}: {found['errors']}")
        elif checkpoint:
            atomic_text(checkpoint, json.dumps({"size": size, "found": found}))
        return found
    except Exception as exc:
        warn(f"no sound analysis for {audio_path.name}", exc)
        return {}


def _saved_analysis(checkpoint: Path) -> dict:
    try:
        return read_json(checkpoint, {})
    except (OSError, ValueError) as exc:
        warn("analysing the sound again", exc)
        return {}


def speech_ratio(segments: list[dict], duration_s: float | None) -> float | None:
    """Share of the duration with detected speech. Whisper segments with a high no_speech_prob do not count."""
    if not duration_s:
        return None
    spoken = sum(
        float(s.get("end", 0)) - float(s.get("start", 0))
        for s in segments or []
        if len((s.get("text") or "").strip()) >= 3 and float(s.get("no_speech_prob", 0) or 0) < 0.6
    )
    return round(min(1.0, spoken / duration_s), 2)


def content_kind(ratio: float | None, tags: list[tuple[str, float]]) -> str:
    speech_tag = next((sc for lb, sc in tags if lb == "Speech"), None)
    if ratio is None:
        return "unknown"
    if ratio < 0.1 and (speech_tag is None or speech_tag < 0.3):
        return "ambience"
    return "speech"


# AudioSet acoustic environment classes → place code
ROOM_LABELS = {
    "Inside, small room": "small_room",
    "Inside, large room or hall": "hall",
    "Inside, public space": "public_space",
    "Outside, urban or manmade": "outdoors_urban",
    "Outside, rural or natural": "outdoors_nature",
}


def levels(path: Path) -> list[tuple[float, float]]:
    """(time, RMS in dB) per half second via ffmpeg astats. Empty if ffmpeg is missing."""
    try:
        out = subprocess.run(
            [FFMPEG, "-v", "error", "-i", str(path), "-vn", "-af",
             "aresample=16000,asetnsamples=8000,astats=metadata=1:reset=1,"
             "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-", "-f", "null", "-"],
            capture_output=True, text=True, check=True, timeout=1800,
        ).stdout
    except Exception as exc:
        warn(f"no loudness curve for {path.name}", exc)
        return []
    times = [float(m) for m in re.findall(r"pts_time:([\d.]+)", out)]
    dbs = [float(m) if m not in ("-inf", "inf", "nan") else -120.0 for m in re.findall(r"RMS_level=(\S+)", out)]
    return list(zip(times, dbs))


def quality(lv: list[tuple[float, float]], segments: list[dict], room: dict | None = None,
            ana: dict | None = None, kind: str | None = None) -> dict | None:
    """Score 1-5 over speech passages only. SNR preferably from Brouhaha, noise floor from the pauses (ffmpeg)."""
    ana = ana or {}
    spans = [(float(s["start"]), float(s["end"])) for s in segments or []
             if float(s.get("no_speech_prob", 0) or 0) < 0.6 and len((s.get("text") or "").strip()) >= 3]
    in_speech = [any(a <= t < b for a, b in spans) for t, _ in lv]
    speech = sorted(db for (t, db), sp in zip(lv, in_speech) if sp)
    if len(speech) < 4:
        return None
    median = speech[len(speech) // 2]
    voiced = [db for db in speech if db > median - 20]  # drop pauses inside segments
    gaps = sorted(db for (t, db), sp in zip(lv, in_speech) if not sp)
    floor = round(gaps[len(gaps) // 10], 1) if len(gaps) >= 2 else None  # no pauses, no noise floor
    snr = (ana.get("brouhaha") or {}).get("snr_db")
    if snr is None and floor is not None:
        snr = round(median - floor, 1)
    mean = sum(voiced) / len(voiced)
    spread = round((sum((x - mean) ** 2 for x in voiced) / len(voiced)) ** 0.5, 1)
    mos = (ana.get("dnsmos") or {}).get("ovr")
    limit = noise_limit(kind)
    mobile = kind in ("messenger", "voice_memo")
    score, why = 5, []
    if snr is not None and snr < 20:
        score -= 1 if snr >= 10 else 2
        why.append({"code": "snr", "value": snr})
    if floor is not None and floor > limit:
        score -= 1
        why.append({"code": "noise_floor", "value": floor})
    if spread > 6:
        score -= 1
        why.append({"code": "level_spread", "value": spread})
    reverb = (room or {}).get("reverb")
    if reverb in ("reverberant", "very_reverberant"):
        score -= 2 if reverb == "very_reverberant" else 1
        why.append({"code": reverb})
    if mos is not None and mos < (2.5 if mobile else 3):  # codec-limited audio scores lower by nature
        score -= 1
        why.append({"code": "dnsmos", "value": mos})
    return {"score": max(1, score), "snr_db": snr, "noise_floor_dbfs": floor,
            "level_spread_db": spread, "dnsmos": mos, "deductions": why}


def looks_cut_off(segments: list[dict], duration_s: float | None) -> bool | None:
    """True for a likely cut, False for a sentence ending, None for insufficient evidence."""
    spoken = [s for s in segments or [] if len((s.get("text") or "").strip()) >= 3]
    if not spoken or not duration_s:
        return None
    last = spoken[-1]
    text = last["text"].rstrip(' "»“”’')
    if text.endswith(("…", "...")):
        return None
    if text.endswith((".", "!", "?")):
        return False
    return True if float(last.get("end") or 0) >= duration_s - 1.5 else None


def room_hint(tags: list[tuple[str, float]], c50: float | None = None) -> dict | None:
    """Place from PANNs environment classes, reverb from Brouhaha C50 (else PANNs). A hint, not a fact."""
    t = dict(tags)
    label = max(ROOM_LABELS, key=lambda k: t.get(k, 0.0))
    place = ROOM_LABELS[label] if t.get(label, 0.0) >= 0.05 else None
    if c50 is not None:
        reverb = "dry" if c50 >= C50_MIN else "reverberant" if c50 >= C50_MIN - 7 else "very_reverberant"
    elif tags:
        rev = max(t.get("Reverberation", 0.0), t.get("Echo", 0.0))
        reverb = "very_reverberant" if rev >= 0.2 else "reverberant" if rev >= 0.05 else "dry"
    else:
        reverb = None
    if not place and not reverb:
        return None
    return {"place": place, "reverb": reverb, "c50_db": c50}


# Sounds that suggest outside disturbance in a speech recording
DISTURBANCES = {"Traffic noise, roadway noise", "Vehicle", "Siren", "Dog", "Air conditioning", "Mechanical fan",
                "Hum", "Wind noise (microphone)", "Construction", "Jackhammer", "Aircraft", "Telephone", "Buzz"}


def tips(rep: dict) -> list[dict]:
    """Concrete hints for the mail, only when something stands out."""
    q, r, out = rep.get("quality") or {}, rep.get("room") or {}, []
    limit = noise_limit(rep.get("source_type"))
    if q.get("noise_floor_dbfs") is not None and q["noise_floor_dbfs"] > limit:
        out.append({"code": "noise_floor", "value": q["noise_floor_dbfs"], "limit": limit})
    elif q.get("snr_db") is not None and q["snr_db"] < 20:
        out.append({"code": "snr"})
    speech = rep.get("content") == "speech"
    if r.get("reverb") in ("reverberant", "very_reverberant") and speech:
        out.append({"code": "reverb"})
    noise = [lb for lb, _ in rep.get("sounds") or [] if lb in DISTURBANCES]
    if noise and speech:
        at = next((m[0] for m in rep.get("_moments") or [] if m[1] in noise), None)
        out.append({"code": "disturbance", "sounds": noise, **({"at": at} if at is not None else {})})
    if q.get("level_spread_db") and q["level_spread_db"] > 6:
        out.append({"code": "level_spread"})
    if rep.get("source_type") in ("messenger", "voice_memo") and (rep.get("duration_s") or 0) > MOBILE_MAX_S:
        out.append({"code": "mobile_long", "minutes": round(rep["duration_s"] / 60)})
    if rep.get("source_type") == "remote":
        out.append({"code": "remote"})
    if rep.get("source_type") == "camera":
        out.append({"code": "camera_reference"})
    worst = rep.get("_worst") or {}
    for x in out:  # the rough cut marker goes where it is worst, not to the start of the track
        if x["code"] in ("snr", "reverb") and worst.get(x["code"]) is not None:
            x["at"] = worst[x["code"]]
    return out


BLEED_MIN_DB = float(os.environ.get("AVMAPPER_BLEED_MIN_DB", "15"))  # less separation than this between mics = bleed


def track_key(report: dict) -> str:
    """Stable recording reference inside sessions. Older reports only have a file name."""
    return report.get("recording_id") or report["file"]


def multitrack_check(reports: list[dict], sync: dict | None = None) -> dict:
    """Parallel voice tracks of one session: who is in front when, and how much each mic picks up the others.
    Needs the half-second levels (report["_levels"]); tracks start together unless sync (sync_session) says otherwise."""
    voices = [r for r in reports if r.get("content") == "speech" and r.get("_levels")]
    if len(voices) < 2:
        return {}
    lv = []
    for r in voices:  # shift each track onto the session clock, half-second steps
        k = round(((sync or {}).get(track_key(r)) or {}).get("offset_s", 0) / 0.5)
        lv.append([(0, -90.0)] * k + r["_levels"] if k >= 0 else r["_levels"][-k:])
    n = min(len(x) for x in lv)
    grid = [[x[i][1] for x in lv] for i in range(n)]
    active = [row for row in grid if max(row) > -45]  # someone is talking
    if not active:
        return {}
    lead = [row.index(max(row)) for row in active]
    share = {track_key(voices[i]): round(lead.count(i) / len(active), 2) for i in range(len(voices))}
    bleed = []
    for a, ra in enumerate(voices):
        diffs = sorted(row[a] - row[b] for row, who in zip(active, lead) if who == a for b in range(len(voices)) if b != a)
        if len(diffs) >= 4:
            gap = round(diffs[len(diffs) // 2], 1)
            if gap < BLEED_MIN_DB:
                others = [track_key(r) for b, r in enumerate(voices) if b != a]
                bleed.append({"code": "bleed", "source": track_key(ra), "tracks": others, "db": gap})
    # per speaker: a second voice on a track that is another track's main voice = that person bleeds in;
    # a second voice nobody else carries = two people on one mic
    for a, ra in enumerate(voices):
        for v in (ra.get("_voices") or [])[1:]:
            owner = next((rb for b, rb in enumerate(voices) if b != a and rb.get("_voices")
                          and _sim(v["vec"], rb["_voices"][0]["vec"]) >= VOICE_MATCH), None)
            if owner and not any(x["source"] == track_key(owner) and track_key(ra) in x["tracks"] for x in bleed):
                bleed.append({"code": "voice_bleed", "source": track_key(owner), "tracks": [track_key(ra)], "seconds": v["seconds"]})
            elif not owner:
                bleed.append({"code": "second_voice", "source": track_key(ra), "tracks": [], "seconds": v["seconds"]})
    return {"lead_share": share, "bleed": bleed}


WORST_FIRST = ("very_reverberant", "snr", "reverberant", "noise_floor", "bleed", "dnsmos", "level_spread")


def light(rep: dict, bleed: list[dict] | None = None) -> dict | None:
    """Quality as a traffic light for one track, with the one reason that matters most.
    From the 1-5 score (Brouhaha SNR and C50, DNSMOS, levels); another mic bleeding in costs one step."""
    q = rep.get("quality")
    if not q:
        return None
    why = [d["code"] for d in q["deductions"]] + ["bleed"] * any(track_key(rep) in x["tracks"] for x in bleed or [])
    score = q["score"] - ("bleed" in why)
    return {"light": "green" if score >= 4 else "yellow" if score == 3 else "red", "score": score,
            "why": min(why, key=WORST_FIRST.index) if why else None}


def advice(reps: list[dict], bleed: list[dict] | None = None) -> list[dict]:
    """Several mics on the same voice (lav and boom, a backup recorder): which one to take and why not the other."""
    tracks = [(r, lt) for r in reps if r.get("content") == "speech" and (lt := light(r, bleed))]
    out, used = [], set()
    for r, lt in sorted(tracks, key=lambda x: -x[1]["score"]):
        vec = (r.get("_voices") or [{}])[0].get("vec")
        if track_key(r) in used or not vec:
            continue
        same = [(o, ol) for o, ol in tracks if o is not r and track_key(o) not in used and (o.get("_voices") or [{}])[0].get("vec")
                and _sim(vec, o["_voices"][0]["vec"]) >= VOICE_MATCH]
        used |= {track_key(r)} | {track_key(o) for o, _ in same}
        out += [{"take": track_key(r), "over": track_key(o), "why": ol["why"]} for o, ol in same if ol["score"] < lt["score"] and ol["why"]]
    return out


def align(remote: str, local: str) -> dict:
    """Offset and clock drift of a double-ender (analyse_audio.py --align). Empty if the venv is missing or it fails."""
    if not ANALYSIS_PYTHON.exists():
        return {}
    try:
        return workers.ask(ANALYSIS_PYTHON, "analyse_audio.py", "--align", remote, local, FFMPEG, timeout=1800)
    except Exception as exc:
        warn(f"not lined up: {Path(remote).name} and {Path(local).name}", exc)
        return {}


ALIGN_MIN = 0.3  # loudness curves correlate at least this much: the two files really are the same conversation


def link_double_enders(reports: list[dict]) -> None:
    """Remote recordings: look for a local recording of the same day and length (±10 %) as backup/double-ender,
    and line it up: offset and clock drift, so it can be dropped in under the remote take."""
    for r in reports:
        if r.get("source_type") != "remote" or not r.get("recorded_at") or not r.get("duration_s"):
            continue
        local = [o for o in reports if o is not r and o.get("source_type") != "remote"
                 and (o.get("recorded_at") or "")[:10] == r["recorded_at"][:10]
                 and o.get("duration_s") and abs(o["duration_s"] - r["duration_s"]) <= 0.1 * r["duration_s"]]
        fits = []
        for o in local:
            a = align(r["_path"], o["_path"]) if r.get("_path") and o.get("_path") else {}
            if (a.get("match") or 0) >= ALIGN_MIN:
                tip = {"code": "double_ender", "file": o["file"], "offset_s": a["offset_s"],
                       "drift_ms_per_h": a.get("drift_ms_per_h") or 0}
                if o.get("recording_id"):
                    tip["track_id"] = track_key(o)
                fits.append(tip)
        r.setdefault("tips", []).extend(
            fits or [{"code": "remote_local", "files": [o["file"] for o in local]} if local else {"code": "remote_no_local"}])


VOICE_MATCH = float(os.environ.get("AVMAPPER_VOICE_MATCH", "0.5"))  # fingerprint similarity from which it is the same person


def _sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5 or 1.0)


def who(vec: list[float], library: dict) -> str | None:
    """Known person with the most similar voice, if similar enough. library = {name: {"vec", "n"}}, kept locally."""
    voiced = [k for k in library if library[k].get("vec") and not ruled_out(library[k], vec)]  # no sample yet, or a "no"
    best = max(voiced, key=lambda k: _sim(vec, library[k]["vec"]), default=None)
    return best if best and _sim(vec, library[best]["vec"]) >= VOICE_MATCH else None


def learn(library: dict, name: str, vec: list[float]) -> None:
    """Fold one more voice sample into a person's fingerprint (running mean)."""
    old = library.get(name) or {}
    n, mean = old.get("n", 0), old.get("vec") or [0.0] * len(vec)
    library[name] = dict(old, vec=[round((x * n + y) / (n + 1), 4) for x, y in zip(mean, vec)], n=n + 1)


def exclude(library: dict, name: str, vec: list[float]) -> None:
    """Remember a "no": this voice is not this person (at most 20 samples per person)."""
    p = library.setdefault(name, {})
    p["not"] = ((p.get("not") or []) + [vec])[-20:]


def ruled_out(p: dict, vec: list[float] | None) -> bool:
    return bool(vec) and any(_sim(vec, x) >= VOICE_MATCH for x in p.get("not") or [])


def setting(rep: dict) -> str | None:
    place = (rep.get("room") or {}).get("place") or ""
    return "outdoors" if place.startswith("outdoors") else "indoors" if place else None


def remember(library: dict, person: dict, rep: dict, location: str | None = None) -> None:
    """Project memory: fold one certain assignment into the person's profile next to the voice.
    Counts device, setting (indoors/outdoors) and, for everyone but the host, the plan location."""
    p = library.setdefault(person["name"], {})
    for k, v in (("role", person.get("role")), ("register", person.get("register") or register(rep))):
        if v:
            p[k] = v
    for k, v in (("devices", rep.get("device_group") or rep.get("source_type")), ("settings", setting(rep)),
                 ("locations", location if p.get("role") != "host" else None)):  # the host travels
        if v:
            p.setdefault(k, {})[v] = p.get(k, {}).get(v, 0) + 1


def guess_person(rep: dict, library: dict, transcript: str = "") -> dict | None:
    """Cross-reference for a track nobody could name: the one person whose profile fits its usual device,
    setting and voice register, or whose plan location is mentioned. A hint with a confidence, never an assignment."""
    found, vec = [], (rep.get("_voices") or [{}])[0].get("vec")
    for name, p in library.items():
        n = sum((p.get("devices") or {}).values())
        if not n or (register(rep) and p.get("register") and register(rep) != p["register"]) or ruled_out(p, vec):
            continue  # nothing learned yet, the voice register rules them out, or a reply said no
        why = [v for k, v in (("devices", rep.get("device_group") or rep.get("source_type")), ("settings", setting(rep)))
               if v and (p.get(k) or {}).get(v, 0) / n >= 0.5]
        why += [register(rep)] if why and register(rep) and p.get("register") else []
        why += [loc for loc in p.get("locations") or {} if re.search(rf"\b{re.escape(loc)}\b", transcript, re.I)][:1]
        score = len(why) + bool(set(why) & set(p.get("locations") or {}))  # a named place weighs double
        if score >= 2:
            found.append((score, name, p, why))
    found.sort(key=lambda f: -f[0])
    if not found or (len(found) > 1 and found[1][0] == found[0][0]):
        return None  # nobody, or a tie: no hint
    score, name, p, why = found[0]
    return {"code": "memory_guess", "name": name, "role": p.get("role"), "why": why,
            "confidence": min(90, 20 * score + min(sum(p["devices"].values()), 5) * 2)}


def speakers(rep: dict, library: dict) -> list[dict]:
    """Voices in one file with their share of speaking time; known people by name."""
    vs = rep.get("_voices") or []
    total = sum(v["seconds"] for v in vs) or 1
    return [{"name": who(v["vec"], library), "share": round(v["seconds"] / total, 2),
             "register": register({"_voices": [v]})} for v in vs]


def place_changes(scenes: list) -> list[list]:
    """Where the place changes, from the 30 s scene classes: [[0.0, "small_room"], [930.0, "outdoors_urban"]]."""
    out: list[list] = []
    for start, label, score in scenes or []:
        code = ROOM_LABELS.get(label) if score >= 0.05 else None
        if code and (not out or out[-1][1] != code):
            out.append([float(start), code])
    return out


def places(scenes: list) -> list[str]:
    """Place codes in time order, repeats folded: ["small_room", "outdoors_urban"]."""
    return [code for _, code in place_changes(scenes)]


# Median speaking pitch: below LOW mostly lower voices, above HIGH mostly higher ones; in between no call.
# A hint for pairing tracks with plan people ("Frau X", "Herr Y"), never shown as a label.
PITCH_LOW, PITCH_HIGH = float(os.environ.get("AVMAPPER_PITCH_LOW", "150")), float(os.environ.get("AVMAPPER_PITCH_HIGH", "180"))


def register(rep: dict) -> str | None:
    """"low" or "high" voice register of a track's main voice, None if unclear or not measured."""
    hz = (rep.get("_voices") or [{}])[0].get("pitch_hz")
    return None if not hz else "low" if hz < PITCH_LOW else "high" if hz > PITCH_HIGH else None


def name_tracks(voices: list[dict], people: list[dict], library: dict | None = None) -> dict:
    """Plan people → voice tracks. A track whose main voice is a known person gets that person ("voice");
    then a track whose register is the only one of its kind and fits the only person with that register ("register");
    if exactly one track and one person are left, they belong together ("deduced"); the rest in plan order ("plan")."""
    names, left = {}, list(people)
    for r in voices:
        main = (r.get("_voices") or [{}])[0].get("vec")
        known = [p for p in left if main and (library or {}).get(p["name"], {}).get("vec")]
        p = max(known, key=lambda p: _sim(main, library[p["name"]]["vec"]), default=None)
        if p and _sim(main, library[p["name"]]["vec"]) >= VOICE_MATCH:
            names[track_key(r)] = dict(p, by="voice")
            left.remove(p)
    rest = [r for r in voices if track_key(r) not in names]
    for r in rest:
        reg = register(r)
        fit = [p for p in left if reg and p.get("register") == reg]
        if len(fit) == 1 and [register(o) for o in rest].count(reg) == 1:
            names[track_key(r)] = dict(fit[0], by="register")
            left.remove(fit[0])
    rest = [r for r in voices if track_key(r) not in names]
    for r, p in zip(rest, left):
        names[track_key(r)] = dict(p, by="deduced" if len(rest) == len(left) == 1 else "plan")
    return names


def _track_base(name: str) -> str:
    # ZOOM0001_Tr1 / _TrLR / -Mic2 / _L → zoom0001
    return re.sub(r"([_\- ](tr\d+|tr[lr]+|ch\d+|mic\d*|[lr]|\d{1,2}))+$", "", Path(name).stem.lower())


def _device(r: dict) -> str | None:
    return r.get("device") or r.get("source_type")


OVERLAP_MIN = 0.5  # two devices ran at the same time for at least this share of the shorter track: same take


def _span(r: dict) -> tuple[float, float] | None:
    """Start and end in seconds; only with a full timestamp (never the file system date, see recorded_at)."""
    if len(r.get("recorded_at") or "") <= 10 or not r.get("duration_s"):
        return None
    try:
        start = datetime.fromisoformat(r["recorded_at"]).timestamp()
    except ValueError:
        return None
    return start, start + r["duration_s"]


def _double_ender(report: dict, other: dict) -> dict | None:
    return next((t for t in report.get("tips") or [] if t.get("code") == "double_ender"
                 and t.get("track_id", t.get("file")) == track_key(other)), None)


def _same_take(r: dict, o: dict) -> bool:
    """Other device, same take: an aligned double-ender, or both clocks say they ran together.
    Messenger notes are sent, not recorded alongside, so they never join a session this way."""
    if _double_ender(r, o) or _double_ender(o, r):
        return True
    a, b = _span(r), _span(o)
    if not a or not b or "messenger" in (r.get("source_type"), o.get("source_type")):
        return False
    return min(a[1], b[1]) - max(a[0], b[0]) >= OVERLAP_MIN * min(a[1] - a[0], b[1] - b[0])


def _same_device_take(r: dict, o: dict) -> bool:
    day = (r.get("recorded_at") or "")[:10]
    if not day or day != (o.get("recorded_at") or "")[:10] or _device(r) != _device(o):
        return False
    if not r.get("duration_s") or not o.get("duration_s") or abs(r["duration_s"] - o["duration_s"]) > 1:
        return False
    same_start = len(r["recorded_at"]) > 10 and r["recorded_at"] == o["recorded_at"]
    if same_start and "upload" not in (r.get("time_source"), o.get("time_source")):
        return True
    # Recorder counters reset across cards. Only infer sibling tracks within a folder.
    if r.get("_source_folder") != o.get("_source_folder") or r["file"].casefold() == o["file"].casefold():
        return False
    return same_start or _track_base(r["file"]) == _track_base(o["file"])


def _is_copy(r: dict, reports: list[dict]) -> bool:
    """"Name copy.wav" next to a "Name.wav" of the same length: no further microphone."""
    stem = re.sub(r"[ _-]+(kopie|copy)( \d+)?$", "", Path(r["file"]).stem, flags=re.I)
    return stem != Path(r["file"]).stem and any(
        Path(o["file"]).stem == stem and o.get("_source_folder") == r.get("_source_folder")
        and o.get("duration_s") == r.get("duration_s") for o in reports)


def group_sessions(reports: list[dict]) -> list[dict]:
    """Same device/day/length (±1 s) and shared start or sibling tracks in one folder,
    or another device (second recorder, camera, double-ender) running at the same time."""
    clusters: list[list[dict]] = []
    copies = [r for r in reports if _is_copy(r, reports)]
    for r in reports:
        if r in copies:
            continue
        for c in clusters:
            if _same_device_take(r, c[0]) or any(_device(r) != _device(x) and _same_take(r, x) for x in c):
                c.append(r)
                break
        else:
            clusters.append([r])
    clusters += [[r] for r in copies]
    groups = []
    for c in clusters:
        o = c[0]
        day = (o.get("recorded_at") or "")[:10]
        speech = [track_key(r) for r in c if r.get("content") == "speech"]
        kind = "single" if len(c) == 1 else ("multitrack_interview" if len(speech) >= 2 else "multitrack")
        groups.append({
            "id": min(track_key(r) for r in c) if o.get("recording_id") else f"{day or 'no-date'}_{_track_base(o['file'])}",
            "kind": kind,
            "files": [track_key(r) for r in c],
            "ambience": [track_key(r) for r in c if r.get("content") == "ambience"],
            "sessions_same_day_device": sum(
                1 for k in clusters if day and (k[0].get("recorded_at") or "")[:10] == day and _device(k[0]) == _device(o)),
        })
        if len({_device(r) for r in c}) > 1:
            groups[-1]["sync"] = sync_session(c)
    return groups


def sync_session(tracks: list[dict]) -> dict:
    """Where each track sits under the longest one: offset and clock drift, by sound (analyse_audio.py --align)
    where it can, else by the devices' clocks. Same device as the reference = same clock, offset 0.
    A camera only helps to line up: if there is a sound recorder, its longest track is the reference in the end."""
    ref = max(tracks, key=lambda r: r.get("duration_s") or 0)
    out = {track_key(ref): {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "reference"}}
    for r in tracks:
        if r is ref:
            continue
        if _device(r) == _device(ref):
            out[track_key(r)] = {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "device"}
            continue
        tip, back = _double_ender(ref, r), _double_ender(r, ref)
        if tip or back:  # already lined up by link_double_enders
            sign = 1 if tip else -1
            out[track_key(r)] = {"offset_s": sign * (tip or back)["offset_s"],
                              "drift_ms_per_h": sign * ((tip or back).get("drift_ms_per_h") or 0), "by": "sound"}
            continue
        a = align(ref["_path"], r["_path"]) if ref.get("_path") and r.get("_path") else {}
        if (a.get("match") or 0) >= ALIGN_MIN:
            out[track_key(r)] = {"offset_s": a["offset_s"], "drift_ms_per_h": a.get("drift_ms_per_h") or 0, "by": "sound"}
        elif _span(r) and _span(ref):
            out[track_key(r)] = {"offset_s": round(_span(r)[0] - _span(ref)[0], 2), "drift_ms_per_h": 0, "by": "clock"}
    lead = max((r for r in tracks if r.get("source_type") != "camera" and track_key(r) in out),
               key=lambda r: r.get("duration_s") or 0, default=ref)
    if ref.get("source_type") != "camera" or lead is ref:
        return out
    at = dict(out[track_key(lead)])
    for s in out.values():  # t[camera] = offset + t[track] * (1 + drift), solved for the lead
        s["offset_s"] = round((s["offset_s"] - at["offset_s"]) / (1 + at["drift_ms_per_h"] / 3_600_000), 2)
        s["drift_ms_per_h"] -= at["drift_ms_per_h"]
        if at["by"] == "clock" or s["by"] != "clock":  # only as sure as the weaker of the two steps
            s["by"] = at["by"]
    out[track_key(lead)]["by"] = "reference"
    return out


CHAIN_GAP_S = 15 * 60  # a stopped and restarted recorder, at most this long a break
PART_GAP_S = 2.0  # space between parts in the rough cut, so the cut stays visible


def _part_number(r: dict) -> tuple[str, int] | None:
    m = re.match(r"(.*?)(\d+)$", _track_base(r["file"]))  # zoom0001 → ("zoom", 1)
    return (m.group(1), int(m.group(2))) if m else None


def _continues(a: list[dict], b: list[dict]) -> bool:
    """Part b goes on after part a: same devices, same day, and the clock says a short break, or (no clock)
    the next factory number. The transcript decides: a ended mid-sentence, or the break was only a minute or two."""
    if {_device(r) for r in a} != {_device(r) for r in b} or (a[0].get("recorded_at") or "")[:10] != (b[0].get("recorded_at") or "")[:10]:
        return False
    # A reset recorder counter is not evidence that the next folder continues this take.
    if {r["file"].casefold() for r in a} & {r["file"].casefold() for r in b}:
        return False
    read = [{r["script"] for r in part if r.get("script")} for part in (a, b)]
    if all(read) and not read[0] & read[1]:
        return False  # the next script right after the first is a take of its own
    cut = any(r.get("cut_off") for r in a)
    sa, sb = [s for s in map(_span, a) if s], [s for s in map(_span, b) if s]
    if sa and sb:
        gap = min(s[0] for s in sb) - max(s[1] for s in sa)
        return 0 <= gap <= CHAIN_GAP_S and (cut or gap <= 120)
    na, nb = _part_number(a[0]), _part_number(b[0])
    return bool(cut and na and nb and na[0] == nb[0] and nb[1] == na[1] + 1)


def chain_takes(groups: list[dict], reports: list[dict]) -> list[dict]:
    """Recorder stopped and restarted: consecutive sessions of one take become one session, the parts back to
    back in recording order. Its sync then holds every track's place on the whole rough-cut timeline."""
    by = {track_key(r): r for r in reports}
    key = lambda g: (min((_span(by[f]) or (float("inf"),))[0] for f in g["files"]), _part_number(by[g["files"][0]]) or ("", 0))  # noqa: E731
    out: list[dict] = []
    for g in sorted(groups, key=key):
        prev = out[-1] if out else None
        if prev and _continues([by[f] for f in prev["parts"][-1]], [by[f] for f in g["files"]]):
            prev["parts"].append(g["files"])
            prev["files"] += g["files"]
            prev["ambience"] += g["ambience"]
            prev["_syncs"].append(g.get("sync"))
        else:
            out.append(dict(g, files=list(g["files"]), ambience=list(g["ambience"]), parts=[g["files"]], _syncs=[g.get("sync")]))
    for g in out:
        syncs = g.pop("_syncs")
        if len(g["parts"]) == 1:
            g.pop("parts")
            continue
        g["sync"], cursor = {}, 0.0
        for n, (files, sync) in enumerate(zip(g["parts"], syncs), 1):
            sync = sync or {f: {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "device"} for f in files}
            lo = min((sync.get(f, {}).get("offset_s", 0.0) for f in files), default=0.0)
            for f in files:
                s = sync.get(f) or {"offset_s": 0.0, "drift_ms_per_h": 0, "by": "device"}
                by_ = s["by"] if n == 1 or s["by"] not in ("reference", "device") else "part"
                g["sync"][f] = dict(s, offset_s=round(cursor + s["offset_s"] - lo, 2), by=by_, part=n)
            cursor = max(g["sync"][f]["offset_s"] + (by[f].get("duration_s") or 0) for f in files) + PART_GAP_S
    return out


def describe(audio_path: Path, scripts: list[dict], segments: list[dict] | None = None,
             checkpoint: Path | None = None) -> dict:
    """Everything avmapper knows about a recording, as a report dict (without the script object)."""
    info = probe(audio_path)
    ana = analyse(audio_path, checkpoint)
    bh = ana.get("brouhaha") or {}
    # Without a Whisper transcript, Brouhaha's speech detection provides the speech passages
    spans = segments or [{"start": a, "end": b, "text": "(speech)"} for a, b in bh.get("speech") or []]
    ratio = speech_ratio(spans, info.get("duration_s")) if (segments or bh) else None
    tags = [tuple(t) for t in ana.get("tags") or []]
    room = room_hint(tags, bh.get("c50_db"))
    kind, device = source_type(audio_path.name, info)
    app = source_app(audio_path.name, info)[0]
    lv = levels(audio_path)
    when, when_src = recorded_at(audio_path.name, info)
    match = match_script(audio_path.name, scripts)
    if not match["script"]:
        match = match_spoken(audio_path.name, segments, scripts) or match
    rep = {
        "file": audio_path.name,
        "source_type": kind,
        "source_app": app,
        "device": device or None,
        "device_group": device_group(audio_path.name, device),
        "name_parts": parse_name(audio_path.name),
        "recorded_at": when,
        "time_source": when_src,
        "duration_s": info.get("duration_s"),
        "codec": info.get("codec"),
        "channels": info.get("channels"),
        "sample_rate": info.get("sample_rate"),
        "speech_ratio": ratio,
        "content": content_kind(ratio, tags),
        "sounds": [(lb, sc) for lb, sc in tags if sc >= 0.1 and lb not in ROOM_LABELS][:5],
        "room": room,
        "places": places(ana.get("scenes")),
        "place_changes": place_changes(ana.get("scenes")),  # for the place regions in the rough cut
        "_moments": ana.get("moments") or [],  # [start_s, label, score] every 30 s, for heads-ups at the right spot
        "_worst": {"snr": bh.get("snr_worst_s"), "reverb": bh.get("c50_worst_s")},
        "quality": quality(lv, spans, room, ana, kind=kind),
        "cut_off": looks_cut_off(segments, info.get("duration_s")) if segments else None,  # needs a transcript
        "script": (match["script"] or {}).get("name"),
        "stage": match["stage"],
        "score": match["score"],
        "reason": match["reason"],
        "analysis_errors": ana.get("errors") or None,
        "_script": match["script"],
        "_levels": lv,  # kept in memory for the multitrack check, not written to the report file
        "_voices": ana.get("voices") or [],  # voice fingerprints: private, never written to the report file
        "_path": str(audio_path),  # for the double-ender alignment
    }
    rep["tips"] = tips(rep)
    if match.get("also"):
        rep["tips"].append({"code": "second_script", "script": match["also"]})
    if info.get("unclosed"):
        rep["tips"].append({"code": "unclosed", "seconds": round(rep["duration_s"])})
    return rep


def script_fidelity(segments: list[dict], script_text: str | None) -> float | None:
    """How literally the transcript follows the script, 0-1 (word sequence via difflib)."""
    if not script_text or not segments:
        return None
    words = lambda t: re.findall(r"[a-zäöüß0-9]+", t.lower())  # noqa: E731
    spoken = words(" ".join(s.get("text") or "" for s in segments))
    return round(difflib.SequenceMatcher(None, words(script_text), spoken, autojunk=False).ratio(), 2) if spoken else None
