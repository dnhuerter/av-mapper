"""Rough-cut sessions in the DAW the editor actually uses: every track of a session lined up on the timeline,
pointing to the untouched originals. Reaper gets a ready .rpp; Logic, Final Cut, Resolve and Premiere get an
FCPXML to import once (Logic has no API to place regions), Bitwig/Studio One/Cubase a DAWproject,
Pro Tools a session built through its scripting SDK (PTSL)."""
from __future__ import annotations

import os
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

from detection import track_key
from problems import warn
from storage import atomic_text

PROJECT_FILES = {".logicx": "logic", ".rpp": "reaper", ".ptx": "protools", ".als": "ableton",
                 ".aup3": "audacity", ".cpr": "cubase", ".song": "studioone", ".bwproject": "bitwig"}
APPS = {"logic": ["Logic Pro*.app"], "reaper": ["REAPER*.app"], "protools": ["Pro Tools*.app"],
        "ableton": ["Ableton Live*.app"], "cubase": ["Cubase*.app", "Nuendo*.app"], "studioone": ["Studio One*.app"],
        "bitwig": ["Bitwig Studio*.app"],
        "audacity": ["Audacity.app"]}


def detect(dirs: list[Path], apps_dir: Path = Path("/Applications"), depth: int = 3) -> str | None:
    """The DAW the editor works in: the newest project file in the given folders, else the first installed app."""
    newest: tuple[float, str] | None = None
    for top in (Path(d) for d in dirs if d):
        if not top.is_dir():
            continue
        for root, subdirs, files in os.walk(top):
            level = len(Path(root).relative_to(top).parts)
            for n in subdirs + files:
                daw = PROJECT_FILES.get(Path(n).suffix.lower())
                if daw and "template" not in n.lower():
                    try:
                        m = (Path(root) / n).stat().st_mtime
                    except OSError as exc:
                        warn(f"DAW detection skipped {n}", exc)
                        continue
                    newest = max(newest or (m, daw), (m, daw))
            # never walk into a package (.logicx is a folder) or deeper than depth
            subdirs[:] = [] if level >= depth else [s for s in subdirs if not Path(s).suffix and not s.startswith(".")]
    if newest:
        return newest[1]
    return next((daw for daw, pats in APPS.items() if any(next(apps_dir.glob(p), None) for p in pats)), None)


def layout(g: dict, reports: list[dict]) -> list[dict]:
    """Every track of a session with its place on the timeline (seconds from the session start)."""
    sync, by = g.get("sync") or {}, {track_key(r): r for r in reports}
    files = [f for f in g["files"] if f in by and by[f].get("original")]
    lo = min((sync.get(f, {}).get("offset_s", 0.0) for f in files), default=0.0)  # nothing may start before 0
    return [{"name": by[f].get("display_name") or Path(by[f]["file"]).stem, "path": by[f]["original"],
             "position": round(sync.get(f, {}).get("offset_s", 0.0) - lo, 3),
             "duration": by[f].get("duration_s") or 0.0, "drift_ms_per_h": sync.get(f, {}).get("drift_ms_per_h") or 0,
             "channels": by[f].get("channels") or 1, "marks": by[f].get("_marks") or []} for f in files]


# place colours: warm indoors, green in nature, grey-blue in the street; heads-ups red, speakers blue
COLORS = {"small_room": (214, 140, 69), "hall": (150, 110, 180), "public_space": (210, 180, 70),
          "outdoors_urban": (110, 130, 150), "outdoors_nature": (90, 160, 90), "note": (200, 60, 50), "speaker": (70, 120, 200)}


def session_marks(tracks: list[dict]) -> list[dict]:
    """Marks of all tracks on the session timeline. A place or a speaker that several mics heard counts once:
    places from the longest track first, the same speaker's overlapping turns merged. Heads-ups name their track."""
    places: list[dict] = []
    speakers: dict[str, list[list[float]]] = {}
    notes = []
    for t in sorted(tracks, key=lambda t: -t["duration"]):
        for m in t.get("marks") or []:
            a, b = t["position"] + m["start"], t["position"] + m.get("end", m["start"])
            if m["kind"] == "place":
                if all(b <= p["start"] or a >= p["end"] for p in places):
                    places.append({"kind": "place", "start": a, "end": b, "text": m["text"], "color": COLORS.get(m.get("code"), COLORS["note"])})
            elif m["kind"] == "speaker":
                speakers.setdefault(m["text"], []).append([a, b])
            else:
                notes.append({"kind": "note", "start": a, "text": f"{t['name']}: {m['text']}", "color": COLORS["note"]})
    turns = []
    for name, spans in speakers.items():
        merged: list[list[float]] = []
        for a, b in sorted(spans):
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        turns += [{"kind": "speaker", "start": a, "end": b, "text": name, "color": COLORS["speaker"]} for a, b in merged]
    return sorted(places, key=lambda m: m["start"]) + sorted(turns, key=lambda m: m["start"]) + sorted(notes, key=lambda m: m["start"])



