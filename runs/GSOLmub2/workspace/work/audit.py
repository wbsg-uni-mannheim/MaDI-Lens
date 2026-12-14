#!/usr/bin/env python3
"""Label-free integration invariants, provenance and schema checks."""
import csv
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import ROOT, OUT, WORK, ATTRS, SOURCES, MAP, save_json, key


def read(path):
    return list(csv.DictReader(Path(path).open(newline='')))


def main():
    problems = []
    genres = {r['Genre Name'] for r in read(ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv')}
    normalized = {}
    for s in SOURCES:
        source = read(ROOT / 'task/input/data' / (s + '.csv'))
        native = next(c for c, t in MAP[s].items() if t == 'id')
        rows = read(OUT / 'normalization' / (s + '.csv'))
        if Counter(r[native] for r in source) != Counter(r['record_id'] for r in rows):
            problems.append(s + ': normalization coverage')
        for r in rows:
            normalized[r['record_id']] = r
            if r['id'] != r['record_id']:
                problems.append('normalized ID changed')
    for mapping in read(OUT / 'sm_mapping.csv'):
        if mapping['source_column'] not in MAP[mapping['source_dataset']] or mapping['target_column'] not in ATTRS:
            problems.append('schema mapping invalid')
    membership = read(OUT / 'membership.csv')
    fused = read(OUT / 'fused.csv')
    if Counter(r['record_id'] for r in membership) != Counter({i: 1 for i in normalized}):
        problems.append('membership source-record coverage')
    fm = {r['_id']: r for r in fused}
    groups = defaultdict(list)
    ridcluster = {}
    for r in membership:
        groups[r['cluster_id']].append(r['record_id'])
        ridcluster[r['record_id']] = r['cluster_id']
    if set(groups) != set(fm) or len(fm) != len(fused):
        problems.append('fused/membership ID mismatch or repeated entity ID')
    source_by_id = {r['record_id']: r['source'] for r in membership}
    for cid, ids in groups.items():
        sources = [source_by_id[i] for i in ids]
        if len(sources) != len(set(sources)):
            problems.append('cluster has multiple records from one source')
        if len(ids) > 3:
            problems.append('cluster larger than source count')
    invalid = Counter()
    for r in list(normalized.values()) + fused:
        if r['duration'] and (not r['duration'].isdigit() or not 1 <= int(r['duration']) <= 86400):
            invalid['duration'] += 1
        if r['release-date']:
            try:
                d = date.fromisoformat(r['release-date'])
                assert len(r['release-date']) == 10
                assert date(1900, 1, 1) <= d <= date(2016, 12, 31)
            except (ValueError, AssertionError):
                invalid['release-date'] += 1
        if r['genre'] and r['genre'] not in genres:
            invalid['genre'] += 1
        if not r['id'] or not r['name']:
            invalid['required_attribute'] += 1
        if r['tracks']:
            try:
                tracks = json.loads(r['tracks'])
                assert isinstance(tracks, list) and 1 <= len(tracks) <= 500
                assert all(isinstance(t, str) and 1 <= len(t) <= 500 for t in tracks)
            except (ValueError, AssertionError):
                invalid['tracks'] += 1
    if invalid:
        problems.append('schema invalid: ' + str(invalid))
    candidates = set()
    for r in csv.DictReader((OUT / 'blocking/candidates.csv').open()):
        p = tuple(sorted((r['id1'], r['id2'])))
        if p in candidates:
            problems.append('duplicate candidate')
        candidates.add(p)
        if p[0] not in normalized or p[1] not in normalized:
            problems.append('candidate with unknown ID')
    scored = set()
    positive = set()
    for r in csv.DictReader((OUT / 'matching/scored_pairs.csv').open()):
        p = tuple(sorted((r['id1'], r['id2'])))
        scored.add(p)
        if not 0 <= float(r['score']) <= 1 or r['decision'] not in ['0', '1']:
            problems.append('invalid score or decision')
        if r['decision'] == '1':
            positive.add(p)
    if scored != candidates:
        problems.append('scored candidate set mismatch')
    correspondences = read(OUT / 'correspondences.csv')
    for r in correspondences:
        p = tuple(sorted((r['id1'], r['id2'])))
        if p not in positive:
            problems.append('correspondence absent from positive scores')
        if ridcluster[p[0]] != ridcluster[p[1]]:
            problems.append('correspondence crosses entity clusters')
    # Per-cell literal source support is checked in addition to provenance links.
    unsupported = Counter()
    for r in fused:
        for a in ATTRS:
            if not r[a]:
                continue
            values = [normalized[i][a] for i in groups[r['_id']] if normalized[i][a]]
            if a == 'label':
                supported = set(r[a].split('|')) <= {v for value in values for v in value.split('|')}
            else:
                supported = r[a] in values
            if not supported:
                unsupported[a] += 1
    if unsupported:
        problems.append('fused values absent from members: ' + str(unsupported))
    provenance = read(OUT / 'fusion/provenance.csv')
    for r in provenance:
        if not set(r['record_ids'].split('|')) <= set(groups[r['_id']]):
            problems.append('provenance points outside cluster')
    # Select a reproducible diagnostic sample of actual multi-source groups.
    multis = sorted(cid for cid, ids in groups.items() if len(ids) >= 2)
    sample = multis[::max(1, len(multis) // 24)][:24]
    save_json(WORK / 'sample_cluster_audit.json', [{'fused': fm[cid], 'members': [normalized[i] for i in groups[cid]]} for cid in sample])
    panel = {'problems': problems, 'normalized_records': len(normalized), 'membership_records': len(membership), 'fused_entities': len(fused),
             'candidates': len(candidates), 'scored_pairs': len(scored), 'precluster_positives': len(positive), 'accepted_edges': len(correspondences),
             'invalid_values': dict(invalid), 'unsupported_fused_values': dict(unsupported), 'cluster_sizes': dict(Counter(map(len, groups.values()))),
             'fused_attribute_nonempty_rates': {a: sum(bool(r[a]) for r in fused) / len(fused) for a in ATTRS},
             'provenance_values': len(provenance), 'sample_multisource_clusters_checked': len(sample)}
    save_json(WORK / 'audit_results.json', panel)
    print(json.dumps(panel, indent=2))
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
