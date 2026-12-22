"""Archive timeline: every session as a strand along the time axis, every track as a fibre.

html(archive)  -> a self-contained page with full-text search (written to .cache/timeline.html, local only;
                  `python3 timeline.py` rebuilds it)
png(archive, new, out) -> small picture for the update mail, the new session highlighted (needs matplotlib;
                          runs in .venv-analysis: `python timeline.py png archive.json out.png [original ...]`)
archive = .cache/archive_index.json: {original path: {display_name, recorded_at, duration_s, kind, outdoors, ...}}
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime


KINDS = ("interview", "studio", "field", "ambience", "memo")


def sessions(archive: dict, new=()) -> list[dict]:
    """Group the archive's tracks into sessions; sessions without a date sort to the end."""
    out: dict[str, dict] = {}
    for original, a in archive.items():
        s = out.setdefault(a.get("session") or original, {
            "id": a.get("session") or original, "at": a.get("recorded_at"), "kind": "other",
            "outdoors": bool(a.get("outdoors")), "duration_s": 0.0, "score": None, "new": False, "unassigned": True, "tracks": []})
        s["duration_s"] = max(s["duration_s"], a.get("duration_s") or 0.0)
        if a.get("score") is not None:
            s["score"] = a["score"] if s["score"] is None else min(s["score"], a["score"])
        if a.get("kind") and s["kind"] in ("other", "ambience"):  # a voice track decides over an ambience track
            s["kind"] = a["kind"]
        s["new"] |= original in new
        s["unassigned"] &= bool(a.get("unassigned"))  # one assigned track places the whole session
        s["voices"] = s.get("voices", 0) + (a.get("kind") != "ambience")
        s["ambience"] = s.get("ambience", 0) + (a.get("kind") == "ambience")
        s["tracks"].append({"name": a.get("display_name") or original, "kind": a.get("kind"), "original": original, "link": a.get("drive_link"),
                            "script": a.get("script"), "text": a.get("transcript") or "",
                            "story": a.get("story") if a.get("unassigned") else None,
                            # for grouping in the list: index only, the files stay where they are
                            "episode": None if a.get("unassigned") else os.path.basename(a.get("episode_dir") or "").split("_", 1)[-1] or None,
                            "people": a.get("people") or [], "places": [p for p in a.get("places") or [] if p],
                            "source": a.get("source"), "device": a.get("device")})
    # Different recorder sessions can start in the very same minute.
    return sorted(out.values(), key=lambda s: (s["at"] is None, s["at"] or ""))


def status(archive: dict) -> dict:
    ss = sessions(archive)
    return {"sessions": len(ss), "hours": sum(s["duration_s"] for s in ss) / 3600, "tracks": len(archive)}


def html(archive: dict, plan=()) -> str:
    """plan: planned dates from releases.events(), drawn dashed ahead of the recorded sessions."""
    from search import STOP, tags  # imported here: the png path runs isolated (-I) without the repo on sys.path
    ss = sessions(archive)
    for s in ss:
        for t in s["tracks"]:
            t["tags"] = tags(archive[t["original"]])  # place, source, people: found by everyday words
    data = json.dumps(ss, ensure_ascii=False).replace("</", "<\\/")
    keys = "".join(f'<span><i class="k" style="background:var(--{k})"></i>{k}</span>' for k in KINDS)
    keys += '<span><i class="k" style="background:none;border-top:2px dashed var(--mute)"></i>planned</span>' if plan else ""
    return PAGE.replace("${KEYS}", keys).replace("/*DATA*/[]", data).replace("/*PLAN*/[]", json.dumps(list(plan))).replace("/*STOP*/[]", json.dumps(sorted(STOP), ensure_ascii=False)).replace("/*STAMP*/", datetime.now().strftime("%Y-%m-%d %H:%M"))