def _lanes(tracks: list[dict]) -> dict[str, list[dict]]:
    # one DAW track per display name: the parts of a stopped recorder land on the same track, one after the other
    lanes: dict[str, list[dict]] = {}
    for t in sorted(tracks, key=lambda t: t["position"]):
        lanes.setdefault(t["name"], []).append(t)
    return lanes


SOURCE = {".mp3": "MP3", ".flac": "FLAC", ".ogg": "VORBIS", **dict.fromkeys((".m4a", ".aac", ".mp4", ".mov", ".m4v", ".mxf", ".mts", ".avi", ".mkv"), "VIDEO")}


def rpp(tracks: list[dict], rate: int = 48000) -> str:
    out = ['<REAPER_PROJECT 0.1 "7.0" 0', f"  SAMPLERATE {rate} 0 0"]
    marks = session_marks(tracks)
    for i, m in enumerate((m for m in marks if m["kind"] != "speaker"), 1):  # places as coloured regions, heads-ups as markers
        color = 0x1000000 | (m["color"][0] << 16) | (m["color"][1] << 8) | m["color"][2]  # shortcut: macOS byte order
        out.append(f"  MARKER {i} {m['start']:.3f} {quoteattr(m['text'])} {1 if 'end' in m else 0} {color}")
        if "end" in m:
            out.append(f"  MARKER {i} {m['end']:.3f} \"\" 1")
    turns = [m for m in marks if m["kind"] == "speaker"]
    if turns:  # who speaks when: named empty items on a track of their own, above the audio
        out += ["  <TRACK", '    NAME "Speakers"']
        for m in turns:
            out += ["    <ITEM", f"      POSITION {m['start']:.6f}", f"      LENGTH {m['end'] - m['start']:.6f}",
                    f"      NAME {quoteattr(m['text'])}", "    >"]
        out.append("  >")
    for name, items in _lanes(tracks).items():
        out += ["  <TRACK", f"    NAME {quoteattr(name)}"]
        for t in items:
            speed = 1 / (1 + t["drift_ms_per_h"] / 3_600_000)  # a slower clock plays a little slower
            out += ["    <ITEM", f"      POSITION {t['position']:.6f}", f"      LENGTH {t['duration'] / speed:.6f}",
                    f"      PLAYRATE {speed:.9f} 0 0 -1 0 0.0025", f"      NAME {quoteattr(name)}",
                    f"      <SOURCE {SOURCE.get(Path(t['path']).suffix.lower(), 'WAVE')}",
                    f"        FILE {quoteattr(str(t['path']))}", "      >", "    >"]
        out.append("  >")
    return "\n".join(out + [">", ""])


def fcpxml(title: str, tracks: list[dict], rate: int = 48000) -> str:
    """shortcut: no drift correction here (FCPXML retiming is video-frame based), only Reaper corrects drift."""
    tm = lambda s: f"{round(s * rate)}/{rate}s"  # noqa: E731
    total = max((t["position"] + t["duration"] for t in tracks), default=0.0)
    assets, clips = [], []
    for lane, (name, items) in enumerate(_lanes(tracks).items(), 1):
        for t in items:
            rid = f"r{len(assets) + 1}"
            assets.append(f'    <asset id="{rid}" name={quoteattr(name)} start="0s" duration="{tm(t["duration"])}" hasAudio="1" '
                          f'audioSources="1" audioChannels="{t["channels"]}" audioRate="{rate}">\n'
                          f'      <media-rep kind="original-media" src={quoteattr(Path(t["path"]).resolve().as_uri())}/>\n    </asset>')
            clips.append(f'          <asset-clip ref="{rid}" lane="{lane}" offset="{tm(t["position"])}" name={quoteattr(name)} '
                         f'start="0s" duration="{tm(t["duration"])}" audioRole="dialogue"/>')
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE fcpxml>", '<fcpxml version="1.9">', "  <resources>",
        '    <format id="r0" name="FFVideoFormat1080p25" frameDuration="1/25s" width="1920" height="1080"/>', *assets,
        "  </resources>", '  <library>', '    <event name="avmapper">', f"    <project name={quoteattr(title)}>",
        f'      <sequence format="r0" duration="{tm(total)}" tcStart="0s" audioLayout="stereo" audioRate="48k">',
        "        <spine>", f'        <gap name="Gap" offset="0s" start="0s" duration="{tm(total)}">', *clips,
        *[f'          <marker start="{tm(m["start"])}" duration="{tm(m["end"] - m["start"]) if "end" in m else f"1/{rate}s"}" value={quoteattr(m["text"])}/>'
          for m in session_marks(tracks)],
        "        </gap>", "        </spine>", "      </sequence>", "    </project>", "    </event>", "  </library>",
        "</fcpxml>", ""])


