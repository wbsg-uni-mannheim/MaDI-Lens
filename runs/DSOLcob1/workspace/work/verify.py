"""Source-only invariants, not a correctness evaluator."""
import csv,json,datetime,collections,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'submission'
def read(path):
 with path.open() as f:return list(csv.DictReader(f))
country={r['Country Name'] for r in read(ROOT/'task/input/schemamatching/CLDR_Country_Taxonomy.csv')}
industry={r['Industry Name'] for r in read(ROOT/'task/input/schemamatching/GICS_Industry_Taxonomy.csv')}
schema=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
allids=set();normalized={}
for source,col in [('dbpedia','entity_uri'),('forbes','forbes_url'),('fullcontact','Attribute_1')]:
 native={r[col] for r in read(ROOT/f'task/input/data/{source}.csv')}
 rows=read(OUT/f'normalization/{source}.csv')
 assert len(rows)==len(native)
 assert {r['record_id'] for r in rows}==native
 allids|=native
 normalized.update({r['record_id']:r for r in rows})
 for r in rows:
  assert r['id']==r['record_id']
  assert not r['country'] or r['country'] in country
  assert not r['industry'] or r['industry'] in industry
  if r['founded']:assert datetime.date.fromisoformat(r['founded'])<=datetime.date(2016,12,31)
  for a in ['assets','revenue']:
   if r[a]:assert r[a].isdigit() and int(r[a])<=schema[a]['maximum']
  if r['keypeople']:assert isinstance(json.loads(r['keypeople']),list)
membership=read(OUT/'membership.csv');member={r['record_id']:r['cluster_id'] for r in membership}
assert len(membership)==len(allids) and set(member)==allids
fused=read(OUT/'fused.csv');fused_by_id={r['_id']:r for r in fused}
assert len(fused)==len(fused_by_id) and set(member.values())==set(fused_by_id)
for r in fused:
 assert member[r['id']]==r['_id']
 assert not r['country'] or r['country'] in country
 assert not r['industry'] or r['industry'] in industry
candidates={tuple(sorted((r['id1'],r['id2']))) for r in read(OUT/'blocking/candidates.csv')}
accepted={tuple(sorted((r['id1'],r['id2']))) for r in read(OUT/'correspondences.csv')}
positive={tuple(sorted((r['id1'],r['id2']))) for r in read(OUT/'matching/scored_pairs.csv') if r['decision']=='1'}
assert accepted<=positive<=candidates
for a,b in accepted:assert member[a]==member[b]
reviewed=read(ROOT/'work/pair_judgments.csv')
missing_positive=[]
for r in reviewed:
 a,b=r['id1'],r['id2'];pair=tuple(sorted((a,b)))
 if r['decision']=='0':assert member[a]!=member[b],('Cannot-link violated',a,b)
 else:
  assert pair in candidates
  if pair not in accepted:missing_positive.append(pair)
for r in read(OUT/'fusion/provenance.csv'):
 assert r['attribute'] in fused_by_id[r['_id']]
 assert all(member[x]==r['_id'] for x in r['record_ids'].split('|'))
assert not list(OUT.rglob('*.tmp'))
print(json.dumps({'source_records':len(allids),'entities':len(fused),'candidates':len(candidates),'accepted_edges':len(accepted),'reviewed_positive_edges_rejected':missing_positive,'invariants':'passed'},indent=2))
