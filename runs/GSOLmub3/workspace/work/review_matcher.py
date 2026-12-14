#!/usr/bin/env python3
"""Inspect unlabeled score strata without treating them as truth."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
import numpy as np

records=p.prepare(p.load_records())
byid={r['id']:r for rows in records.values() for r in rows}
strata=p.collections.defaultdict(list)
counts=p.collections.Counter()
for row in p.read_csv(p.OUT/'matching/scored_pairs.csv'):
    a,b=byid[row['id1']],byid[row['id2']]
    score=float(row['score'])
    pair=a['_source']+':'+b['_source']
    sparse=any(r['_source']=='lastfm' and not r['_tracks'] for r in (a,b))
    for threshold in [.3,.5,.7,.95]:
        if score>=threshold:counts[(pair,'sparse' if sparse else 'rich',threshold)]+=1
    if .3<=score<.95:
        strata[(pair,'sparse' if sparse else 'rich')].append((score,a,b))
print('Score counts:',dict(counts))
rng=np.random.default_rng(2026)
for stratum,rows in strata.items():
    print('\nSTRATUM',stratum,'pairs',len(rows))
    for i in rng.choice(len(rows),min(len(rows),12),replace=False):
        score,a,b=rows[i]
        print('SCORE',round(score,4))
        for r in (a,b):
            print(r['id'],' | '.join(r[k] for k in ['name','artist','release-date','release-country','duration']),f"tracks={len(r['_tracks'])}",repr(r['_tracks_raw'][:4]))