def aaf(path: Path, title: str, tracks: list[dict], ffmpeg: str = "ffmpeg", rate: int = 48000) -> bool:
    """AAF with the audio embedded, to hand to collaborators (Pro Tools, Media Composer, Nuendo, Resolve ...).
    An export copy, never a replacement for the originals: every channel becomes a mono 24-bit WAV inside the file.
    shortcut: no drift correction in the AAF, only Reaper corrects drift."""
    try:
        import aaf2
    except ImportError as exc:
        warn(f"no AAF for {title}, pip install pyaaf2", exc)
        return False
    tmp = Path(path).with_suffix(".aaf.part")
    with tempfile.TemporaryDirectory() as d, aaf2.open(str(tmp), "w") as f:
        comp = f.create.CompositionMob(title)
        comp.usage = "Usage_TopLevel"
        f.content.mobs.append(comp)
        for name, items in _lanes(tracks).items():
            for ch in range(max(1, int(items[0]["channels"]))):
                seq = f.create.Sequence(media_kind="sound")
                at = 0
                for i, t in enumerate(items):
                    wav = Path(d, f"{len(comp.slots)}_{i}.wav")
                    subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(t["path"]), "-af", f"pan=mono|c0=c{ch}",
                                    "-ar", str(rate), "-c:a", "pcm_s24le", str(wav)], check=True)
                    master = f.create.MasterMob(name if items[0]["channels"] == 1 else f"{name} {ch + 1}")
                    f.content.mobs.append(master)
                    slot = master.import_audio_essence(str(wav), rate)
                    start = round(t["position"] * rate)
                    if start > at:  # gap: the recorder was stopped here, keep it visible
                        seq.components.append(f.create.Filler("sound", start - at))
                    clip = master.create_source_clip(slot.slot_id)
                    seq.components.append(clip)
                    at = max(at, start) + clip.length
                    wav.unlink()
                seq.length = at  # appending does not add up the length, and some programs then show an empty timeline
                comp.create_sound_slot(edit_rate=rate).segment = seq
    tmp.replace(path)
    return True


DAWPROJECT = {"bitwig", "studioone", "cubase"}  # open the DAWproject format natively


