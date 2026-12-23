from pathlib import Path
import json,tempfile,subprocess,wave,sys
base=Path(__file__).resolve().parents[1]
app=base/"avmapper.app" if (base/"avmapper.app").exists() else base/"../../outputs/avmapper.app"
def scan(*args):
 return json.loads(subprocess.check_output(['/usr/bin/python3','-I','-B',app/'Contents/Resources/core/snapshot.py', *args]))
with tempfile.TemporaryDirectory() as name:
 root=Path(name)
 docs=root/'Scripts'
 audio=root/'Audio'
 docs.mkdir()
 audio.mkdir()
 assert 'error' in scan(docs,audio)
 (docs/'Kopie von ABC!_S02E07 Script.txt').write_text('Synthetic')
 with wave.open(str(audio/'ABC s2e7_Take1.wav'),'wb') as w:
  w.setparams((1,2,16000,0,'NONE','NONE'))
  w.writeframes(bytes(32000))
 data=scan(docs,audio)
 assert data['tracks']==1 and data['rows'][0]['status']=='Script matched' and data['rows'][0]['seconds']==1,data
 assert len(scan(root,root)['rows'])==1
 key=data['timeline'][0]['id']
 info=json.loads(subprocess.check_output(['/usr/bin/python3','-I','-B',app/'Contents/Resources/core/recording.py',key,docs,audio]))
 assert info['id']==key and info['peaks'] and 'error' not in info,info
 for folder in ('A','B'):
  (audio/folder).mkdir()
  (audio/folder/'Recording.wav').write_bytes((audio/'ABC s2e7_Take1.wav').read_bytes())
 d=scan(docs,audio)
 stream=subprocess.check_output(['/usr/bin/python3','-I','-B',app/'Contents/Resources/core/snapshot.py','--progress',docs,audio])
 *events,final=map(json.loads,stream.splitlines())
 assert final['rows']==d['rows']
 assert [e['phase'] for e in events[:2]]==['documents','recordings']
 overview=[e for e in events if e['phase']=='overview']
 assert all(e['total']==100 for e in overview)
 values=[e['done'] for e in overview]
 assert values==sorted(values) and {0,25,50,75,100}<=set(values)
 audio_events=[e for e in events if e['phase']=='audio']
 assert audio_events[0]['done']==0 and audio_events[-1]['done']==audio_events[-1]['total']==3
 assert audio_events[-1]['elapsed']>0 and audio_events[-1]['scripts']
 assert all(set(e)<={'phase','done','total','elapsed','scripts'} for e in events)
 refs=[t['row'] for t in d['timeline'] if t['name']=='Recording.wav']
 assert len(set(refs))==2 and all(d['rows'][i]['files']==['Recording.wav'] for i in refs)
 print('Folder checks OK, one-second audio and script matched')
if len(sys.argv)>1:
 d=scan(sys.argv[1])
 assert len(d['timeline'])==d['tracks'] and len(d['rows'])==7
 assert [r['status'] for r in d['rows']]==['Mastered']*5+['Check version','Check takes']
 assert not any('transcript' in t or 'drive_link' in t for t in d['timeline'])
 for t in d['timeline']:
  row=d['rows'][t['row']]
  assert row['code']==t['code'] and t['name'] in row['files']
 assert len({t['row'] for t in d['timeline'] if t['code']=='S5E5'})==1
 print('Archive checks OK')
