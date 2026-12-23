"""One recording in detail for the file view: waveform, facts and timed transcript. Read-only, nothing is stored.

recording.py <id> <cache>            a recording from the linked archive
recording.py <id> <docs> <audio>     a recording from a folder preview
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import wave
from array import array
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import detection
import editorial
import releases
import timeline
from snapshot import AUDIO, files, ident, load

BINS = 480
RATE = 8000
PLACES = {'small_room':'Small room', 'hall':'Hall', 'public_space':'Public indoor space',
          'outdoors_urban':'Outdoors, street', 'outdoors_nature':'Outdoors, nature'}
REVERB = {'dry':'Dry', 'reverberant':'Reverberant', 'very_reverberant':'Very reverberant'}


def convert(source, target):
    subprocess.run(['/usr/bin/afconvert','-f','WAVE','-d','LEI16@'+str(RATE),'-c','1','--mix',str(source),str(target)],
                   check=True,timeout=240,capture_output=True)


def waveform(path):
    """Loudest sample per slice, 0 to 1 relative to the peak of the file."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder)/'mono.wav'
        convert(path, target)
        with wave.open(str(target),'rb') as audio:
            total = audio.getnframes()
            peaks = []
            for i in range(min(BINS,total)):
                part = array('h',audio.readframes((i+1)*total//BINS-i*total//BINS if total>BINS else 1))
                peaks.append(max(max(part),-min(part)) if part else 0)
    top = max(peaks,default=0) or 1
    return [round(p/top,3) for p in peaks]


def report_for(path, track):
    folder = Path(track.get('episode_dir') or '/nonexistent')
    for file in sorted(folder.glob('avmapper_report*.json')):
        report = load(file)
        if report.get('original')==str(path):
            return report
        if not report.get('original') and report.get('file')==Path(path).name:
            return report
    return {}


def transcript(cache, path, track):
    """Older transcripts are only named after the file. Use one only if it holds this recording's text."""
    folder = cache/'transcripts'
    options = [folder/(Path(path).stem+'.segments.json')]
    if track.get('recording_id'):
        options.insert(0,folder/'by-id'/(track['recording_id']+'.segments.json'))
    for file in options:
        segments = load(file,[])
        if segments and ' '.join(s.get('text','') for s in segments)==track.get('transcript'):
            return segments
    return []


def on_script(segments, text):
    """Per segment: True if most of its words follow the script, None if it is too short to tell."""
    grams = set(editorial._grams(editorial._words(text)))
    owner = [i for i,s in enumerate(segments) for _ in editorial._words(s['text'])]
    words = [w for s in segments for w in editorial._words(s['text'])]
    hits = set()
    for start,gram in enumerate(editorial._grams(words)):
        if gram in grams:
            hits.update(range(start,start+4))
    size,found = [0]*len(segments),[0]*len(segments)
    for n,i in enumerate(owner):
        size[i] += 1
        found[i] += n in hits
    return [None if n<4 else f*2>=n for n,f in zip(size,found)]


def script_text(cache, name):
    # shortcut: only scripts exported to the default downloads folder, read AVMAPPER_DOWNLOAD_DIR if someone moves it
    file = cache.parent/'downloads'/(re.sub(r'[\\/:]+','_',name)+'.txt')
    return file.read_text(encoding='utf-8',errors='ignore') if file.is_file() else ''


def facts(track, report):
    quality, room = report.get('quality') or {}, report.get('room') or {}
    where = [PLACES[p] for p in report.get('places') or track.get('places') or [room.get('place')] if p in PLACES]
    speakers = [s['name'] for s in report.get('speakers') or [] if s.get('name')] or track.get('people') or []
    score = quality.get('score') or track.get('score')
    rate, channels = report.get('sample_rate'), report.get('channels')
    form = [f'{rate/1000:g} kHz' if rate else '', {1:'Mono',2:'Stereo'}.get(channels,f'{channels} channels' if channels else ''),
            (report.get('codec') or '').upper().replace('_',' ')]
    def number(key, unit):
        return '' if quality.get(key) is None else f'{quality[key]:g} {unit}'
    groups = [
        ('Sound',[('Quality',f'{score}/5' if score else ''),('Noise floor',number('noise_floor_dbfs','dBFS')),
                  ('Speech to noise',number('snr_db','dB')),('Level spread',number('level_spread_db','dB')),
                  ('Room',REVERB.get(room.get('reverb'),'')),
                  ('Speech',f"{report['speech_ratio']:.0%}" if report.get('speech_ratio') is not None else '')]),
        ('Production',[('Voices',', '.join(speakers)),('Place',', '.join(dict.fromkeys(where))),
                       ('Recorded',(track.get('recorded_at') or '').replace('T',' ')[:16]),
                       ('Script',Path(track.get('script') or '').name)]),
        ('Device & format',[('Device',track.get('device') or report.get('device') or ''),
                            ('Source',(track.get('source_app') or track.get('source') or '').replace('_',' ').capitalize()),
                            ('Format',' · '.join(f for f in form if f)),('Drive',track.get('drive') or '')])]
    return [[title,[[k,v] for k,v in rows if v]] for title,rows in groups if any(v for _,v in rows)]


PURPOSE = {'interview':'Interview', 'ambience':'Ambience', 'field':'Field recording', 'memo':'Voice memo', 'whatsapp':'WhatsApp message'}
REDO = re.compile(r'korrek|correct|pickup|retake',re.I)
PART = re.compile(r'(?:part|teil)[ _-]*0*(\d+)',re.I)


def purpose(path, track, voices, seconds):
    """What the recording is for in the project. Only says what names, voices and the index support."""
    name = Path(path).stem
    kind = timeline.recording_kind(track)
    code = editorial.episode(path,track.get('script'),*Path(track.get('relative_folder') or '').parts)
    who = ' and '.join(voices) if len(voices)<3 else ', '.join(voices[:-1])+' and '+voices[-1]
    if REDO.search(name) and seconds and seconds<300:
        what = 'Short correction'
    elif kind=='studio':
        # One voice in the studio for an episode is its host track. Without an episode the role stays open.
        what = 'Host recording' if code and len(voices)==1 else 'Studio recording'
        if REDO.search(name):
            what = 'Corrected '+what.lower()
    else:
        what = PURPOSE.get(kind,'Recording')
    if who:
        what += (' with ' if kind in ('interview','field') or len(voices)>1 else ' by ')+who
    if code:
        what += ' for episode '+code.split('E')[1]
    part = PART.search(name)
    return what+(', part '+part[1] if part else '')+('.' if code else '. Not assigned to an episode yet.')


COMPLETE = 'Complete script of the episode read.'


def completeness(share, remaining):
    if share>=.9 and not remaining:
        return COMPLETE
    return f'Covers about {share:.0%} of the script.' if share>=.1 else ''


def script_status(cache, path, track, text):
    """Interviews are never compared with a script. The review covers all takes of an episode together."""
    if timeline.recording_kind(track)=='interview' or not track.get('transcript'):
        return ''
    if text:
        body = editorial.split_script(text)[0]
        said = [track['transcript']]
        return completeness(editorial.read_share(body,said),editorial.coverage(body,said)['remaining'])
    code = editorial.episode(path,track.get('script'))
    review = load(cache/'script_review.json',{}).get(code) or {}
    takes = [p for p,t in load(cache/'archive_index.json').items() if editorial.episode(p,t.get('script'))==code]
    if len(takes)!=1 or review.get('status')!='matched':
        return ''
    if 'read' in review:
        return completeness(review['read'],review.get('remaining'))
    return 'Script read through to the end.' if review.get('remaining')==0 else ''


def cut_due(cache, code, today=None):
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
    return next((e['cut'] for e in (plan or {}).get('next',[]) if f"S{e['season']}E{e['episode']}"==code),'')


def assignment(track, report):
    reason = report.get('reason') or {}
    code = reason.get('code')
    if code=='episode_code':
        return 'Matched by episode code '+', '.join(reason.get('words') or [])+'.'
    if code=='file_name':
        return 'Matched by file name: '+', '.join(reason.get('words') or [])+'.'
    if code=='tie':
        return 'More than one script could match.'
    return ''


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
        source,device = detection.source_type(Path(path).name,{})
        track = dict(source=source,device=device,recorded_at=detection.recorded_at(Path(path).name,{})[0])
    result = dict(id=key,facts=facts(track,report),assignment=assignment(track,report),peaks=[],segments=[])
    segments = transcript(cache,path,track) if cache else []
    text = script_text(cache,track['script']) if segments and track.get('script') else ''
    marks = on_script(segments,text) if text else [None]*len(segments)
    match = report.get('script_fidelity')
    if match is None and text:
        match = detection.script_fidelity(segments,text)
    result['match'] = match
    result['segments'] = [[round(s['start'],1),round(s['end'],1),s['text'].strip(),m] for s,m in zip(segments,marks) if s['text'].strip()]
    voices = sorted(report.get('speakers') or [],key=lambda s:-(s.get('share') or 0))
    result['voices'] = [v.get('name') or 'Voice '+str(n) for n,v in enumerate(voices,1)] or track.get('people') or []
    names = [v['name'] for v in voices if v.get('name')] or track.get('people') or []
    result['about'] = [line for line in (purpose(path,track,names,track.get('duration_s') or 0),
                                         script_status(cache,path,track,text) if cache else '') if line]
    done = result['about'][1:]==[COMPLETE]
    quality = (report.get('quality') or {}).get('score') or track.get('score') or 0
    result['ready'] = done and quality>=4 and report.get('cut_off') is False
    result['due'] = cut_due(cache,editorial.episode(path,track.get('script'))) if cache else ''
    session = report.get('session') or {}
    own = (session.get('sync') or {}).get(detection.track_key(report)) if report.get('file') else None
    result['offset'] = (own or {}).get('offset_s',0)
    if not Path(path).is_file():
        result['error'] = 'The original is not connected right now.'
        return result
    result['path'] = str(path)  # for the native player only, the app never passes it to the view
    try:
        result['peaks'] = waveform(path)
    except (OSError,subprocess.SubprocessError,wave.Error,EOFError):
        result['error'] = 'The waveform could not be read.'
    return result


if __name__=='__main__':
    try:
        info = detail(sys.argv[1],sys.argv[2:])
    except (OSError,ValueError,TypeError,KeyError):
        info = dict(id=sys.argv[1],error='Details could not be read. Refresh the project.')
    print(json.dumps(info,ensure_ascii=False,allow_nan=False))