# Pitch v3, pages 8–10. Order, labels and colours are shared by the chart and its HTML key.
PAPER, INK, RED = "#F3F0E7", "#161614", "#BE2616"
CATEGORIES = {
    "interview": ("#FF563B", "Interview", "Interview"),
    "studio": ("#DAD5C8", "Studio", "Studio"),
    "ambience": ("#8E8B83", "Atmo", "Ambience"),
    "field": ("#E4D9BD", "Reportage", "Field"),
    "memo": ("#BDBAB0", "Sprachmemo", "Voice memo"),
    "whatsapp": ("#766F65", "WhatsApp", "WhatsApp"),
    "other": ("#AC9D8F", "Sonstiges", "Other"),
}


def recording_kind(track: dict) -> str:
    """One category per file. Only a positive app match identifies WhatsApp."""
    if (track.get("source_app") or "").lower() == "whatsapp":
        return "whatsapp"
    kind = track.get("kind")
    if kind in CATEGORIES and kind != "other":
        return kind
    return {"field_recorder": "field", "studio": "studio", "voice_memo": "memo",
            "messenger": "memo", "remote": "interview"}.get(track.get("source"), "other")


def distribution(archive: dict, lang: str = "en") -> list[dict]:
    """File seconds per recording type, subdivided by device and then by file."""
    groups = {}
    for track in archive.values():
        seconds = track.get("duration_s") or 0
        if seconds <= 0 or not math.isfinite(seconds):
            continue
        device = track.get("device") or track.get("source_app") or track.get("source") or ""
        groups.setdefault(recording_kind(track), {}).setdefault(device, []).append(seconds)
    return [{"kind": k, "label": de if lang == "de" else en, "colour": colour,
             "seconds": sum(sum(files) for files in groups[k].values()), "devices": list(groups[k].values())}
            for k, (colour, de, en) in CATEGORIES.items() if k in groups]


def minutes(seconds: float) -> str:
    return "<1" if 0 < seconds < 60 else str(round(seconds / 60))


def _canvas(width, height, background):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=(width / 72, height / 72), dpi=144, facecolor=background)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()
    return fig, ax


def chart_png(rows: list[dict], out: str, lang: str = "en") -> None:
    """Three rings from the pitch. Small slices also have a full-size, colour-keyed HTML label."""
    from matplotlib.colors import to_rgb
    from matplotlib.font_manager import FontProperties
    from matplotlib.patches import Wedge
    total = sum(row["seconds"] for row in rows)
    if not total:
        return
    fig, ax = _canvas(660, 660, INK)
    ax.invert_yaxis()
    centre = (330, 330)

    def sector(start, length, radius, width, colour, tint=0):
        face = tuple(c + (1 - c) * tint for c in to_rgb(colour))
        ax.add_patch(Wedge(centre, radius, 90 - start - length, 90 - start, width=width,
                           facecolor=face, edgecolor=INK, linewidth=min(2.4, length * 1.4)))

    external = []
    angle = 0
    for row in rows:
        sweep = 360 * row["seconds"] / total
        colour = row["colour"]
        sector(angle, sweep, 240, 145, colour)
        cursor = angle
        for i, files in enumerate(row["devices"]):
            sector(cursor, 360 * sum(files) / total, 277, 37, colour, .15 + .08 * (i % 2))
            for j, seconds in enumerate(files):
                part = 360 * seconds / total
                sector(cursor, part, 319, 42, colour, .32 + .1 * (j % 2))
                # Each outer segment is one file. Leave narrow segments uncluttered.
                value = minutes(seconds)
                if part >= 3 * len(value) + 3:
                    theta = math.radians(cursor + part / 2)
                    ax.text(330 + 298 * math.sin(theta), 330 + 298 * math.cos(theta), value,
                            fontsize=20, family="monospace", color=INK, ha="center", va="center")
                cursor += part
        a = angle + sweep / 2
        rad = math.radians(a)
        x, y = 330 + 168 * math.sin(rad), 330 + 168 * math.cos(rad)
        # Check all four corners of a horizontal label against its sector.
        label = row["label"]
        width = fig.canvas.get_renderer().get_text_width_height_descent(label, FontProperties(size=20), False)[0] / 2

        def fits(cx, cy):
            corners = [(cx + dx - 330, cy + dy - 330)
                       for dx in (-width / 2 - 3, width / 2 + 3) for dy in (-13, 13)]
            return all(97 < math.hypot(u, v) < 238 and
                       abs((math.degrees(math.atan2(u, v)) - a + 180) % 360 - 180) < sweep / 2
                       for u, v in corners)
        offsets = (0, -6, 6, -12, 12, -18, 18, -24, 24)
        spot = next(((x + dx, y + dy) for dx in offsets for dy in offsets if fits(x + dx, y + dy)), None)
        if spot:
            x, y = spot
            ax.text(x, y, label, color=PAPER if colour == "#766F65" else INK, ha="center", va="center", fontsize=20)
        else:
            external.append((rad, label))
        angle += sweep
    # Keep narrow labels outside the data. Fan neighbouring callouts into separate rows.
    for side in (-1, 1):
        labels = sorted((math.cos(r), math.sin(r), name) for r, name in external
                        if (1 if math.sin(r) >= 0 else -1) == side)
        last = -32
        for i, (cy, sx, name) in enumerate(labels):
            ty = min(max(last + 37, 330 + 337 * cy), 678 - 37 * (len(labels) - i - 1))
            last = ty
            edge = math.sqrt(max(0, 331 ** 2 - (ty - 330) ** 2))
            tx = 330 + side * max(75, 12 + edge)
            ax.plot([330 + 319 * sx, 330 + 330 * sx, tx], [330 + 319 * cy, 330 + 330 * cy, ty], lw=1.6, color=PAPER, clip_on=False)
            ax.text(tx + side * 8, ty, name, fontsize=20, va="center", color=PAPER,
                    ha="left" if side == 1 else "right")
    caption = "DATEI-MIN." if lang == "de" else "FILE MIN."
    main = minutes(total)
    ax.text(330, 340, main, va="center", fontsize=min(59, 228 / len(main)), color=PAPER, ha="center")
    ax.text(330, 290, caption, va="center", fontsize=17, family="monospace", color="#C9C6BB", ha="center")
    fig.savefig(out, format="png", bbox_inches="tight", pad_inches=.06)


