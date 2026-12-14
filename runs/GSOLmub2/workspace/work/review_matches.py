#!/usr/bin/env python3
"""Inspect saved matcher decisions; diagnostics are not benchmark accuracy."""
import csv
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import ROOT, WORK, OUT, FEATURES, normalize, save_json, np

records, _ = normalize()
ids = {r['id']: i for i, r in enumerate(records)}
pairs = np.load(WORK / 'candidate_indices.npy')
x = np.load(WORK / 'features.npz')['x']
scores = np.load(WORK / 'scores.npy')
threshold = json.loads((WORK / 'model_info.json').read_text())['threshold']
lookup = {(int(i), int(j)): n for n, (i, j) in enumerate(pairs)}
accepted = [lookup[tuple(sorted((ids[r['id1']], ids[r['id2']])))] for r in csv.DictReader((OUT / 'correspondences.csv').open())]
accepted = np.array(accepted)
col = {name: x[:, k] for k, name in enumerate(FEATURES)}

def example(n):
    i, j = pairs[n]
    a, b = records[i], records[j]
    return {'ids': [a['id'], b['id']], 'score': float(scores[n]),
            'titles': [a['name'], b['name']], 'artists': [a['artist'], b['artist']],
            'dates': [a['release-date'], b['release-date']],
            'countries': [a['release-country'], b['release-country']],
            'durations': [a['duration'], b['duration']],
            'tracks': [a['track_list'], b['track_list']],
            'evidence': {k: float(col[k][n]) for k in ['title_token_sort', 'artist_token_sort', 'artist_alignment', 'track_f1', 'track_base_f1', 'non_title_shared_tracks', 'informative_shared_tracks']}}

reviews = {}
for k in ['title_token_sort', 'artist_token_sort']:
    ranked = accepted[np.argsort(col[k][accepted], kind='stable')[:20]]
    reviews['lowest_' + k] = [example(n) for n in ranked]
reviews['lowest_score'] = [example(n) for n in accepted[np.argsort(scores[accepted], kind='stable')[:20]]]
rng = np.random.default_rng(271)
reviews['random_accepted'] = [example(n) for n in rng.choice(accepted, min(len(accepted), 30), replace=False)]
rejected = np.flatnonzero(scores < threshold)
plausible = rejected[(col['title_token_sort'][rejected] > .9) & (np.maximum(col['artist_token_sort'][rejected], col['artist_alignment'][rejected]) > .8)]
reviews['plausible_rejected'] = [example(n) for n in plausible[np.argsort(-scores[plausible], kind='stable')[:20]]]
groups = defaultdict(list)
for r in csv.DictReader((OUT / 'membership.csv').open()):
    groups[r['cluster_id']].append(ids[r['record_id']])
triangles = []
for cid, members in groups.items():
    if len(members) != 3:
        continue
    links = [lookup.get(tuple(sorted(p))) for p in itertools.combinations(members, 2)]
    minimum = min((scores[n] if n is not None else 0.) for n in links)
    if minimum < threshold:
        triangles.append((minimum, cid, links))
triangles.sort()
reviews['weak_triangles'] = [{'cluster': cid, 'minimum_score': float(s), 'pairs': [example(n) if n is not None else None for n in ns]} for s, cid, ns in triangles[:20]]
summary = {'accepted_edges': len(accepted), 'threshold': threshold,
           'accepted_score_percentiles': np.percentile(scores[accepted], [0, 1, 10, 25, 50, 75, 99, 100]).tolist(),
           'accepted_low_title_and_low_track': int(((col['title_token_sort'][accepted] < .5) & (col['track_f1'][accepted] < .5)).sum()),
           'accepted_low_artist_and_no_independent_tracks': int(((col['artist_token_sort'][accepted] < .5) & (col['non_title_shared_tracks'][accepted] == 0)).sum()),
           'three_member_clusters': sum(len(v) == 3 for v in groups.values()),
           'three_member_clusters_with_subthreshold_pair': len(triangles)}
save_json(WORK / 'match_review.json', reviews)
save_json(WORK / 'match_review_summary.json', summary)
print(json.dumps(summary, indent=2))
for kind in ['lowest_title_token_sort', 'lowest_artist_token_sort', 'lowest_score', 'plausible_rejected']:
    print('\n' + kind)
    for row in reviews[kind][:12]:
        print(row['ids'], round(row['score'], 5), row['titles'], row['artists'], row['evidence'])
