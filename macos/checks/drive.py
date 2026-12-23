"""Offline smoke tests for the metadata-only Drive preview."""
from pathlib import Path
from unittest.mock import Mock, patch
import sys
import tempfile
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core'))
import drive_preview as drive
import snapshot

api = Mock()
api.get.return_value.execute.return_value = dict(name='Podcast',mimeType=drive.FOLDER)
api.list.return_value.execute.side_effect = [
    dict(nextPageToken='next',files=[dict(id='sub',name='Scripts',mimeType=drive.FOLDER)]),
    dict(files=[dict(id='one',name='Take.wav',mimeType='audio/wav'),
                dict(id='two',name='Take.wav',mimeType='audio/wav')]),
    dict(files=[dict(id='doc-0123456789',name='ABC S2E7 Story',mimeType=drive.DOCUMENT)]),
]
ref='drive:SampleFolder123'
counts=[]
result=drive.inventory(api,ref[6:],snapshot.DOC,snapshot.AUDIO,counts.append)
assert counts==[0,2,3]
assert result[1]==['Scripts/ABC S2E7 Story']
assert len(result[2])==2
assert api.list.call_args_list[1].kwargs['pageToken']=='next'
with patch.object(snapshot,'read_folder',return_value=result):
    data=snapshot.scan(ref,ref)
    assert data['tracks']==2 and data['unknown']==2
    assert data['rows'][0]['links']=={'ABC S2E7 Story':'doc-0123456789'}
    with tempfile.TemporaryDirectory() as path:
        with wave.open(str(Path(path)/'ABC S2E7 Take.wav'),'wb') as audio:
            audio.setparams((1,2,16000,0,'NONE','NONE'))
            audio.writeframes(bytes(32000))
        data=snapshot.scan(ref,path)
        assert data['tracks']==1 and data['rows'][0]['status']=='Script matched'
api.get.return_value.execute.side_effect=Exception('test')
api.get.return_value.execute.side_effect.resp=Mock(status=403)
with patch.dict('os.environ',{'AVMAPPER_PREVIEW_ROOT':'/example'}), patch.object(drive,'service',return_value=(api,'reader@example.org')):
    try:
        drive.read_folder(ref[6:],snapshot.DOC,snapshot.AUDIO)
    except drive.DriveError as error:
        assert 'reader@example.org' in str(error)
    else:
        raise AssertionError('Access denial should be visible')
print('Drive pagination, duplicates, mixed sources and access errors OK')
