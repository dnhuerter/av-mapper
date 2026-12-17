"""Project map: one picture that links everything avmapper knows about a production.

graph(archive, project, today) -> {"nodes": [...], "edges": [[a, b], ...], "gaps": [...]}
  episode <- recording session -> people, places, script; script copies -> their owners;
  plan entries -> people, place, the sessions of that day; documents -> the people and places they name.
  A gap is whatever no path reaches from an episode (or a future plan entry), and a document linked to nothing:
  the check that nothing is left loose.
html(archive, project) -> self-contained page next to the timeline (.cache/map.html, local only;
                          `python3 projectmap.py` rebuilds it)
archive = .cache/archive_index.json, project = .cache/project_index.json (with "memory" from production_memory)
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

from timeline import sessions
from workspace import code

ACOUSTIC = {"small_room", "hall", "public_space", "outdoors_urban", "outdoors_nature"}  # room sound, not a named place
WHY = {"session": "not assigned to an episode or script", "script": "no take recorded yet",
       "person": "named in the documents, never heard in a recording", "place": "named in the documents, nothing recorded there",
       "document": "not linked to anything", "plan": "planned, no recording found"}


def graph(archive: dict, project: dict | None = None, today: date | None = None) -> dict:
    project, today = project or {}, (today or date.today()).isoformat()
    memory = project.get("memory") or {}
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str]] = set()

    def node(kind: str, name: str, sub: str = "") -> str:
        nodes.setdefault(f"{kind}:{name}", {"id": f"{kind}:{name}", "type": kind, "label": name, "sub": sub})
        return f"{kind}:{name}"

    def link(a: str, b: str) -> None:
        if a != b:
            edges.add((a, b))

    # scripts: every copy of one script (one per person) points to the family's first copy
    head = {}
    for s in memory.get("scripts") or []:
        sid = node("script", Path(s["script"]).stem, f"{s['takes']} take{'s' * (s['takes'] != 1)}")
        for name in [s["script"]] + [v["name"] for v in s.get("versions") or []]:
            head[Path(name).stem.lower()] = sid
        for v in s.get("versions") or []:
            if v.get("owner"):
                link(sid, node("person", v["owner"]))
    for name, p in (memory.get("people") or {}).items():
        pid = node("person", name, p.get("role") or "")
        nodes[pid]["sub"] = p.get("role") or ""
        if p.get("home"):
            link(pid, node("place", p["home"]))
    for name in memory.get("places") or {}:
        node("place", name)

    by_day: dict[str, list[str]] = {}
    for s in sessions(archive):
        sid = node("session", s["id"], f"{s['kind']}, {round(s['duration_s'] / 60)} min" + (f", {s['at'][:10]}" if s["at"] else ""))
        nodes[sid]["label"] = s["tracks"][0]["name"] + (f" +{len(s['tracks']) - 1}" if len(s["tracks"]) > 1 else "")
        if s["at"]:
            by_day.setdefault(s["at"][:10], []).append(sid)
        for t in s["tracks"]:
            if t["episode"]:
                link(node("episode", t["episode"], "episode"), sid)
            if t["script"]:
                link(sid, head.get(Path(t["script"]).stem.lower()) or node("script", Path(t["script"]).stem))
            for p in t["people"]:
                link(sid, node("person", p))
            for pl in t["places"]:
                if pl not in ACOUSTIC:
                    link(sid, node("place", pl))

    # the editor's own folder (workspace.py): status per episode; an episode only in the edit is on the map too
    ws = (project.get("workspace") or {}).get("episodes") or {}
    codes = {code(n["label"]): n for n in nodes.values() if n["type"] == "episode"}
    for c, e in ws.items():
        (codes.get(c) or nodes[node("episode", c)])["sub"] = e["status"]
    roots = [n for n in nodes if n.startswith("episode:")]
    for e in project.get("plan") or []:
        people = [p["name"] for p in e.get("people") or []]
        pid = node("plan", " ".join(x for x in (e.get("date"), e.get("time"), " & ".join(people)) if x) or "plan entry",
                   e.get("location") or "")
        for p in people:
            link(pid, node("person", p))
        if e.get("location"):
            link(pid, node("place", e["location"]))
        for sid in by_day.get(e.get("date") or "", []):
            link(pid, sid)
        if (e.get("date") or "") >= today:
            roots.append(pid)  # still ahead: not a gap, and its people are expected
        else:
            nodes[pid]["past"] = True

    for d in project.get("documents") or []:
        if d.get("kind") == "script" and head.get(Path(d["name"]).stem.lower()):
            continue  # already on the map as its script family
        did = node("script" if d.get("kind") == "script" else "document", Path(d["name"]).stem, d.get("kind") or "")
        for r in d.get("roles") or []:
            link(did, node("person", r["name"]))
        for pl in d.get("places") or []:
            link(did, node("place", pl))
        if d.get("kind") == "plan":
            roots.append(did)  # the plan is the frame, not a loose end

    # loose = no path from an episode or a future plan entry; people and places are shared hubs,
    # so a path may end there but not run through them (else one host would link everything)
    near: dict[str, set[str]] = {n: set() for n in nodes}
    for a, b in edges:
        near[a].add(b)
        near[b].add(a)
    seen, todo = set(roots), list(roots)
    while todo:
        n = todo.pop()
        if n.startswith(("person:", "place:")):
            continue
        for m in near[n] - seen:
            if not nodes[m].get("past") or any(x.startswith("session:") for x in near[m]):
                seen.add(m)
                todo.append(m)
    for n in nodes.values():
        n["gap"] = n["type"] != "episode" and (not near[n["id"]] if n["type"] == "document" else n["id"] not in seen)
        n["links"] = len(near[n["id"]])
    gaps = [{"type": n["type"], "label": n["label"], "why": WHY[n["type"]]} for n in nodes.values() if n["gap"]]
    return {"nodes": sorted(nodes.values(), key=lambda n: n["label"].lower()), "edges": sorted(edges), "gaps": gaps}


def html(archive: dict, project: dict | None = None) -> str:
    g = graph(archive, project)
    data = json.dumps(g, ensure_ascii=False).replace("</", "<\\/")
    name = ((project or {}).get("memory") or {}).get("name") or {}
    return (PAGE.replace("/*DATA*/{}", data).replace("/*STAMP*/", datetime.now().strftime("%Y-%m-%d %H:%M"))
            .replace("/*NAME*/", (name.get("name") or "the project").replace("<", "&lt;")))


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>avmapper project map</title>
<style>
:root{color-scheme:light dark;--bg:light-dark(#faf9f5,#1d1c1a);--card:light-dark(#f0eee6,#262522);--ink:light-dark(#141413,#efece4);
--mute:light-dark(#6b675e,#a29d92);--rule:light-dark(#e3dfd4,#38362f);--grid:light-dark(#14141312,#efece412);
--episode:#141413;--session:#d9503f;--script:#6f9bd6;--document:#9c978b;--plan:#3f6b5c;--person:#d89aa8;--place:#5f8f5a;--gap:#a35a3c}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 ui-sans-serif,system-ui,-apple-system,"Helvetica Neue",sans-serif}
main{max-width:1240px;margin:0 auto;padding:72px 32px 96px}
h1{font:400 clamp(32px,4.4vw,56px)/1.12 ui-serif,Georgia,"Times New Roman",serif;margin:0 0 40px;letter-spacing:-.015em;max-width:30ch}
h1 b{font:600 1em/1 ui-sans-serif,system-ui,sans-serif;letter-spacing:-.02em}h2{font:400 28px/1.2 Georgia,serif;margin:56px 0 12px}
.mono{font-family:ui-monospace,"SF Mono",Menlo,monospace;color:var(--mute);font-size:14px}.mute{color:var(--mute)}
a{color:var(--ink);text-decoration-color:var(--rule);text-underline-offset:3px}
.wrap{border-radius:6px;padding:12px 8px;overflow-x:auto;background:repeating-linear-gradient(0deg,var(--grid) 0 1px,transparent 1px 16px),
repeating-linear-gradient(90deg,var(--grid) 0 1px,transparent 1px 16px),var(--card)}
svg text{font:12.5px system-ui,sans-serif;fill:var(--ink)}svg .sub{fill:var(--mute);font:11px ui-monospace,Menlo,monospace}
svg .head{fill:var(--mute);font:12px ui-monospace,Menlo,monospace}g.n{cursor:pointer}
ul{list-style:none;padding:0;margin:0}li{border-top:1px solid var(--rule);padding:10px 0}li b{font-weight:600}
.k{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px}
</style></head><body><main>
<p class="mono">avmapper · project map · /*STAMP*/ · <a href="timeline.html">timeline</a></p><h1 id="head"></h1>
<div class="wrap"><svg id="map" role="img" aria-label="Map of episodes, recordings, scripts, people and places"></svg></div>
<p class="mute">Click a point to see everything it is linked to, click again to see all. Dashed rust: not linked to any episode yet.</p>
<h2 id="gh"></h2><ul id="gaps"></ul>
</main><script>{
const G=/*DATA*/{},$=id=>document.getElementById(id),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const COLS=[['Scripts, plan, documents',['script','plan','document']],['Episodes',['episode']],['Recordings',['session']],['People, places',['person','place']]];
const N=new Map(G.nodes.map(n=>[n.id,n])),near=new Map(G.nodes.map(n=>[n.id,new Set()]));
for(const[a,b]of G.edges){near.get(a).add(b);near.get(b).add(a)}
const count=t=>G.nodes.filter(n=>n.type==t).length,loose=G.gaps.length;
$('head').innerHTML=`<b>/*NAME*/</b> links ${count('episode')} episodes, ${count('session')} recordings, ${count('script')} scripts, ${count('person')} people and ${count('place')} places${loose?`, ${loose} ${loose==1?'thing is':'things are'} not linked yet.`:', nothing is left loose.'}`;
// columns; inside a column, order by the first episode a point hangs on, so lines cross less
const eps=G.nodes.filter(n=>n.type=='episode').map(n=>n.id),rank=new Map(eps.map((e,i)=>[e,i]));
for(let pass=0;pass<3;pass++)for(const n of G.nodes)if(!rank.has(n.id)||n.type!='episode'){const r=[...near.get(n.id)].map(m=>rank.get(m)).filter(x=>x!=null);if(r.length)rank.set(n.id,Math.min(...r)+.5)}
const RH=34,CW=290,pos=new Map();let H=0;
COLS.forEach(([,types],c)=>{G.nodes.filter(n=>types.includes(n.type)).sort((a,b)=>(a.gap-b.gap)||((rank.get(a.id)??1e9)-(rank.get(b.id)??1e9))||a.label.localeCompare(b.label))
  .forEach((n,i)=>{pos.set(n.id,[20+c*CW,56+i*RH]);H=Math.max(H,56+i*RH+RH)})});
function draw(focus){
  const on=focus?new Set([focus,...near.get(focus)]):null;
  let s=COLS.map(([h],c)=>`<text class="head" x="${20+c*CW}" y="24">${h}</text>`).join('');
  for(const[a,b]of G.edges){const[[x1,y1],[x2,y2]]=[pos.get(a),pos.get(b)].sort((p,q)=>p[0]-q[0]),lit=!on||(on.has(a)&&on.has(b)&&(a==focus||b==focus));
    const xa=x1+(x1==x2?0:200),m=(xa+x2)/2,dx=x1==x2?-40:0;
    s+=`<path d="M${xa} ${y1}C${m+dx} ${y1} ${m+dx} ${y2} ${x2} ${y2}" fill="none" style="stroke:var(--${N.get(a).gap||N.get(b).gap?'gap':'mute'})" stroke-opacity="${lit?(on?.9:.35):.06}" stroke-width="${on&&lit?2:1.2}"/>`}
  for(const n of G.nodes){const[x,y]=pos.get(n.id),o=!on||on.has(n.id)?1:.18;
    s+=`<g class="n" data-id="${esc(n.id)}" opacity="${o}" tabindex="0"><title>${esc(n.label)}${n.gap?' · '+esc(G.gaps.find(g=>g.label==n.label&&g.type==n.type).why):''}</title>
      <circle cx="${x+6}" cy="${y}" r="${n.type=='episode'?7:5}" style="fill:var(--${n.type})${n.gap?';stroke:var(--gap);stroke-dasharray:3 2':''}" ${n.gap?'fill-opacity=".25" stroke-width="1.6"':''}/>
      <text x="${x+18}" y="${y+1}">${esc(n.label.length>28?n.label.slice(0,27)+'…':n.label)}</text>
      <text class="sub" x="${x+18}" y="${y+14}">${esc(n.sub||n.type)}</text></g>`}
  const svg=$('map');svg.setAttribute('width',20+COLS.length*CW);svg.setAttribute('height',H);svg.innerHTML=s;
  svg.querySelectorAll('g.n').forEach(el=>{const go=()=>draw(focus==el.dataset.id?null:el.dataset.id);el.onclick=go;el.onkeydown=e=>e.key=='Enter'&&go()});
}
draw(null);
// the gap check, short: per kind the first three, the rest as a number
const by=new Map();for(const g of G.gaps)by.set(g.why,[...(by.get(g.why)||[]),g]);
$('gh').textContent=loose?'Not linked yet':'Everything is linked';
$('gaps').innerHTML=[...by].map(([why,gs])=>`<li><span class="k" style="background:var(--${gs[0].type})"></span><b>${gs.length}</b> <span class="mute">${esc(why)}:</span> ${gs.slice(0,3).map(g=>esc(g.label)).join(', ')}${gs.length>3?` and ${gs.length-3} more`:''}</li>`).join('');
}</script></body></html>
"""

if __name__ == "__main__":  # rebuild the page from the local indexes
    cache = Path(os.path.dirname(os.path.abspath(__file__))) / ".cache"
    archive = json.loads((cache / "archive_index.json").read_text(encoding="utf-8"))
    pi = cache / "project_index.json"
    (cache / "map.html").write_text(html(archive, json.loads(pi.read_text(encoding="utf-8")) if pi.exists() else {}), encoding="utf-8")
    print(cache / "map.html")
