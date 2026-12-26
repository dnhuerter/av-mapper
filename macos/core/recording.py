"""One recording in detail for the file view: waveform, facts and timed transcript. Read-only, nothing is stored.

recording.py <id> <cache>            a recording from the linked archive
recording.py <id> <docs> <audio>     a recording from a folder preview
recording.py --aaf <file> <id> <cache>  all tracks of its session in sync as one AAF
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from array import array
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daw
import detection
import editorial
import releases
import timeline
from snapshot import AUDIO, VIDEO, embedded, files, ident, load, pretty

RATE = 8000
PLACES = {'small_room':'Small room', 'hall':'Hall', 'public_space':'Public indoor space'}
OUTDOORS = {'outdoors_urban':'street', 'outdoors_nature':'nature'}
REVERB = {'dry':'Dry', 'reverberant':'Reverberant', 'very_reverberant':'Very reverberant'}


def convert(source, target):
    subprocess.run(['/usr/bin/afconvert','-f','WAVE','-d','LEI16@'+str(RATE),'-c','1','--mix',str(source),str(target)],
                   check=True,timeout=240,capture_output=True)


def silences(audio):
    """Stretches of at least 3 s without any signal (below -80 dBFS), as [start, end] in seconds.
    Room tone is louder than that, so this is a muted, gated or dropped channel, not a pause in speech."""
    audio.rewind()
    out, at = [], 0.0
    while part := array('h',audio.readframes(RATE//4)):
        end = at+len(part)/RATE
        if max(max(part),-min(part))<=3:
            if out and out[-1][1]==at:
                out[-1][1] = end
            else:
                out.append([at,end])
        at = end
    return [[a,b] for a,b in out if b-a>=3]


def muted(loud, quiet):
    """Share of 50 ms slices below any room tone, without the long stretches of a dead channel."""
    low = sum(p<=10 for p in loud)  # -70 dBFS peak
    return max(0,low-sum(b-a for a,b in quiet)*20)/len(loud) if loud else 0


def retakes(text):
    """Passages of at least 8 words that were already said before. An edited recording has none."""
    words, first, again = editorial._words(text), {}, []
    for i,gram in enumerate(editorial._grams(words)):
        again.append(i-first.setdefault(gram,i)>=4)
    return sum(len(run)>=5 for run in ''.join('x' if a else ' ' for a in again).split())  # 5 sequences are 8 words


def condition(track, report, share):
    """Edited or raw, only for a voice in the studio: remote apps and messengers mute pauses on their own."""
    if timeline.recording_kind(track)!='studio' or not track.get('transcript'):
        return ''
    again = retakes(track['transcript'])
    if share<.01 and again>=3:
        return f'Raw recording with {again} repeated passages, needs cleanup.'
    if share<.05 or again:
        return ''
    score = (report.get('quality') or {}).get('score') or track.get('score') or 0
    return 'Edited, pauses cleaned up'+(', ready for production.' if score>=4 and report.get('cut_off') is False else '.')


def waveform(path):
    """Peaks of every 10 ms as base64 bytes, fine enough to see single words when zoomed in, the stretches without
    signal and the share of muted pauses."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder)/'mono.wav'
        convert(path, target)
        with wave.open(str(target),'rb') as audio:
            loud, step = [], RATE//100
            while part := array('h',audio.readframes(RATE)):
                loud += [max(max(s),-min(s)) for s in (part[i:i+step] for i in range(0,len(part),step))]
            quiet = silences(audio)
    top = max(sorted(loud)[int(len(loud)*.999)],1) if loud else 1  # a single knock must not flatten the speech
    peaks = base64.b64encode(bytes(min(255,p*255//top) for p in loud)).decode()
    return peaks, quiet, muted([max(loud[i:i+5]) for i in range(0,len(loud),5)],quiet)


def report_for(path, track):
    folder = Path(track.get('episode_dir') or '/nonexistent')
    for file in sorted(folder.glob('avmapper_report*.json')):
        report = load(file)
        if report.get('original')==str(path):
            return report
        if not report.get('original') and report.get('file')==Path(path).name:
            return report
    return {}


def session_tracks(archive, path):
    """Every track of the same session with its report, and the session itself."""
    key = archive[path].get('session')
    members = [(p,t,report_for(p,t)) for p,t in archive.items() if p==path or key and t.get('session')==key]
    group = next((r['session'] for p,_,r in members if p==path and r.get('session')),{})
    return members, group


def in_sync(archive, path):
    """Place of every track on the session's time axis, and how it got there: by sound, by the devices' clocks,
    on the same device, or unknown (then it is shown at the start and marked). The axis starts with the sound,
    a camera that ran before has a negative place."""
    members, group = session_tracks(archive,path)
    sync = group.get('sync') or {}
    out = []
    for p,_,report in members:
        found = sync.get(detection.track_key(report)) if report.get('file') else None
        if found:
            out.append(dict(id=ident(p),offset=found.get('offset_s') or 0,by=found.get('by') or '',part=found.get('part')))
        else:  # no sync at all means one device with one clock, see detection.group_sessions
            out.append(dict(id=ident(p),offset=0,by='' if sync or not report else 'device'))
    sound = {ident(p) for p,t,_ in members if Path(p).suffix.lower() not in VIDEO and t.get('source')!='camera'}
    start = min(t['offset'] for t in out if t['id'] in sound or not sound)
    return [dict(t,offset=round(t['offset']-start,2)) for t in out]


def export_aaf(target, key, cache):
    """The session as one AAF with the audio embedded. Originals are only read."""
    archive = load(cache/'archive_index.json')
    path = next(p for p in archive if ident(p)==key)
    members, group = session_tracks(archive,path)
    if any(not Path(p).is_file() for p,_,_ in members):
        return dict(error='Connect the drive with all originals of this recording first.')
    if len(members)>1 and any(not t['by'] for t in in_sync(archive,path)):
        return dict(error='These tracks have no sync yet, so an AAF would line them up wrongly.')
    ffmpeg = next((f for f in (shutil.which('ffmpeg'),'/opt/homebrew/bin/ffmpeg','/usr/local/bin/ffmpeg',
                               str(Path.home()/'.local/ffmpeg/bin/ffmpeg')) if f and Path(f).is_file()),None)
    if not ffmpeg:
        return dict(error='The AAF export needs ffmpeg.')
    reports = [dict(r or {'file':Path(p).name},original=p,display_name=Path(p).stem,duration_s=t.get('duration_s')) for p,t,r in members]
    group = dict(group,files=[detection.track_key(r) for r in reports])
    tracks = daw.layout(group,reports)
    if not daw.aaf(Path(target),Path(target).stem,tracks,ffmpeg):
        return dict(error='The AAF export needs the Python package pyaaf2.')
    clock = any(s.get('by')=='clock' for s in (group.get('sync') or {}).values())
    return dict(saved=len(tracks),clock=clock)


def transcript(cache, path, track):
    """Older transcripts are only named after the file. Use one only if it holds this recording's text."""
    folder = cache/'transcripts'
    # Entries without an ID get one from their path when word_times.py transcribes them again.
    key = track.get('recording_id') or hashlib.sha256(f'file:{path}'.encode()).hexdigest()
    options = [folder/'by-id'/(key+'.segments.json'),folder/(Path(path).stem+'.segments.json')]
    for file in options:
        segments = load(file,[])
        if segments and ' '.join(s.get('text','') for s in segments)==track.get('transcript'):
            return segments
    return []


def on_script(segments, text):
    """Per segment: True if most of its words follow the script, misheard or not, None if it is too short to tell."""
    grams = set(editorial._grams(editorial._words(text)))
    spoken = editorial.as_scripted([s['text'] for s in segments],text)
    owner = [i for i,said in enumerate(spoken) for _ in said]
    hits = editorial._hits([w for said in spoken for w in said],grams)
    size,found = [0]*len(segments),[0]*len(segments)
    for n,i in enumerate(owner):
        size[i] += 1
        found[i] += n in hits
    return [None if n<4 else f*2>=n for n,f in zip(size,found)]


def script_text(cache, name, code=None):
    # shortcut: only scripts exported to the default downloads folder, read AVMAPPER_DOWNLOAD_DIR if someone moves it
    file = cache.parent/'downloads'/(re.sub(r'[\\/:]+','_',name or '').removesuffix('.txt')+'.txt')
    if not name or not file.is_file():
        # The index may lack the script although a single export carries the episode's code.
        same = [f for f in file.parent.glob('*.txt') if code and editorial.episode(f.name)==code]
        if len(same)!=1:
            return '',name
        file = same[0]
    return file.read_text(encoding='utf-8',errors='ignore'),name or file.stem


ROOMS = {'Home':re.compile(r'\b(home|homeoffice|zu ?hause|daheim|wohnung)\b',re.I),'Studio':re.compile(r'studio\b',re.I)}


def known_place(cache, path, track, names):
    """City or place from the plan of that day, else home or studio from the episode's script or the speakers' profiles.
    The sound does not tell: a treated bedroom is as dry as a studio, and any clean WAV has the source type studio."""
    project, day = load(cache/'project_index.json',{}), (track.get('recorded_at') or '')[:10]
    planned = {e['location'] for e in project.get('plan') or [] if day and e.get('date')==day and e.get('location')}
    if planned:
        return planned.pop() if len(planned)==1 else ''
    code, voices = editorial.episode(path,track.get('script')), load(cache/'voices.json',{})
    # Other places in a script are where the story is set, not where the host reads it.
    said = [[str(p) for d in project.get('documents') or [] if d.get('kind')=='script' and code
             and editorial.episode(d['name'])==code for p in d.get('places') or []],
            [p for n in names for p in [(voices.get(n) or {}).get('records_at') or '',*((voices.get(n) or {}).get('locations') or {})]]]
    for places in said:
        found = {room for room,rx in ROOMS.items() for p in places if rx.search(p)}
        if found:
            return found.pop() if len(found)==1 else ''
    return ''


def location(track, report, place=''):
    """Known place first, then what the recording sounds like, all outdoor scenes in one go."""
    heard = list(dict.fromkeys(report.get('places') or track.get('places') or [(report.get('room') or {}).get('place')]))
    outside = [OUTDOORS[p] for p in heard if p in OUTDOORS]
    if place=='Home' and track.get('source')=='studio':
        place = 'Home studio'
    parts = [place] if place else []
    parts += [PLACES[p] for p in heard if p in PLACES and not (place and p=='small_room')]
    parts += ['Outdoors: '+' & '.join(outside)] if outside else []
    return ', '.join([*parts[:1],*(p[0].lower()+p[1:] for p in parts[1:])])


DEVICES = {'field_recorder':'Field recorder', 'voice_memo':'Phone', 'messenger':'Voice message', 'camera':'Camera',
           'remote':'Remote call', 'zoom':'Zoom recorder', 'tascam':'Tascam recorder', 'rode':'Rode recorder',
           'lavalier':'Lavalier recorder'}
APPS = {'whatsapp':'WhatsApp', 'imessage':'iMessage', 'iphone_memo':'iPhone', 'android_recorder':'Android phone',
        'zoom':'Zoom call', 'teams':'Teams call'}  # Zoom makes recorders too


def device(track, report):
    """The exact device if the file names it, else app or kind of device. A plain WAV without either stays open."""
    app = track.get('source_app') or report.get('source_app') or ''
    return (track.get('device') or report.get('device') or APPS.get(app,app.capitalize())
            or DEVICES.get(report.get('device_group') or '') or DEVICES.get(track.get('source') or '') or '')


def facts(track, report, place=''):
    quality, room = report.get('quality') or {}, report.get('room') or {}
    speakers = [s['name'] for s in report.get('speakers') or [] if s.get('name')] or track.get('people') or []
    score = quality.get('score') or track.get('score')
    rate, channels = report.get('sample_rate'), report.get('channels')
    codec = report.get('codec') or ''
    bits = re.match(r'pcm_[sf](\d+)',codec)
    form = [f'{rate/1000:g} kHz' if rate else '', bits[1]+'-bit' if bits else codec.upper(),
            {1:'Mono',2:'Stereo'}.get(channels,f'{channels} channels' if channels else '')]
    def number(key, unit):
        return '' if quality.get(key) is None else f'{quality[key]:g} {unit}'
    floor = quality.get('noise_floor_dbfs')
    # No room is that quiet: a gate or an edit muted the pauses.
    rows = [('Quality',f'{score}/5' if score else ''),
            ('Noise floor','Pauses are muted' if floor is not None and floor<-80 else number('noise_floor_dbfs','dBFS')),
            ('Speech to noise',number('snr_db','dB') if floor is None or floor>=-80 else ''),
            ('Level spread',number('level_spread_db','dB')),
            ('Room',REVERB.get(room.get('reverb'),'')),
            ('Speech',f"{report['speech_ratio']:.0%}" if report.get('speech_ratio') is not None else ''),
            ('Voices',', '.join(speakers)),
            ('Recorded',(track.get('recorded_at') or '').replace('T',' ')[:16]),
            ('Device',device(track,report)),('Location',location(track,report,place)),
            ('Format',' · '.join(f for f in form if f)),('Drive',track.get('drive') or '')]
    return [[k,v] for k,v in rows if v]


PURPOSE = {'interview':'Interview', 'ambience':'Ambience', 'field':'Field recording', 'memo':'Voice memo', 'whatsapp':'WhatsApp message'}
REDO = re.compile(r'korrek|correct|pickup|retake',re.I)


def same_audio(one, two):
    """True if two transcripts run in step: an edited copy keeps the timing between inserts, a new reading drifts."""
    def starts(segments):
        out = {}
        for s in segments:
            out.setdefault(tuple(editorial._words(s['text'])[:4]),[]).append(s['start'])
        return {k:v[0] for k,v in out.items() if len(k)==4 and len(v)==1}
    a,b = starts(one),starts(two)
    shifts = [b[k]-a[k] for k in sorted(a.keys()&b.keys(),key=a.get)]
    steps = [abs(y-x)<.5 for x,y in zip(shifts,shifts[1:])]
    # In between it could be either, so say nothing.
    share = sum(steps)/len(steps) if len(steps)>=10 else .6
    return True if share>=.75 else False if share<=.5 else None


def read_before(cache, archive, path, track, code):
    """Is this a new reading of an earlier recording of the episode? None if there is no evidence either way."""
    said, when = track.get('transcript'), track.get('recorded_at') or ''
    for other,t in archive.items():
        if not said or not code or other==path or not '' < (t.get('recorded_at') or '')[:10] < when[:10]:
            continue
        words = editorial._words(t.get('transcript') or '')
        if len(words)<300 or editorial.episode(other,t.get('script'))!=code:
            continue
        parts = [' '.join(words[i:i+30]) for i in range(0,len(words),30)]
        same = same_audio(transcript(cache,other,t),transcript(cache,path,track))
        if same is not None and editorial.read_share(parts,[said])>=.9:
            return not same


def purpose(path, track, voices, seconds, full=False, again=None):
    """What the recording is for in the project. Only says what names, voices and the index support."""
    name = Path(path).stem
    kind = timeline.recording_kind(track)
    code = editorial.episode(path,track.get('script'),*Path(track.get('relative_folder') or '').parts)
    who = ' and '.join(voices) if len(voices)<3 else ', '.join(voices[:-1])+' and '+voices[-1]
    if Path(path).suffix.lower() in VIDEO or track.get('source')=='camera':
        what = 'Camera sound'
    elif REDO.search(name) and seconds and seconds<300:
        what = 'Short correction'
    elif kind=='studio':
        # One voice in the studio for an episode is its host track. Without an episode the role stays open.
        what = 'Host recording' if code and len(voices)==1 else 'Recording'
        if again:
            what = 'Complete new '+what.lower()
        elif REDO.search(name):
            what = ('Complete corrected ' if full and again is None else 'Corrected ')+what.lower()
    else:
        what = PURPOSE.get(kind,'Recording')
    if who:
        what += (' with ' if kind in ('interview','field') or len(voices)>1 else ' by ')+who
    if code:
        what += ' for season '+code[1:].replace('E',', episode ')
    part = detection.part_number(name)
    # Most of the sound is the same. Whether passages were read again or only edited stays open.
    later = again is False and not REDO.search(name)
    return what+(f', part {part}' if part else '')+(', a later version' if later else '')+('.' if code else '. Not assigned to an episode yet.')


def episode_script(cache, archive, path, track):
    """The script of a recording, else the one its episode has: on another take or in the project documents."""
    code = editorial.episode(path,track.get('script'))
    if track.get('script') or not code:
        return track.get('script')
    names = [t['script'] for p,t in archive.items() if t.get('script') and editorial.episode(p,t['script'])==code]
    names = names or [d['name'] for d in load(cache/'project_index.json',{}).get('documents',[])
                      if d.get('kind')=='script' and editorial.episode(d['name'])==code]
    return max((Path(n).name for n in names),key=detection.script_rank,default=None)


def fixed_parts(cache, archive, code, body):
    """Paragraphs that another episode's script repeats and that its complete recording leaves out too, such as an
    intro from the edit template. Without a complete recording to compare, nothing counts as fixed."""
    out = set()
    for file in (cache.parent/'downloads').glob('*.txt'):
        other = editorial.episode(file.name)
        said = [t['transcript'] for p,t in archive.items() if t.get('transcript') and editorial.episode(p,t.get('script'))==other]
        if not other or other==code or not said:
            continue
        text = file.read_text(encoding='utf-8',errors='ignore')
        if editorial.read_share(editorial.split_script(text)[0],said)<.9:
            continue
        repeated = editorial.gaps(body,[text])
        spoken = editorial.gaps(body,said)
        inside = lambda i,runs: any(a<=i<=b for a,b in runs)  # noqa: E731
        out |= {i for i,p in enumerate(body) if len(editorial._words(p))>=12 and not inside(i,repeated) and inside(i,spoken)}
    return out


def script_line(title, share, remaining, body=(), said=()):
    """How much of the script is on the recording, one statement per line. Naming passages needs the script text."""
    title = pretty(title)
    if share>=.9 and not remaining:
        return 'Full recording of script: '+title
    if share<.1:
        return ''
    lines = [f'{share:.0%} of script: {title}']
    open_ = editorial.gaps(body,said)
    last = editorial.coverage(body,said)['last'] if body else 0
    missing = [g for g in open_ if g[0]<last]
    if missing:
        size = lambda g: sum(len(p.split()) for p in body[g[0]:g[1]+1])  # noqa: E731
        shown = sorted(sorted(missing,key=size,reverse=True)[:2])
        lines.append('Missing: '+', '.join('“'+' '.join(body[a].split()[:5]).rstrip(',.:;–- ')+' …”' for a,_ in shown)
                     +(f' and {len(missing)-2} more' if len(missing)>2 else ''))
    if remaining and last:
        lines.insert(1,'Ended after “… '+' '.join(body[last-1].split()[-5:]).rstrip('.')+'”')
    return '\n'.join(lines)


def script_status(cache, path, track, text, title):
    """The lines about the script, whether all of it is read and what was not counted. Never for interviews."""
    share, remaining, body, said, left_out = 0, 0, (), [track.get('transcript') or ''], ''
    if timeline.recording_kind(track)=='interview' or not said[0]:
        return '', False, ''
    if text:
        body = editorial.split_script(text)[0]
        fixed = fixed_parts(cache,load(cache/'archive_index.json'),editorial.episode(path,title),body)
        missing = editorial.gaps(body,said)
        fixed = {i for i in fixed if any(a<=i<=b for a,b in missing)}  # only what is missing here
        if fixed:
            start, end = missing[0], missing[-1]
            names = [n for n,(a,b),edge in (('intro',start,start[0]*10<len(body)),('outro',end,end[1]*10>=len(body)*9))
                     if edge and any(a<=i<=b for i in fixed)] or ['passages']
            left_out = 'Recurring '+' and '.join(names)+' not counted.'
        body = [p for i,p in enumerate(body) if i not in fixed]
        share, remaining = editorial.read_share(body,said), editorial.coverage(body,said)['remaining']
    else:
        # The review covers all takes of an episode together, so it only speaks for a single one.
        code = editorial.episode(path,track.get('script'))
        review = load(cache/'script_review.json',{}).get(code) or {}
        takes = [p for p,t in load(cache/'archive_index.json').items() if editorial.episode(p,t.get('script'))==code]
        if len(takes)==1 and review.get('status')=='matched':
            title = title or review.get('script')
            share, remaining = review.get('read') or 0, review.get('remaining')
            if 'read' not in review and remaining==0 and title:  # reviews before `read` only know the ending
                return 'Read to the end of script: '+pretty(title), False, ''
    line = script_line(title,share,remaining,body,said) if title else ''
    return line, share>=.9 and not remaining, left_out if line else ''


def latest_season(archive):
    """A feed without season numbers plans the season that is being produced."""
    codes = [editorial.episode(p,t.get('script')) for p,t in archive.items()]
    return max((int(c[1:].split('E')[0]) for c in codes if c),default=None)


def cut_due(cache, code, latest, today=None):
    """Deadline for the final cut from the feed the nightly run saved. No network here."""
    feed = cache/'feed.xml'
    if not code or not feed.is_file():
        return ''
    lead = load(cache.parent/'avmapper.local.json',{}).get('AVMAPPER_LEAD_DAYS')
    if lead:
        os.environ.setdefault('AVMAPPER_LEAD_DAYS',str(lead))
    try:
        plan = releases.make_plan(releases.releases(feed.read_text(encoding='utf-8')),today or date.today(),releases.lead_days())
    except (ValueError,SyntaxError):  # a broken feed is an XML ParseError, a SyntaxError
        return ''
    return next((e['cut'] for e in (plan or {}).get('next',[]) if f"S{e['season'] or latest}E{e['episode']}"==code),'')


def probe(path):
    out = subprocess.run(['/usr/bin/afinfo',str(path)],timeout=6,capture_output=True,env={'LC_ALL':'C'}).stdout.decode(errors='ignore')
    m = re.search(r'(\d+) ch, +(\d+) Hz',out)
    return dict(channels=int(m[1]),sample_rate=int(m[2])) if m else {}


def detail(key, folders):
    cache = Path(folders[0]) if len(folders)==1 else None
    if cache:
        archive = load(cache/'archive_index.json')
        path = next((p for p in archive if ident(p)==key),None)
        track = archive.get(path) or {}
    else:
        path = None if folders[1].startswith('drive:') else next(
            (str(p) for p in files(Path(folders[1]),AUDIO) if ident(p)==key),None)
        track = {}
    if not path:
        return dict(id=key,error='This recording is only known by name.' if not cache else
                    'This recording is no longer in the index. Refresh the project.')
    report = report_for(path,track) if cache else {}
    if not report:
        try:
            report = probe(path)
        except (OSError,subprocess.TimeoutExpired):
            pass
    if not cache:
        info = embedded(path)
        source,device = detection.source_type(Path(path).name,info)
        track = dict(source=source,device=device,recorded_at=detection.recorded_at(Path(path).name,info)[0])
    speakers = [v['name'] for v in report.get('speakers') or [] if v.get('name')] or track.get('people') or []
    result = dict(id=key,facts=facts(track,report,known_place(cache,path,track,speakers) if cache else ''),peaks=[],segments=[])
    segments = transcript(cache,path,track) if cache else []
    interview = timeline.recording_kind(track)=='interview'  # never compared with a script
    code = editorial.episode(path,track.get('script'))
    title = episode_script(cache,archive,path,track) if cache else None
    text, title = script_text(cache,title,code) if segments and not interview else ('',title)
    marks = on_script(segments,text) if text else [None]*len(segments)
    match = report.get('script_fidelity')
    if match is None and text:
        match = detection.script_fidelity(segments,text)
    result['match'] = match
    result['segments'] = [[round(s['start'],2),round(s['end'],2),s['text'].strip(),m,s.get('words') or []] for s,m in zip(segments,marks) if s['text'].strip()]
    voices = sorted(report.get('speakers') or [],key=lambda s:-(s.get('share') or 0))
    result['voices'] = [v.get('name') or 'Voice '+str(n) for n,v in enumerate(voices,1)] or track.get('people') or []
    names = [v['name'] for v in voices if v.get('name')] or track.get('people') or []
    line, done, result['hint'] = script_status(cache,path,track,text,title) if cache else ('',False,'')
    again = read_before(cache,archive,path,track,code) if cache else None
    part = detection.part_number(Path(path).stem)
    if part and 'Ended after' in line and not any(
            editorial.episode(p,t.get('script'))==code and detection.part_number(Path(p).stem)==part+1
            for p,t in archive.items()):
        line = line.replace('Ended after',f'Part {part+1} is missing. Ended after')
    result['about'] = [purpose(path,track,names,track.get('duration_s') or 0,done,again),*line.split('\n')]
    result['about'] = [t for t in result['about'] if t]
    result['due'] = cut_due(cache,code,latest_season(archive)) if cache else ''
    result['session'] = in_sync(archive,path) if cache else []
    if not Path(path).is_file():
        result['error'] = ('The original is in Google Drive, not on this Mac.' if track.get('drive_link') else
                           'The original is not connected right now.')
        return result
    result['path'] = str(path)  # for the native player only, the app never passes it to the view
    try:
        result['peaks'],result['silent'],share = waveform(path)
        result['state'] = condition(track,report,share)
        if '% of script' in line:  # a part of the script is no finished recording
            result['state'] = result['state'].replace(', ready for production','')
    except (OSError,subprocess.SubprocessError,wave.Error,EOFError):
        result['error'] = 'The waveform could not be read.'
    return result


if __name__=='__main__':
    if sys.argv[1]=='--aaf':
        try:
            info = export_aaf(sys.argv[2],sys.argv[3],Path(sys.argv[4]))
        except (OSError,ValueError,TypeError,KeyError,StopIteration,subprocess.SubprocessError):
            info = dict(error='The AAF could not be written.')
    else:
        try:
            info = detail(sys.argv[1],sys.argv[2:])
        except (OSError,ValueError,TypeError,KeyError):
            info = dict(id=sys.argv[1],error='Details could not be read. Refresh the project.')
    print(json.dumps(info,ensure_ascii=False,allow_nan=False))