def dawproject(path: Path, title: str, tracks: list[dict], rate: int = 48000) -> None:
    """DAWproject (Bitwig, Studio One 6.5+, Cubase 14+): a zip with project.xml, audio referenced by path."""
    ids = iter(range(1, 10**6))
    nid = lambda: f"id{next(ids)}"  # noqa: E731
    master = nid()
    struct, lanes = [], []
    for name, items in _lanes(tracks).items():
        tid, ch = nid(), max(1, int(items[0]["channels"]))
        struct.append(f'    <Track contentType="audio" loaded="true" id="{tid}" name={quoteattr(name)}>'
                      f'<Channel audioChannels="{ch}" destination="{master}" role="regular" id="{nid()}"/></Track>')
        clips = []
        for t in items:
            speed = 1 / (1 + t["drift_ms_per_h"] / 3_600_000)
            audio = (f'<Audio channels="{ch}" duration="{t["duration"]:.6f}" sampleRate="{rate}" id="{nid()}">'
                     f'<File path={quoteattr(str(Path(t["path"]).resolve()))} external="true"/></Audio>')
            if t["drift_ms_per_h"]:  # a slower clock: stretch it under the reference
                audio = (f'<Warps contentTimeUnit="seconds" timeUnit="seconds" id="{nid()}">{audio}<Warp time="0" contentTime="0"/>'
                         f'<Warp time="{t["duration"] / speed:.6f}" contentTime="{t["duration"]:.6f}"/></Warps>')
            clips.append(f'        <Clip time="{t["position"]:.6f}" duration="{t["duration"] / speed:.6f}" playStart="0" '
                         f'contentTimeUnit="seconds" name={quoteattr(name)}>{audio}</Clip>')
        lanes.append(f'      <Lanes track="{tid}" id="{nid()}"><Clips id="{nid()}">\n' + "\n".join(clips) + "\n      </Clips></Lanes>")
    xml = "\n".join([
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<Project version="1.0">',
        '  <Application name="avmapper" version="1.0"/>', "  <Structure>", *struct,
        f'    <Track contentType="audio" loaded="true" id="{nid()}" name="Master"><Channel audioChannels="2" role="master" id="{master}"/></Track>',
        "  </Structure>", f'  <Arrangement id="{nid()}">', f'    <Lanes timeUnit="seconds" id="{nid()}">', *lanes,
        "    </Lanes>", *_dp_markers(tracks, nid), "  </Arrangement>", "</Project>", ""])
    tmp = path.with_suffix(".dawproject.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.xml", xml)
        z.writestr("metadata.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<MetaData><Title>{_esc(title)}</Title></MetaData>\n')
    tmp.replace(path)


def _dp_markers(tracks: list[dict], nid) -> list[str]:
    ms = session_marks(tracks)
    if not ms:
        return []
    hexc = lambda c: "#%02x%02x%02x" % c  # noqa: E731
    return [f'    <Markers id="{nid()}">', *[f'      <Marker time="{m["start"]:.6f}" name={quoteattr(m["text"])} color="{hexc(m["color"])}"/>'
                                          for m in sorted(ms, key=lambda m: m["start"])], "    </Markers>"]


def _esc(text: str) -> str:
    return quoteattr(text)[1:-1]


def protools(folder: Path, title: str, aaf_path: Path) -> Path | None:
    """A real Pro Tools session from the AAF through PTSL (Pro Tools 2022.12+, py-ptsl), only while Pro Tools
    runs with no session open, so nobody's work is interrupted. Otherwise the AAF stays the way in."""
    try:
        import ptsl
        with ptsl.open_engine(company_name="avmapper", application_name="avmapper") as engine:
            if engine.session_name():
                return None
            engine.create_session_from_aaf(title, str(folder), str(aaf_path)).create()
            engine.close_session(save_on_close=True)
    except Exception as exc:  # not installed, Pro Tools closed or PTSL refused: the AAF is still there
        warn(f"no Pro Tools session for {title}, import the AAF", exc)
        return None
    session = folder / title / f"{title}.ptx"
    return session if session.exists() else None


def write(daw: str | None, folder: Path, title: str, tracks: list[dict], share_aaf: bool = True,
          ffmpeg: str = "ffmpeg", *, resume: bool = False) -> list[Path]:
    """Reaper: a session that opens with every track in place. Bitwig, Studio One, Cubase: a DAWproject.
    Pro Tools: a session built from the AAF while Pro Tools runs. Everything else: an FCPXML to import
    (Logic: File > Import > Final Cut Pro XML). Plus an AAF with embedded audio to send to others. The links in "1 Recordings" work in any DAW."""
    if not tracks:
        return []
    folder.mkdir(parents=True, exist_ok=True)
    if daw == "reaper":
        path = folder / f"{title}.rpp"
        if not (resume and path.exists()):
            atomic_text(path, rpp(tracks))
    elif daw in DAWPROJECT:
        path = folder / f"{title}.dawproject"
        if not (resume and path.exists()):
            dawproject(path, title, tracks)
    else:
        path = folder / f"{title} (import into {'Logic' if daw in (None, 'logic') else 'the DAW'}).fcpxml"
        if not (resume and path.exists()):
            atomic_text(path, fcpxml(title, tracks))
    made, shared = [path], folder / f"{title} (to share).aaf"
    if share_aaf or daw == "protools":
        try:
            exported = (resume and shared.is_file()) or aaf(shared, title, tracks, ffmpeg)
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            # A missing ffmpeg or unsupported codec must not block the archive.
            warn(f"no AAF for {title}", exc)
            return made
        if exported:
            made.append(shared)
            if daw == "protools":
                session = folder / title / f"{title}.ptx"
                if not (resume and session.is_file()):
                    session = protools(folder, title, shared)
                if session:
                    made.append(session)
    return made
