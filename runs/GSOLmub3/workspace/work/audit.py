#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p


def main():
    records=p.prepare(p.load_records())
    allrows={r['id']:r for rows in records.values() for r in rows}
    schema=p.json.loads((p.ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
    invalid=[]
    normalization={}
    for s,rows in records.items():
        normalization[s]={a:sum(bool(r[a]) for r in rows) for a in p.ATTRS}
        for r in rows:
            for attr,spec in schema.items():
                value=r[attr]
                if not value:continue
                if spec['type']=='string':
                    if len(value)>spec.get('maxLength',float('inf')):invalid.append((r['id'],attr,'length',len(value)))
                elif spec['type']=='integer':
                    if not str(value).isdigit() or not spec['minimum']<=int(value)<=spec['maximum']:invalid.append((r['id'],attr,'integer',value))
                elif spec['type']=='array':
                    vs=p.json.loads(value)
                    if not spec['minItems']<=len(vs)<=spec['maxItems']:invalid.append((r['id'],attr,'items',len(vs)))
            if r['release-date'] and not '1900-01-01'<=r['release-date']<='2016-12-31':invalid.append((r['id'],'release-date','range',r['release-date']))
    result={'normalization_nonempty':normalization,'invalid_normalized_cells':invalid,'native_ids_unique':len(allrows)==sum(map(len,records.values()))}
    if (p.OUT/'membership.csv').exists():
        membership=p.read_csv(p.OUT/'membership.csv')
        fused=p.read_csv(p.OUT/'fused.csv')
        result['all_records_represented']=set(r['record_id'] for r in membership)==set(allrows)
        result['each_record_exactly_once']=len(membership)==len(allrows)
        result['cluster_ids_exactly_aligned']=set(r['cluster_id'] for r in membership)==set(r['_id'] for r in fused)
        groups=p.collections.defaultdict(set)
        for r in membership:groups[r['cluster_id']].add(r['record_id'])
        provenance=p.read_csv(p.OUT/'fusion/provenance.csv')
        result['provenance_resolves_to_actual_members']=all(set(r['record_ids'].split('|'))<=groups[r['_id']] for r in provenance)
        result['all_nonempty_cells_have_provenance']=sum(bool(r[a]) for r in fused for a in p.ATTRS)==len(provenance)
        unsupported=[]
        issue_conflicts=p.collections.Counter()
        for row in fused:
            members=[allrows[rid] for rid in groups[row['_id']]]
            for attr in p.ATTRS:
                value=row[attr]
                if not value:continue
                if attr=='label':
                    valid=set(value.split('|'))<=set(v for r in members for v in r[attr].split('|') if v)
                elif attr=='tracks':
                    valid={t.casefold() for t in p.json.loads(value)}<={t.casefold() for r in members for t in r['_tracks_raw']}
                else:
                    valid=value in {r[attr] for r in members}
                if not valid:unsupported.append([row['_id'],attr,value])
            for a,b in p.itertools.combinations(members,2):
                if a['_source']==b['_source']:continue
                if a['_year'] and b['_year'] and abs(a['_year']-b['_year'])>1:issue_conflicts['year_difference_over_1']+=1
                if a['_markets'] and b['_markets'] and not a['_markets']&b['_markets']:issue_conflicts['disjoint_release_markets']+=1
        result['unsupported_fused_values']=unsupported
        result['issue_conflict_panel']=dict(issue_conflicts)
    p.write_json(p.WORK/'audit.json',result)
    print(p.json.dumps(result,indent=2))


if __name__=='__main__':main()
