#!/usr/bin/env python3
"""Source-only diagnostic views; does not use independent labels."""
import argparse
import collections
import csv
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ['discogs', 'lastfm', 'musicbrainz']
records = []
for source in SOURCES:
    for r in csv.DictReader((ROOT / f'submission/normalization/{source}.csv').open()):
        r['source'] = source
        records.append(r)
F = np.load(ROOT / 'work/features.npz')
X, pairs, names = F['X'], F['pairs'], list(F['names'])
col = {n: X[:, k] for k, n in enumerate(names)}
M = np.load(ROOT / 'work/matching_state.npz')
scores, decisions = M['scores'], M['decisions']
accepted = set(M['accepted'])

def display(k, tracks=False):
    i, j = pairs[k]
    print(f'PAIR {k} score={scores[k]:.5f} decision={int(decisions[k])} accepted={k in accepted}')
    for p in [i, j]:
        r = records[p]
        print(' | '.join(r[n] for n in ['record_id', 'name', 'artist', 'release-date', 'release-country', 'duration']))
        if tracks:
            print(r['tracks'])
    print(' '.join(f'{n}={X[k,z]:.3f}' for z,n in enumerate(names) if n in {'title','artist','track_jaccard','track_fuzzy','track_count_ratio','duration_diff','year_diff','country'}))

p = argparse.ArgumentParser()
p.add_argument('mode', nargs='?', default='summary')
p.add_argument('--n', type=int, default=30)
p.add_argument('--seed', type=int, default=21)
p.add_argument('--ids', nargs='*')
p.add_argument('--tracks', action='store_true')
a = p.parse_args()
rng = np.random.default_rng(a.seed)
if a.mode == 'summary':
    print('Records', len(records), 'pairs', len(pairs), 'decisions', int(decisions.sum()), 'accepted', len(accepted))
    source_pairs = collections.defaultdict(list)
    for k, (i,j) in enumerate(pairs):
        source_pairs[(records[i]['source'], records[j]['source'])].append(k)
    for s, ks in source_pairs.items():
        v = np.array(ks)
        print(s,'pairs',len(v),'decisions',sum(decisions[v]),'accepted',sum(k in accepted for k in ks))
        for field in ['title','artist','track_jaccard','track_fuzzy','track_count_ratio','duration_ratio','year_diff','country']:
            print(field, np.quantile(col[field][v[decisions[v]]],[0,.1,.25,.5,.75,.9,1]))
elif a.mode == 'ids':
    for rid in a.ids:
        idx = [i for i,r in enumerate(records) if r['record_id'] == rid]
        candidates = [k for k,(i,j) in enumerate(pairs) if i in idx or j in idx]
        for k in sorted(candidates, key=lambda k:-scores[k])[:a.n]:
            display(k,a.tracks)
else:
    if a.mode == 'borderline':
        ks = np.flatnonzero((scores >= .4) & (scores < .9))
    elif a.mode == 'accepted':
        ks = np.array(sorted(accepted))
    elif a.mode == 'lowartist':
        ks = np.array([k for k in accepted if col['artist'][k]<.8])
    elif a.mode == 'lowtrack':
        ks = np.array([k for k in accepted if col['both_tracks'][k] and col['track_fuzzy'][k]<.7])
    elif a.mode == 'dateconflict':
        ks = np.array([k for k in accepted if col['year_diff'][k]>1 or col['country'][k]<0])
    elif a.mode == 'missed':
        used = set(int(p) for k in accepted for p in pairs[k])
        best = {}
        for k,(i,j) in enumerate(pairs):
            for p in [i,j]:
                if p not in used and records[p]['source']!='discogs':
                    if p not in best or scores[k]>scores[best[p]]:
                        best[p]=k
        ks=np.array([k for k in set(best.values()) if scores[k]>.2])
    else:
        raise ValueError(a.mode)
    print('Selected pool:',len(ks))
    for k in rng.choice(ks,size=min(a.n,len(ks)),replace=False):
        display(k,a.tracks)
