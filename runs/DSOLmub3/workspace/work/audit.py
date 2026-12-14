#!/usr/bin/env python3
"""Additional source-only invariants and target-schema checks."""
import ast
import collections
import csv
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'submission'
schema = json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties']

def rows(path):
    with path.open(newline='', encoding='utf-8') as f:
        yield from csv.DictReader(f)

native, normalized = {}, {}
source_columns = {
    'discogs': ('rec_uid', 'tracks_track-name'),
    'musicbrainz': ('Attribute_1', 'Attribute_9'),
    'lastfm': ('item_code', 'tracks_track-name'),
}
for source, (idcol, trackcol) in source_columns.items():
    original = list(rows(ROOT / f'task/input/data/{source}.csv'))
    norm = list(rows(OUT / f'normalization/{source}.csv'))
    assert len(original) == len(norm)
    assert {r[idcol] for r in original} == {r['record_id'] for r in norm}
    originals = {r[idcol]: r for r in original}
    for r in norm:
        rid = r['record_id']
        assert rid not in native
        native[rid] = source
        normalized[rid] = r
        expected = sum(bool(t.strip()) for t in ast.literal_eval(originals[rid][trackcol]))
        actual = len(json.loads(r['tracks'])) if r['tracks'] else 0
        assert actual == expected, (rid, actual, expected)

membership = list(rows(OUT / 'membership.csv'))
assert len(membership) == len(native)
assert {r['record_id'] for r in membership} == set(native)
member_cluster = {}
clusters = collections.defaultdict(list)
for r in membership:
    assert r['source'] == native[r['record_id']]
    member_cluster[r['record_id']] = r['cluster_id']
    clusters[r['cluster_id']].append(r['record_id'])
for cluster in clusters.values():
    sources = collections.Counter(native[rid] for rid in cluster)
    assert sources['discogs'] <= 1 and sources['musicbrainz'] <= 1

fused = {r['_id']: r for r in rows(OUT / 'fused.csv')}
assert set(fused) == set(clusters)
valid_genres = {r['Genre Name'] for r in rows(ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv')}
for collection in [normalized, fused]:
    for rid, r in collection.items():
        assert r['id'] and r['name']
        for a, spec in schema.items():
            value = r[a]
            if not value:
                continue
            if spec['type'] == 'string':
                assert len(value) >= spec.get('minLength', 0), (rid, a)
                assert len(value) <= spec.get('maxLength', 100000), (rid, a)
            elif spec['type'] == 'integer':
                number = int(value)
                assert str(number) == value
                assert spec['minimum'] <= number <= spec['maximum']
            elif spec['type'] == 'array':
                items = json.loads(value)
                assert spec['minItems'] <= len(items) <= spec['maxItems']
                assert all(isinstance(t, str) and 1 <= len(t) <= spec['items']['maxLength'] for t in items)
        if r['release-date']:
            d = datetime.date.fromisoformat(r['release-date'])
            assert datetime.date(1900, 1, 1) <= d <= datetime.date(2016, 12, 31)
        assert not r['genre'] or r['genre'] in valid_genres

candidates = set()
for r in rows(OUT / 'blocking/candidates.csv'):
    pair = tuple(sorted([r['id1'], r['id2']]))
    assert pair not in candidates
    assert native[pair[0]] != native[pair[1]]
    candidates.add(pair)
scored = {}
for r in rows(OUT / 'matching/scored_pairs.csv'):
    pair = tuple(sorted([r['id1'], r['id2']]))
    assert pair not in scored
    assert 0 <= float(r['score']) <= 1 and r['decision'] in {'0', '1'}
    scored[pair] = (r['score'], r['decision'])
assert set(scored) == candidates
accepted = set()
for r in rows(OUT / 'correspondences.csv'):
    pair = tuple(sorted([r['id1'], r['id2']]))
    assert pair not in accepted
    accepted.add(pair)
    assert scored[pair] == (r['score'], '1')
    assert member_cluster[pair[0]] == member_cluster[pair[1]]

provenance = {}
for r in rows(OUT / 'fusion/provenance.csv'):
    cid, a = r['_id'], r['attribute']
    assert (cid, a) not in provenance
    provenance[(cid, a)] = r['record_ids']
    for rid in r['record_ids'].split('|'):
        assert member_cluster[rid] == cid
        assert normalized[rid][a] == fused[cid][a], (cid, a, rid)
for cid, r in fused.items():
    for a in schema:
        assert bool(r[a]) == ((cid, a) in provenance)
print(json.dumps({'source_records': len(native), 'candidate_pairs': len(candidates),
                  'scored_pairs': len(scored), 'accepted_edges': len(accepted),
                  'entities': len(fused), 'extra_invariants': 'passed'}, indent=2))
