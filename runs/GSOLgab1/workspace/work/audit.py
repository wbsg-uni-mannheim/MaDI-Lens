import csv,json,re
from pathlib import Path
from collections import defaultdict,Counter
ROOT=Path(__file__).resolve().parents[1]
def read(p):return list(csv.DictReader((ROOT/p).open()))
def main():
 schema=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
 norm={}; sources={}
 for source,idcol in [('dbpedia','wiki_ref'),('metacritic','mc_id'),('sales','rec_id')]:
  raw=read(f'task/input/data/{source}.csv');rows=read(f'submission/normalization/{source}.csv')
  assert len(raw)==len(rows)
  assert {r[idcol] for r in raw}=={r['record_id'] for r in rows}
  for r in rows:norm[r['record_id']]=r;sources[r['record_id']]=source
 members=read('submission/membership.csv');fused=read('submission/fused.csv');group=defaultdict(list)
 assert len(members)==len(norm)==len({r['record_id'] for r in members})
 assignment={r['record_id']:r['cluster_id'] for r in members}
 for r in members:
  assert sources[r['record_id']]==r['source'];group[r['cluster_id']].append(r['record_id'])
 assert set(group)=={r['_id'] for r in fused}
 parents={r[c]:r['Genre Name'] for r in read('task/input/schemamatching/Video_Game_Genres_Taxonomy.csv') for c in ['Genre Name','Subgenre Name','Sub-Subgenre Name']}
 for r in fused:
  ids=group[r['_id']]
  assert len({norm[i]['platform'] for i in ids if norm[i]['platform']})<=1
  for a,spec in schema.items():
   value=r[a]
   if not value:continue
   if spec['type']=='integer': assert re.fullmatch(r'\d+',value),(a,value)
   if spec['type'] in ['number','integer']:assert spec.get('minimum',float('-inf'))<=float(value)<=spec.get('maximum',float('inf'))
   if a=='releaseYear': assert re.fullmatch(r'\d{4}-\d{2}-\d{2}',value)
   if a=='ESRB':assert value in {'E','E10+','T','M','AO','RP','RP-LM17'}
   if 'maxLength' in spec:assert len(value)<=spec['maxLength']
   if a=='genres':
    vals=set(json.loads(value));assert len(vals)<=10
    supported={g for i in ids for g in (json.loads(norm[i]['genres']) if norm[i]['genres'] else [])}
    supported|={parents[g] for g in list(supported) if g in parents}
    assert vals<=supported
   elif a!='id':assert value in {norm[i][a] for i in ids},(r['_id'],a,value)
 provenance=read('submission/fusion/provenance.csv')
 for p in provenance:
  assert set(p['record_ids'].split('|'))<=set(group[p['_id']])
 candidates={tuple(sorted((r['id1'],r['id2']))) for r in read('submission/blocking/candidates.csv')}
 decision={tuple(sorted((r['id1'],r['id2']))):r['decision'] for r in read('submission/matching/scored_pairs.csv')}
 assert candidates==set(decision)
 corr=read('submission/correspondences.csv')
 for r in corr:
  pair=tuple(sorted((r['id1'],r['id2'])))
  assert pair in candidates and decision[pair]=='1'
  assert sources[r['id1']]!=sources[r['id2']]
  assert assignment[r['id1']]==assignment[r['id2']]
 out={'native_record_coverage':len(norm),'fused_entities':len(fused),'membership_complete_unique':True,'candidate_pairs':len(candidates),'scored_pairs_cover_candidates':True,'accepted_edges':len(corr),'all_edges_within_final_clusters':True,'all_platforms_coherent':True,'all_scalar_fused_values_member_supported':True,'provenance_rows':len(provenance),'provenance_member_resolution':True,'populated_value_schema_checks':'passed; missing values retained rather than fabricated','max_cluster_size':max(map(len,group.values()))}
 (ROOT/'work/audit.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
if __name__=='__main__':main()
