#!/usr/bin/env python3
"""Exhaustive local contract/invariant checks; no correctness labels."""
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sub = root/'submission'
properties = json.loads((root/'task/input/schemamatching/target_schema.json').read_text())['properties']
ids = {}
normalized = {}
for source, idcol in [('dbpedia', 'wiki_ref'), ('metacritic', 'mc_id'), ('sales', 'rec_id')]:
    native = list(csv.DictReader((root/f'task/input/data/{source}.csv').open()))
    ids[source] = {r[idcol] for r in native}
    rows = list(csv.DictReader((sub/f'normalization/{source}.csv').open()))
    assert len(rows) == len(native)
    assert {r['record_id'] for r in rows} == ids[source]
    assert set(rows[0]) == {'record_id'} | set(properties)
    normalized.update({r['record_id']: r for r in rows})
source_of = {rid: s for s, values in ids.items() for rid in values}
assert len(source_of) == sum(map(len, ids.values()))


def check_values(row):
    for attr, spec in properties.items():
        value = row[attr]
        if not value:
            continue
        if spec['type'] == 'array':
            labels = value.split('|')
            assert len(labels) == len(set(labels))
            assert len(labels) <= spec['maxItems']
            assert all(0 < len(v) <= spec['items']['maxLength'] for v in labels)
        elif spec['type'] == 'integer':
            assert re.fullmatch(r'\d+', value)
            assert spec['minimum'] <= int(value) <= spec['maximum']
        elif spec['type'] == 'number':
            assert spec['minimum'] <= float(value) <= spec['maximum']
        elif spec['type'] == 'string':
            if 'maxLength' in spec:
                assert len(value) <= spec['maxLength']
            if spec.get('format') == 'date':
                date.fromisoformat(value)
                assert '1960-01-01' <= value <= '2024-12-31'
    assert row['ESRB'] in {'', 'E', 'E10+', 'T', 'M', 'AO', 'RP', 'RP-LM17'}


for row in normalized.values():
    check_values(row)
members = list(csv.DictReader((sub/'membership.csv').open()))
assert len(members) == len(source_of)
assert Counter(r['record_id'] for r in members) == Counter(source_of.keys())
assert all(source_of[r['record_id']] == r['source'] for r in members)
cluster = {r['record_id']: r['cluster_id'] for r in members}
platforms = defaultdict(set)
for r in members:
    p = normalized[r['record_id']]['platform']
    if p:
        platforms[r['cluster_id']].add(p)
assert all(len(v) == 1 for v in platforms.values())
fused = list(csv.DictReader((sub/'fused.csv').open()))
assert len({r['_id'] for r in fused}) == len(fused)
assert {r['_id'] for r in fused} == set(cluster.values())
assert len({r['id'] for r in fused}) == len(fused)
for row in fused:
    check_values(row)
    assert row['id'] in source_of and cluster[row['id']] == row['_id']
    assert not platforms[row['_id']] or row['platform'] in platforms[row['_id']]


def pair(r):
    a, b = r['id1'], r['id2']
    assert a in source_of and b in source_of
    assert source_of[a] != source_of[b]
    return tuple(sorted([a, b]))


candidates = set()
for r in csv.DictReader((sub/'blocking/candidates.csv').open()):
    p = pair(r)
    assert p not in candidates
    candidates.add(p)
positive = set()
scored = set()
for r in csv.DictReader((sub/'matching/scored_pairs.csv').open()):
    p = pair(r)
    assert p not in scored and p in candidates
    scored.add(p)
    assert 0 <= float(r['score']) <= 1
    assert r['decision'] in {'0', '1'}
    if r['decision'] == '1':
        positive.add(p)
assert scored == candidates
accepted = set()
for r in csv.DictReader((sub/'correspondences.csv').open()):
    p = pair(r)
    assert p not in accepted and p in positive
    assert cluster[r['id1']] == cluster[r['id2']]
    assert 0 <= float(r['score']) <= 1
    accepted.add(p)
assert not list(sub.rglob('*.tmp'))
result = {'all_invariants_passed': True, 'records': len(members), 'entities': len(fused), 'candidates': len(candidates), 'scored': len(scored), 'pre_refinement_positive_pairs': len(positive), 'accepted': len(accepted), 'platform_conflicts': 0}
p = root/'work/validation_results.json'
p.with_suffix('.json.tmp').write_text(json.dumps(result, indent=2))
p.with_suffix('.json.tmp').replace(p)
print(json.dumps(result, indent=2))
