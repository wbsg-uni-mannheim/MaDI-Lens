#!/usr/bin/env python3
"""Validate the emitted records, graph, categories and per-cell provenance."""
import collections
import csv
import datetime
import json
from pathlib import Path
import re
import sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'work'))
import pipeline as p

def read(path):
    return list(csv.DictReader(path.open()))

norm={s:read(p.SUB/'normalization'/f'{s}.csv') for s in p.SOURCES}
records={r['record_id']:(s,r) for s,rs in norm.items() for r in rs}
raw=p.load_sources()
errors=[]
for source,rs in norm.items():
    col=next(c for c,a in p.MAPPING[source].items() if a=='id')
    expected=[r[col] for r in raw[source]]
    if [r['record_id'] for r in rs]!=expected: errors.append(f'{source}: normalization id/row coverage')
members=read(p.SUB/'membership.csv')
fused=read(p.SUB/'fused.csv')
fm={r['_id']:r for r in fused}
mg=collections.defaultdict(list)
for r in members:
    mg[r['cluster_id']].append(r['record_id'])
if collections.Counter(r['record_id'] for r in members)!=collections.Counter(records.keys()): errors.append('membership coverage or duplicates')
if set(mg)!=set(fm): errors.append('membership/fused entity ids do not join')
countries={r['Country Name'] for r in read(p.TAX/'CLDR_Country_Taxonomy.csv')}
industries={r['Industry Name'] for r in read(p.TAX/'GICS_Industry_Taxonomy.csv')}
for dataset,rs in list(norm.items())+[('fused',fused)]:
    for r in rs:
        for attr,tax in [('country',countries),('industry',industries)]:
            if r[attr] and r[attr] not in tax: errors.append(f'{dataset}: invalid {attr} {r[attr]}')
        for attr in ['assets','revenue']:
            if r[attr] and not re.fullmatch(r'\d+',r[attr]): errors.append(f'{dataset}: noninteger {attr}')
        if r['founded']:
            try: datetime.date.fromisoformat(r['founded'])
            except ValueError: errors.append(f'{dataset}: invalid date')
        if r['keypeople']:
            people=json.loads(r['keypeople'])
            if not isinstance(people,list) or not all(isinstance(x,str) and x for x in people): errors.append(f'{dataset}: invalid founder array')
provenance=read(p.SUB/'fusion/provenance.csv')
for r in provenance:
    if r['_id'] not in fm: errors.append('provenance unknown entity'); continue
    chosen=fm[r['_id']][r['attribute']]
    for rid in r['record_ids'].split('|'):
        if rid not in mg[r['_id']]: errors.append('provenance value from nonmember')
        elif not records[rid][1][r['attribute']]: errors.append('provenance contributor missing value')
    if not any(records[rid][1][r['attribute']]==chosen for rid in r['record_ids'].split('|')): errors.append('fused value not found in normalized provenance')
candidates={(r['id1'],r['id2']) for r in read(p.SUB/'blocking/candidates.csv')}
scored=read(p.SUB/'matching/scored_pairs.csv')
score_map={(r['id1'],r['id2']):r for r in scored}
if set(score_map)!=candidates or len(scored)!=len(candidates): errors.append('candidates/scored pairs differ or duplicate')
correspondences=read(p.SUB/'correspondences.csv')
assignment={r['record_id']:r['cluster_id'] for r in members}
edge_counts=collections.Counter()
for edge in correspondences:
    a,b=edge['id1'],edge['id2']
    if (a,b) not in candidates: errors.append('correspondence missing from candidates')
    if score_map[(a,b)]['decision']!='1': errors.append('correspondence has negative pairwise decision')
    if records[a][0]==records[b][0]: errors.append('same-source correspondence')
    if assignment[a]!=assignment[b]: errors.append('accepted edge crosses clusters')
    edge_counts[':'.join(sorted([records[a][0],records[b][0]]))]+=1
stats={'source_sizes':{s:len(rs) for s,rs in norm.items()},'membership_rows':len(members),'entities':len(fused),'candidates':len(candidates),'scored_pairs':len(scored),'pairwise_accepted':sum(r['decision']=='1' for r in scored),'accepted_edges':len(correspondences),'edges_by_source_pair':dict(edge_counts),'cluster_sizes':dict(collections.Counter(map(len,mg.values()))),'singletons':sum(len(v)==1 for v in mg.values()),'source_combinations':dict(collections.Counter('+'.join(sorted({records[rid][0] for rid in ids})) for ids in mg.values())),'within_source_multiplicity':sum(len({records[rid][0] for rid in ids})<len(ids) for ids in mg.values()),'provenance_cells':len(provenance),'errors':errors[:50]}
p.write_json(p.WORK/'diagnostics.json',stats)
print(json.dumps(stats,indent=2))
if errors: raise SystemExit(1)
