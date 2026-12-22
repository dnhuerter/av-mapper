"""Synthetic grouping checks. No external files or accounts."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core'))
from snapshot import summary

def groups(tracks):
    result=summary('Demo',tracks,[],{},{},0,False)
    assert sum(row['count'] for row in result['rows'])==len(tracks)==len(result['timeline'])
    return [(r['kind'],r['count']) for r in result['rows']]

assert groups({'Interview_Maria_Take1.wav':{},'Interview_Maria_Take2.wav':{}})==[('interview',2)]
assert groups({'Kapitel_1.wav':{},'Chapter_2.wav':{}})==[('chapter',1),('chapter',1)]
assert groups({'A.wav':dict(recorded_at='2026-01-03T08:00:00'),
               'B.wav':dict(recorded_at='2026-01-03T08:10:00'),
               'C.wav':dict(recorded_at='2026-01-03T12:00:00')})==[('session',2),('session',1)]
assert groups({'A.wav':dict(recorded_at='2026-01-03'),'B.wav':dict(recorded_at='2026-01-03')})==[('day',2)]
assert groups({'S1E1.wav':{},'clip.wav':{}})==[('episode',1),('unsorted',1)]
assert groups({'A/clip.wav':dict(relative_folder='A'),'B/clip.wav':dict(relative_folder='B')})==[('folder',1),('folder',1)]
print('Grouping checks passed')