def _strand(ax, start, axis, end, y, colour, width):
    """Layered strokes adapted from the pitch's views.py, using a fixed seed per stroke."""
    import random
    from matplotlib.collections import LineCollection
    rng = random.Random(int(start * 10 + axis + y * 37))
    bend = min(97, (end - start) * .64)
    paths, widths, alphas = [], [], []
    drift = rng.uniform(-1.9, .45)
    for i in range(14):
        d = width * ([-.45, -.28, 0, .24, .46][i] if i < 5 else rng.uniform(-.56, .56))
        points = []
        for j in range(41):
            t = j / 40
            v = t * t * (3 - 2 * t)
            points.append((start + (.5 * t + .5 * v) * bend + d * v * .62,
                           axis + (y - axis) * v + d * (.18 + .82 * v) + rng.uniform(-.3, .3)))
        for j in range(1, 31):
            t = j / 30
            points.append((start + bend + (end - start - bend) * t + d * .62,
                           y + d + math.sin(t * 5) * width * .05 + drift * t + rng.uniform(-.26, .26)))
        paths.append(points)
        widths.append(width * (.18 if i in (0, 4) else .35) if i < 5 else .6)
        alphas.append(.93 if i < 5 else rng.uniform(.26, .65))
    ax.add_collection(LineCollection(paths, colors=colour, linewidths=widths, alpha=alphas,
                                     capstyle="round", joinstyle="round"))


