"""Additional gold-free coverage, schema and graph invariants."""
import csv
import json
from collections import defaultdict
from pathlib import Path

root=Path(__file__).resolve().parent.parent
out=root/'submission'
attrs=list(json.loads((root/'task/input/schemamatching/target_schema.json').read_text())['properties'])
native={}
for source,idcol in [('discogs','rec_uid'),('musicbrainz','Attribute_1'),('lastfm','item_code')]:
    ids={r[idcol] for r in csv.DictReader((root/f'task/input/data/{source}.csv').open())}
    rows=list(csv.DictReader((out/f'normalization/{source}.csv').open()))
    assert len(rows)==len(ids)
    assert {r['record_id'] for r in rows}==ids
    assert all(r['id']==r['record_id'] for r in rows)
    native.update({i:source for i in ids})
fused={r['_id']:r for r in csv.DictReader((out/'fused.csv').open())}
members=list(csv.DictReader((out/'membership.csv').open()))
assert len(members)==len(native)
assert {r['record_id'] for r in members}==set(native)
assert all(r['source']==native[r['record_id']] and r['cluster_id'] in fused for r in members)
cluster_of={r['record_id']:r['cluster_id'] for r in members}
groups=defaultdict(list)
for r in members:groups[r['cluster_id']].append(r)
assert set(groups)==set(fused)
assert all(len({r['source'] for r in group})==len(group) for group in groups.values())
genres={r['Genre Name'] for r in csv.DictReader((root/'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
for r in fused.values():
    assert set(r)=={'_id',*attrs}
    assert not r['genre'] or r['genre'] in genres
    assert not r['duration'] or (r['duration'].isdigit() and 1<=int(r['duration'])<=86400)
    assert not r['tracks'] or isinstance(json.loads(r['tracks']),list)

def pair(r):return tuple(sorted((r['id1'],r['id2'])))
candidates={pair(r) for r in csv.DictReader((out/'blocking/candidates.csv').open())}
scored={pair(r):r for r in csv.DictReader((out/'matching/scored_pairs.csv').open())}
assert candidates==set(scored)
assert all(native[a]!=native[b] for a,b in candidates)
correspondences=list(csv.DictReader((out/'correspondences.csv').open()))
assert len({pair(r) for r in correspondences})==len(correspondences)
for r in correspondences:
    assert pair(r) in candidates
    assert scored[pair(r)]['decision']=='1'
    assert scored[pair(r)]['score']==r['score']
    assert cluster_of[r['id1']]==cluster_of[r['id2']]
print('Additional invariants passed:',len(native),'source records;',len(candidates),'unique scored candidates;',len(fused),'entities.')
