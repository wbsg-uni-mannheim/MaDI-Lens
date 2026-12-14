#!/usr/bin/env python3
"""Engineering checks against explicitly author-created source judgments."""
import csv, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
labels=json.load(open(ROOT/'work/manual_sanity.json'))['pairs']
wanted={frozenset((a,b)):(a,b,y,reason) for a,b,y,reason in labels}
found={}
for r in csv.DictReader(open(ROOT/'submission/matching/scored_pairs.csv')):
 key=frozenset((r['id1'],r['id2']))
 if key in wanted:found[key]=int(r['decision'])
errors=[]
for key,(a,b,y,reason) in wanted.items():
 if found.get(key)!=y:errors.append((a,b,y,found.get(key),reason))
print(f'Author-created sanity decisions: {len(labels)-len(errors)}/{len(labels)} agree; these are not independent labels.')
for e in errors:print('DISAGREEMENT',e)
# Structural checks cover the full exports, not just sampled IDs.
sources={};norm_ids=set()
for src in ['crossref','dblp','open_alex']:
 rows=list(csv.DictReader(open(ROOT/f'submission/normalization/{src}.csv')))
 ids=[r['record_id'] for r in rows]
 native={json.loads(line)['id'] for line in open(ROOT/f'task/input/data/{src}.jsonl')}
 assert len(ids)==len(native) and set(ids)==native
 for rid in ids:sources[rid]=src
 norm_ids.update(ids)
members=list(csv.DictReader(open(ROOT/'submission/membership.csv')))
assert len(members)==len(norm_ids) and {r['record_id'] for r in members}==norm_ids
bycluster={}
for r in members:
 assert sources[r['record_id']]==r['source']
 bycluster.setdefault(r['cluster_id'],[]).append(r['source'])
assert all(len(v)==len(set(v)) for v in bycluster.values())
fused=list(csv.DictReader(open(ROOT/'submission/fused.csv')))
assert len(fused)==len(bycluster) and {r['_id'] for r in fused}==set(bycluster)
# All accepted edges must be actual scored positives, cross-source and intra-cluster.
cluster={r['record_id']:r['cluster_id'] for r in members}
edges={frozenset((r['id1'],r['id2'])) for r in csv.DictReader(open(ROOT/'submission/correspondences.csv'))}
for key in edges:
 a,b=tuple(key);assert sources[a]!=sources[b] and cluster[a]==cluster[b]
remaining=set(edges)
scored_count=0
with open(ROOT/'submission/blocking/candidates.csv') as bf, open(ROOT/'submission/matching/scored_pairs.csv') as sf:
 br=csv.DictReader(bf);sr=csv.DictReader(sf)
 from itertools import zip_longest
 for b,s in zip_longest(br,sr):
  assert b is not None and s is not None
  assert (b['id1'],b['id2'])==(s['id1'],s['id2'])
  assert sources[b['id1']]!=sources[b['id2']]
  key=frozenset((s['id1'],s['id2']))
  if key in remaining:
   assert s['decision']=='1';remaining.remove(key)
  scored_count+=1
assert not remaining
print('Full structural audit passed:',len(norm_ids),'records,',len(fused),'entities,',scored_count,'candidates,',len(edges),'accepted edges.')
if errors:raise SystemExit(1)
