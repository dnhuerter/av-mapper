"""Read-only project grouping for recordings without an episode code."""
from datetime import datetime, timedelta
from pathlib import Path
import re
import unicodedata

SESSION_BREAK = timedelta(minutes=45)
# Named the same in every project, so only the folder above says what is in them.
AUDIO_FOLDERS = {'audio', 'audio files', 'aufnahmen', 'media', 'recordings', 'wav'}


def timestamp(value):
    """Only use recording dates. Never infer them from file modification times."""
    if not value:
        return ''
    try:
        text = str(value).strip()
        if len(text) == 10:
            return datetime.strptime(text, '%Y-%m-%d').date().isoformat()
        return datetime.fromisoformat(text[:19]).isoformat()
    except ValueError:
        return ''


def clean(value):
    return ' '.join(unicodedata.normalize('NFC', value).replace('_', ' ').split()).strip(' -:–')


def folder_title(folder):
    names = [clean(name) for name in Path(folder).parts]
    while len(names)>1 and names[-1].casefold() in AUDIO_FOLDERS:
        names.pop()
    if names[-1:] and names[-1].casefold()=='bounces':
        return ' · '.join(names[-2:])
    return names[-1] if names else ''


def marked(text):
    """Only treat explicitly labelled names as editorial information."""
    text = re.sub(r'^20\d\d[- .]?\d\d[- .]?\d\d(?:[ -]?\d{6})?[ -]+','',clean(text))
    text = re.split(r'(?i)\b(?:take|mic|track|spur|teil|part|tr)\s*\d+\b|\b20\d\d[- .]?\d\d[- .]?\d\d', text)[0].strip(' -')
    chapter = re.search(r'(?i)\b(?:kapitel|chapter)\s*0*(\d{1,3})\b(.*)', text)
    if chapter:
        number = str(int(chapter[1]))
        return 'chapter', number, clean(chapter[2]) or 'Chapter '+number
    for kind, prefix in [('topic',r'thema|topic'), ('interview',r'interview(?:\s+(?:mit|with))?'),
                         ('location',r'ort|location|reportage|field recording')]:
        match = re.search(r'(?i)\b(?:'+prefix+r')[ :–-]+(.+)$',text)
        if match:
            name = re.sub(r'[ -]+\d{1,4}$','',clean(match[1]))
            if len(name)>1 and any(c.isalpha() for c in name):
                return kind, name.casefold(), name
    return None


def evidence(path, track):
    folder = track.get('relative_folder','')
    hints = [Path(path).stem, *reversed(Path(folder).parts)]
    if track.get('script'):
        hints.append(Path(track['script']).stem)
    labels = [result for hint in hints if (result := marked(hint))]
    for kind in ('chapter','topic','interview','location'):
        value = track.get(kind)
        if isinstance(value,str) and clean(value):
            labels.append((kind,clean(value).casefold(),clean(value)))
    if track.get('kind') == 'interview' and not any(k=='interview' for k,_,_ in labels):
        people = sorted({clean(p) for p in track.get('people') or [] if isinstance(p,str) and clean(p)})
        if people:
            names = ' & '.join(people)
            labels.append(('interview',names.casefold(),names))
    for kind in ('chapter','topic','interview','location'):
        options = [entry for entry in labels if entry[0]==kind]
        if options:
            return options[0] if len({entry[1] for entry in options})==1 else None
    return None


def collect(pairs):
    """Each input path occurs once. Keys stay internal, including folder and session IDs."""
    groups = {}
    recent = {}
    for path,t in sorted(pairs,key=lambda p:(p[1].get('recorded_at') or 'z',p[0])):
        at = t.get('recorded_at') or ''
        day = at[:10]
        folder = t.get('relative_folder','')
        scope = t.get('folder_key',folder)
        folder_name = folder_title(folder)
        hint = evidence(path,t)
        if hint and hint[0]!='location':
            kind,key,title = hint
            identity = (kind,key)
            note = {'chapter':'Grouped by chapter number.', 'topic':'Grouped by the named topic.',
                    'interview':'Grouped by the interview name.'}[kind]
        elif hint and day:
            kind,title = 'day',hint[2]
            identity = ('location',day,hint[1])
            note = 'Same recording day and location label.'
        elif t.get('session'):
            kind,title = 'session',folder_name or Path(path).stem
            identity = ('session',str(t['session']))
            note = 'These recordings share a session in the project index.'
        elif len(at)>10:
            start = datetime.fromisoformat(at)
            device = t.get('device') or t.get('source_app') or t.get('source') or ''
            bucket = (scope,day,device)
            finish,identity = recent.get(bucket,(None,None))
            if finish is None or start-finish>SESSION_BREAK:
                identity = ('timed',path)
            finish = max(finish or start,start+timedelta(seconds=max(0,t.get('duration_s') or 0)))
            recent[bucket] = finish,identity
            kind,title = 'session',(folder_name or 'Recording')+' · '+at[11:16]
            note = 'Grouped by folder, recording day and available device information. A gap over 45 minutes starts a new session.'
        elif day:
            kind,title = 'day',folder_name or 'Recording day'
            identity = ('day',scope,day)
            note = 'Grouped by folder and day. Exact recording times are unavailable.'
        elif folder_name:
            kind,title = 'folder',folder_name
            identity = ('folder',scope)
            note = 'Grouped by source folder. Recording dates are unavailable.'
        else:
            kind,title = 'unsorted','Unsorted recordings'
            identity = ('unsorted',scope)
            note = 'There is no reliable date or project label for these recordings.'
        group = groups.setdefault(identity,dict(kind=kind,name=title,note=note,pairs=[]))
        if kind=='chapter':
            group['number']=int(key) if key.isdigit() else 0
            if group['name'].startswith('Chapter '):
                group['name']=title
        group['pairs'].append((path,t))
    return sorted(groups.values(),key=lambda g:(g.get('number',float('inf')),
                  g['pairs'][0][1].get('recorded_at') or 'z',g['name'].casefold()))