def png(archive: dict, new, out: str, lang: str = "en", days: int = 3) -> None:
    """Compact update timeline. Indoor sessions rise, outdoor sessions fall."""
    today = datetime.now().date().isoformat()
    grouped = {}
    for s in sessions(archive, set(new)):
        if s["at"] or s["new"]:
            grouped.setdefault((s["at"] or today)[:10], []).append(s)
    if not grouped:
        return
    # Prefer new recording days, even for an import from a much older card.
    recent = sorted(grouped, key=lambda d: (any(s["new"] for s in grouped[d]), d))
    dates = sorted(recent[-max(1, days):])
    fig, ax = _canvas(660, 316, PAPER)
    step, axis = 648 / len(dates), 176
    ax.plot([4, 656], [axis, axis], color=INK, lw=1.8, zorder=0)
    for i, day in enumerate(dates):
        left = 4 + i * step
        ax.plot([left, left], [6, 310], color="#ABA89F", lw=1.4, zorder=0)
        ax.text(left + 10, 30, day[8:10] + "." + day[5:7] + ".", color="#62625B", family="monospace", fontsize=18)
        parts = grouped[day]
        fresh = [s for s in parts if s["new"]]
        if fresh:
            amount = minutes(sum(s["duration_s"] for s in fresh))
            tag = "NEU" if lang == "de" else "NEW"
            if amount != "0":
                tag += f" / {amount} MIN"
            ax.text(left + step - 8, 56, tag, color=RED, ha="right", family="monospace",
                    fontsize=min(19, (step - 14) / (.63 * len(tag))))
        for outdoor in (False, True):
            side = [s for s in parts if s["outdoors"] == outdoor]
            for j, s in enumerate(side):
                n = len(side)
                x = left + 18 + j * (step - 36) / n
                end = left + 18 + (j + 1) * (step - 36) / n
                depth = (106 if outdoor else 94) * (j + 1) / n
                tracks = len(s["tracks"])
                gap = min(14, depth * .65 / max(1, tracks - 1), 68 / (n * tracks))
                colour = RED if s["new"] else "#96948B"
                for k in range(tracks):
                    y = axis + (depth - k * gap) * (1 if outdoor else -1)
                    _strand(ax, x, axis, end, y, colour, min(9, gap * .67))
                if s["new"]:
                    ax.plot([x], [axis], "o", ms=13, color=RED, zorder=4)
    fig.savefig(out, format="png")


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>avmapper archive</title>
<style>
:root{color-scheme:light dark;--bg:light-dark(#faf9f5,#1d1c1a);--card:light-dark(#f0eee6,#262522);--ink:light-dark(#141413,#efece4);
--mute:light-dark(#6b675e,#a29d92);--rule:light-dark(#e3dfd4,#38362f);--grid:light-dark(#14141312,#efece412);
--interview:#d9503f;--studio:#6f9bd6;--ambience:#5f8f5a;--memo:#d89aa8;--field:#3f6b5c;--other:var(--mute);--unassigned:#a35a3c}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 ui-sans-serif,system-ui,-apple-system,"Helvetica Neue",sans-serif}
main{max-width:1240px;margin:0 auto;padding:72px 32px 96px}
h1{font:400 clamp(32px,4.4vw,56px)/1.12 ui-serif,Georgia,"Times New Roman",serif;margin:0 0 56px;letter-spacing:-.015em;max-width:30ch}
h1 b{font:600 1em/1 ui-sans-serif,system-ui,-apple-system,"Helvetica Neue",sans-serif;letter-spacing:-.02em}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:24px 48px;margin:48px 0 24px}
.cols h2{font-size:20px;font-weight:600;margin:0 0 8px}.cols p{margin:0;color:var(--mute)}
.mute{color:var(--mute)}.mono{font-family:ui-monospace,"SF Mono",Menlo,monospace;color:var(--mute);font-size:14px}
input{width:100%;font:inherit;padding:10px 18px;border-radius:999px;border:1px solid var(--rule);background:var(--card);color:var(--ink);margin:24px 0 18px}
.keys{display:flex;flex-wrap:wrap;gap:18px;margin:0 0 12px;font-size:14px;color:var(--mute)}
.wrap{border-radius:6px;padding:12px 8px;overflow-x:auto;background:repeating-linear-gradient(0deg,var(--grid) 0 1px,transparent 1px 16px),
repeating-linear-gradient(90deg,var(--grid) 0 1px,transparent 1px 16px),var(--card)}
svg text{fill:var(--mute);font:12px ui-monospace,"SF Mono",Menlo,monospace}
ul{list-style:none;padding:0;margin:0 0 28px}.by{margin:40px 0 8px;color:var(--mute)}
select{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--rule);border-radius:999px;padding:4px 12px}
h3{font:400 24px/1.2 Georgia,serif;margin:28px 0 10px}h3 .mute{font:14px system-ui,sans-serif}li{display:grid;grid-template-columns:44px minmax(0,1fr);border-top:1px solid var(--rule);padding:14px 0}
li b{font-weight:600}a{color:var(--ink);text-decoration-color:var(--rule);text-underline-offset:3px}a:hover{text-decoration-color:var(--ink)}
mark{background:#d89aa866;color:inherit}.k{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
</style></head><body><main>
<p class="mono">avmapper · archive · /*STAMP*/ · <a href="map.html">project map</a></p><h1 id="head"></h1>
<div class="keys">${KEYS}</div>
<input id="q" type="search" placeholder="Ask Recall, e.g. voice memo Person A in the car" aria-label="Search the archive">
<div class="wrap"><svg id="map" role="img" aria-label="Timeline of all recording sessions"></svg></div>
<div class="cols"><div><h2>How to read it</h2><p>Each strand is one session on its recording day, each fibre one track; an ambience fibre is always green. The symbol shows the situation (studio, interview, field, atmo, memo), the figures how many people speak and the waves how many ambience tracks run along. Above the line indoors, below outdoors. Faint strands scored low on quality; a dashed rust strand is not assigned to any script or plan yet, a click shows what it sounds like. Dashed lines ahead are planned: recording, script and final cut deadlines worked out from the release rhythm.</p></div>
<div><h2>Search and open</h2><p>Recall understands everyday words: person, place (car, outdoors), source (memo, messenger, recorder), scripts and every transcript. Names are display names only; a click opens the untouched original.</p></div></div>
<div class="by">Group by <select id="by" aria-label="Group the list">
<option value="episode">episode</option><option value="session">session</option><option value="person">person</option>
<option value="place">place</option><option value="source">source</option><option value="device">device</option></select></div>
<div id="list"></div>
</main><script>{
const S=/*DATA*/[],P=/*PLAN*/[];
const $=id=>document.getElementById(id),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const fileUrl=p=>'file://'+encodeURI(p).replace(/#/g,'%23').replace(/\?/g,'%3F');
const hours=S.reduce((a,s)=>a+s.duration_s,0)/3600;
$('head').innerHTML=`<b>The archive</b> holds ${S.length} sessions with ${S.reduce((a,s)=>a+s.tracks.length,0)} tracks, ${hours.toFixed(1)} hours of material in one line through time.`;
const DAYS=[...new Set([...S.filter(s=>s.at).map(s=>s.at.slice(0,10)),...P.map(e=>e.at)])].sort();
const STOP=new Set(/*STOP*/[]),norm=t=>(' '+t).toLowerCase().replace(/[^\p{L}\p{N}_]+/gu,' ');
const hit=(s,w)=>w.every(x=>s.tracks.some(t=>norm(t.name+' '+(t.tags||'')+' '+(t.script||'')+' '+t.text).includes(' '+x)));
// flat collage illustrations on graph paper, 40x40, paper=#faf9f5 ink=#141413
const ART={studio:'<circle cx="29" cy="11" r="8" fill="#d89aa8"/><rect x="15" y="6" width="10" height="18" rx="5" fill="#141413"/><path d="M11 18a9 9 0 0 0 18 0M20 27v6M13 34h14" fill="none" stroke="#141413" stroke-width="2.4"/>',
 interview:'<circle cx="13" cy="14" r="5.5" fill="#141413"/><path d="M3 36c0-9 4.5-13 10-13s10 4 10 13z" fill="#141413"/><circle cx="27" cy="16" r="5" fill="#faf9f5"/><path d="M18 36c0-8 4-12 9-12s9 4 9 12z" fill="#faf9f5"/>',
 field:'<rect x="11" y="15" width="18" height="21" rx="2" fill="#faf9f5"/><path d="M15 21h10M15 25h10M15 29h10" stroke="#141413" stroke-width="1.6"/><path d="M15 15V8M25 15V8" stroke="#141413" stroke-width="2.2"/><circle cx="15" cy="7" r="3.2" fill="#141413"/><circle cx="25" cy="7" r="3.2" fill="#141413"/>',
 ambience:'<circle cx="28" cy="13" r="7" fill="#d89aa8"/><path d="M0 30c7-9 13-9 20-3s13 5 20-2v15H0z" fill="#faf9f5"/><path d="M3 21c4-4 7-4 11 0s7 4 11 0" fill="none" stroke="#141413" stroke-width="2"/>',
 memo:'<rect x="12" y="5" width="16" height="30" rx="3" fill="#141413"/><path d="M16 17v6M19 13v14M22 15v10M25 18v4" stroke="#faf9f5" stroke-width="1.8" stroke-linecap="round"/>',
 other:'<circle cx="20" cy="20" r="9" fill="#faf9f5"/>'};
const TILE=(k,x,y)=>`<g transform="translate(${x} ${y})"><rect width="40" height="40" rx="3" style="fill:var(--${k})"/>${ART[k]||ART.other}<rect width="40" height="40" rx="3" fill="url(#gp)"/></g>`;
const GRID='<defs><pattern id="gp" width="5" height="5" patternUnits="userSpaceOnUse"><path d="M5 0H0V5" fill="none" stroke="#141413" stroke-opacity=".18" stroke-width=".6"/></pattern></defs>';
const PERSON='<circle cx="4" cy="3" r="2.1"/><path d="M0.5 11c.3-3 1.6-4.6 3.5-4.6s3.2 1.6 3.5 4.6z"/>';
const WAVE='<path d="M0 6c1.5-2 3-2 4.5 0s3 2 4.5 0" fill="none" stroke-width="1.4"/>';
const KIND={interview:'Interview',studio:'Studio',field:'Field',ambience:'Atmo',memo:'Memo',other:'Recording'};
const dur=s=>s.duration_s>=3600?(s.duration_s/3600).toFixed(1)+' h':Math.max(1,Math.round(s.duration_s/60))+' min';
function draw(w){
  const svg=$('map'),pl=78,dw=170,H0=5,H1=22.5,C=30,LG=70,L={false:[],true:[]};
  const x=(d,h)=>pl+DAYS.indexOf(d)*dw+(Math.min(Math.max(h,H0),H1)-H0)/(H1-H0)*dw;
  const vis=S.filter(s=>s.at).map(s=>{const h=+s.at.slice(11,13)+(+s.at.slice(14,16)||0)/60||12,x0=x(s.at.slice(0,10),h);
    // the strand ends at its tile (length is in the label); the label still needs its room in the lane
    const chip=60+Math.min(s.voices,5)*10+s.ambience*12+(KIND[s.kind].length+(s.tracks.length>1?11:0)+(s.new?6:0)+9)*7;
    const x1=x0+C+40,l=L[s.outdoors];let k=l.findIndex(e=>e+12<x0);if(k<0){k=l.length;l.push(0)}l[k]=x0+C+chip;return{s,x0,x1,k,chip}});
  const W=Math.max(pl+dw*DAYS.length+20,...vis.map(v=>v.x0+C+v.chip+40));  // scrolls to the very last label
  const sy=44+Math.max(L.false.length,1)*LG+14,Hh=sy+Math.max(L.true.length,1)*LG+6;
  let g=DAYS.map((d,i)=>`<line x1="${pl+i*dw}" x2="${pl+i*dw}" y1="8" y2="${Hh-8}" style="stroke:var(--mute)" stroke-opacity=".35"/><text x="${pl+i*dw+8}" y="26">${d}</text>`).join('');
  const STEP={recording:'recording planned',script:'script due',cut:'final cut due',release:'release'},per={};
  for(const e of P){const i=per[e.at]=(per[e.at]||0)+1,px=x(e.at,12),ly=sy-LG+18;  // planned: dashed and faint, never a recorded strand
    g+=`<g opacity=".6"><line x1="${px}" x2="${px}" y1="34" y2="${Hh-8}" style="stroke:var(--mute)" stroke-dasharray="6 6"/>`
      +(e.step=='recording'?`<path d="M${px} ${sy} C${px+15} ${sy} ${px+15} ${ly} ${px+30} ${ly} L${px+70} ${ly}" fill="none" style="stroke:var(--studio)" stroke-width="5" stroke-linecap="round" stroke-dasharray="10 7"/><circle cx="${px+70}" cy="${ly}" r="5" style="fill:var(--card);stroke:var(--studio)" stroke-width="2"/>`:'')
      +`<text x="${px+6}" y="${30+i*16}" style="fill:var(--ink)">${esc(STEP[e.step]+' · E'+e.episode)}</text></g>`}
  g+=`<line x1="${pl}" x2="${W-20}" y1="${sy}" y2="${sy}" style="stroke:var(--ink)" stroke-width="1.5"/><text x="8" y="${sy-8}">indoors</text><text x="8" y="${sy+18}">outdoors</text>`;
  for(const{s,x0,x1,k}of vis){const dir=s.outdoors?1:-1,ly=sy+dir*((k+1)*LG-18),n=s.tracks.length,on=!w.length||hit(s,w),G=7.5;let p='';
    s.tracks.forEach((t,i)=>{const o=(i-(n-1)/2)*G,a=x0+C/2,c=`var(--${s.unassigned?'unassigned':t.kind=='ambience'?'ambience':s.kind})`,
      d=`M${x0} ${sy+o*.3} C${a} ${sy+o*.3} ${a} ${ly+o} ${x0+C} ${ly+o} L${x1} ${ly+o-1.5}`;  // ends a touch higher, like a hand
      p+=`<path d="${d}" style="stroke:${c}" stroke-opacity=".82"${s.unassigned?' stroke-dasharray="10 7"':''}/>`
        +`<circle cx="${x1}" cy="${ly+o-1.5}" r="${s.new?4.6:4}" style="fill:${c}" stroke="none"/>`});
    const op=on?(s.score?.45+.11*s.score:.9):.12,cy=ly-(n*G/2+26),ix=x0+C+4,px=ix+48,nv=Math.min(s.voices,5),wx=px+nv*10+(s.voices>5?18:0)+2,tx=wx+s.ambience*12+4;
    const ppl=Array.from({length:Math.min(s.voices,5)},(_,i)=>`<g transform="translate(${px+i*10} ${cy-6})">${PERSON}</g>`).join('')
      +(s.voices>5?`<text x="${px+52}" y="${cy+4}" style="fill:var(--ink)">+${s.voices-5}</text>`:'')
      +Array.from({length:s.ambience},(_,i)=>`<g transform="translate(${wx+i*12} ${cy-3})" style="stroke:var(--ambience)">${WAVE}</g>`).join('');
    const lab=`${KIND[s.kind]}${n>1?' · '+n+' tracks':''} · ${dur(s)}`;
    g+=`<a href="#${encodeURIComponent(s.id)}" opacity="${op}"><title>${esc(s.tracks.map(t=>t.name).join('\n'))}</title>
      <g fill="none" stroke-linecap="round" stroke-width="${s.new?7:6}">${p}</g>
      ${TILE(s.kind,ix,cy-20)}
      <g style="fill:var(--ink)">${ppl}</g>
      <text x="${tx}" y="${cy+4}" style="fill:var(--ink);font-family:system-ui,sans-serif;font-size:12.5px">${esc(lab)}${s.new?' · new':''}${s.unassigned?' · not assigned':''}</text>
      <path d="M${x0} ${sy} H${x1}" stroke="transparent" stroke-width="16"/></a>`}
  svg.setAttribute('width',W);svg.setAttribute('height',Hh);svg.innerHTML=GRID+g;
}
function snip(t,w){if(!w.length)return'';const i=t.toLowerCase().indexOf(w[0]);if(i<0)return'';
  return '…'+esc(t.slice(Math.max(0,i-60),i))+'<mark>'+esc(t.substr(i,w[0].length))+'</mark>'+esc(t.slice(i+w[0].length,i+w[0].length+90))+'…'}
const PLACE={small_room:'Indoors, small room',hall:'Indoors, hall',public_space:'Indoors, public space',outdoors_urban:'Outdoors, street',outdoors_nature:'Outdoors, nature'};
const BY={episode:t=>[t.episode||'Not assigned yet'],person:t=>t.people.length?t.people:['Unknown voice'],
  place:t=>t.places.length?t.places.map(p=>PLACE[p]||p):['Place unknown'],source:t=>[(t.source||'unknown').replace('_',' ')],device:t=>[t.device||'Device unknown']};
const card=(s,ts,w)=>`<li id="${esc(s.id)}"><span class="mono">${String(S.indexOf(s)+1).padStart(2,'0')}</span><div><span class="k" style="background:var(--${s.kind})"></span><b>${esc(s.at?s.at.slice(0,16).replace('T',' '):'undated')}</b> <span class="mute">${esc(s.kind)}, ${(s.duration_s/60).toFixed(0)} min${s.new?', new':''}</span>${s.unassigned?' <span style="color:var(--unassigned)">not assigned yet</span>':''}
  ${ts.map(t=>`<div><a href="${fileUrl(t.original)}">${esc(t.name)}</a>${t.link?` · <a href="${esc(t.link)}">Drive</a>`:''}${t.script?` <span class="mute">· script ${esc(t.script)}</span>`:''}${t.story?`<div>${esc(t.story)}</div>`:''}
  <div class="mute">${snip(t.text,w)}</div></div>`).join('')}</div></li>`;
function list(w){const ss=S.filter(s=>!w.length||hit(s,w)),f=BY[$('by').value];
  if(!f){$('list').innerHTML='<ul>'+ss.map(s=>card(s,s.tracks,w)).join('')+'</ul>';return}
  const G=new Map();  // group -> session -> its tracks in that group, so one session can sit under two people
  for(const s of ss)for(const t of s.tracks)for(const g of f(t)){const m=G.get(g)||G.set(g,new Map()).get(g);m.set(s,[...(m.get(s)||[]),t])}
  $('list').innerHTML=[...G].sort((a,b)=>(a[0]=='Not assigned yet')-(b[0]=='Not assigned yet')||a[0].localeCompare(b[0])).map(([g,m])=>
    `<h3>${esc(g)} <span class="mute">${[...m.values()].flat().length} tracks</span></h3><ul>${[...m].map(([s,ts])=>card(s,ts,w)).join('')}</ul>`).join('')}
const run=()=>{const w=norm($('q').value).split(' ').filter(x=>x&&!STOP.has(x));draw(w);list(w)};
$('q').addEventListener('input',run);$('by').addEventListener('change',run);run();
}</script></body></html>
"""

if __name__ == "__main__" and sys.argv[1:2] == ["png"]:
    lang = os.environ.get("AVMAPPER_MAIL_LANG", "en")
    with open(sys.argv[2], encoding="utf-8") as f:
        archive = json.load(f)
    # Publish only finished images. Either renderer can fail independently.
    def publish(path, draw):
        tmp = path + ".tmp.png"
        try:
            draw(tmp)
            if os.path.exists(tmp):
                os.replace(tmp, path)
        except Exception as exc:
            print(f"Image skipped ({type(exc).__name__})", file=sys.stderr)

    publish(sys.argv[3], lambda path: png(archive, sys.argv[4:], path, lang=lang))
    if chart := os.environ.get("AVMAPPER_CHART_OUT"):
        publish(chart, lambda path: chart_png(distribution(archive, lang), path, lang))
elif __name__ == "__main__":  # rebuild the page from the local archive index
    import config
    cache = config.cache_dir()
    with open(os.path.join(cache, "archive_index.json"), encoding="utf-8") as f:
        import releases
        from pathlib import Path
        page = html(json.load(f), releases.events(releases.plan(Path(cache), fetch=False)))
    with open(os.path.join(cache, "timeline.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print(os.path.join(cache, "timeline.html"))
