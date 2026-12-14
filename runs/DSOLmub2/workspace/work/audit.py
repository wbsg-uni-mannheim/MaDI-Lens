#!/usr/bin/env python3
"""Inspect input-only pair evidence; no independent reference labels."""
import argparse
import collections
import csv
import importlib.util
import json
from pathlib import Path
import random
import sys
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('pipeline', ROOT / 'work/pipeline.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def load_records():
    records = []
    for source in p.MAPPING:
        for row in csv.DictReader((ROOT / f'submission/normalization/{source}.csv').open()):
            records.append({'rid': row.pop('record_id'), 'source': source, 'v': row})
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bin', type=float, nargs=2, default=[0, 1])
    parser.add_argument('--n', type=int, default=30)
    parser.add_argument('--source', choices=['all', 'dm', 'dl', 'ml'], default='all')
    parser.add_argument('--missing-tracks', action='store_true')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--best-only', action='store_true')
    args = parser.parse_args()
    recs = load_records()
    data = np.load(ROOT / 'work/features.npz')
    pairs, x = data['pairs'], data['features']
    scores = p.heuristic_scores(x)
    z = {f: x[:, i] for i, f in enumerate(p.FEATURES)}
    mask = (scores >= args.bin[0]) & (scores < args.bin[1])
    if args.source != 'all':
        mask &= z['source_pair'] == {'dm': 0, 'dl': 1, 'ml': 2}[args.source]
    if args.missing_tracks:
        mask &= z['track_both'] == 0
    if args.best_only:
        best = {}
        for i, (a, b) in enumerate(pairs):
            for rid, src in [(a, recs[b]['source']), (b, recs[a]['source'])]:
                if (rid, src) not in best or scores[i] > scores[best[rid, src]]:
                    best[rid, src] = i
        bm = np.zeros(len(pairs), dtype=bool)
        bm[list(best.values())] = True
        mask &= bm
    inds = np.flatnonzero(mask).tolist()
    print('Eligible', len(inds))
    random.Random(args.seed).shuffle(inds)
    for i in inds[:args.n]:
        a, b = pairs[i]
        print('\nPAIR', i, recs[a]['rid'], recs[b]['rid'], 'SCORE', round(float(scores[i]), 4))
        for j in [a, b]:
            v = recs[j]['v']
            print(recs[j]['source'], '|', v['name'], '|', v['artist'], '|', v['release-date'], '|', v['release-country'], '|', v['duration'])
            tracks = json.loads(v['tracks'] or '[]')
            print('TRACKS',len(tracks),tracks[:25])
        print('FEATURES', {f: round(float(z[f][i]), 3) for f in p.FEATURES if f not in ['title_length', 'artist_length', 'source_pair']})
    print('\nSCORE DISTRIBUTION')
    for sp in [0, 1, 2]:
        smask = z['source_pair'] == sp
        print(sp, np.histogram(scores[smask], bins=[0, .1, .3, .5, .7, .8, .9, .95, .99, 1])[0].tolist())


if __name__ == '__main__':
    main()
