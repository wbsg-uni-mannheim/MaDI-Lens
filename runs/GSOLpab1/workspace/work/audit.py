"""Label-free full-coverage, graph, provenance and scalar validity audits."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'work'))
import json,csv,re
from collections import Counter,defaultdict
import numpy as np
from pipeline import WORK,SUB,ATTRS
from retrieval import load

def main():
 rows,_=load();byid={r['id']:r for r in rows};n=len(rows)
 memberships=list(csv.DictReader((SUB/'membership.csv').open()))
 assert len(memberships)==n
 assert Counter(r['record_id'] for r in memberships)==Counter(byid.keys())
 m={r['record_id']:r['cluster_id'] for r in memberships};groups=defaultdict(list)
 for r in memberships:
  assert r['source']==byid[r['record_id']]['source']
  groups[r['cluster_id']].append(r['record_id'])
 for ids in groups.values():assert len({byid[i]['source'] for i in ids})==len(ids)
 fused={r['_id']:r for r in csv.DictReader((SUB/'fused.csv').open())}
 assert set(groups)==set(fused)
 ididx={r['id']:i for i,r in enumerate(rows)};pairs=np.load(WORK/'candidates.npy');keys=pairs[:,0].astype(np.int64)*n+pairs[:,1]
 edges=0
 for r in csv.DictReader((SUB/'correspondences.csv').open()):
  a,b=r['id1'],r['id2'];i,j=sorted((ididx[a],ididx[b]));key=i*n+j;k=np.searchsorted(keys,key)
  assert k<len(keys) and keys[k]==key
  assert m[a]==m[b] and byid[a]['source']!=byid[b]['source'];edges+=1
 provcells=0
 for r in csv.DictReader((SUB/'fusion/provenance.csv').open()):
  cid,a=r['_id'],r['attribute'];ids=r['record_ids'].split('|');value=fused[cid][a]
  assert ids and set(ids)<=set(groups[cid])
  if a=='authors':
   evidence={x for i in groups[cid] for x in json.loads(byid[i]['authors'] or '[]')}
   assert set(json.loads(value))<=evidence
  elif a=='id':assert set(value.split('|'))==set(groups[cid])
  else:assert any(byid[i][a]==value for i in ids)
  provcells+=1
 schema=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
 violations=Counter()
 for row in fused.values():
  for a in ATTRS:
   v=row[a]
   if not v:continue
   spec=schema[a]
   if spec['type']=='integer':
    assert re.fullmatch(r'\d+',v)
    if not spec.get('minimum',0)<=int(v)<=spec.get('maximum',float('inf')):violations[a+':range']+=1
   if spec['type']=='array':assert isinstance(json.loads(v),list)
   if 'enum' in spec:assert v in spec['enum']
   if 'pattern' in spec and not re.fullmatch(spec['pattern'],v):violations[a+':pattern']+=1
   if 'maxLength' in spec and len(v)>spec['maxLength']:violations[a+':maxLength']+=1
 stats={'records':n,'entities':len(fused),'accepted_edges':edges,'provenance_cells':provcells,'checks':'All source IDs covered exactly once; graph/source constraints, candidate containment and cell provenance passed','source_supported_schema_exceptions':dict(violations)}
 (WORK/'audit_results.json').write_text(json.dumps(stats,indent=2));print(json.dumps(stats,indent=2))
if __name__=='__main__':main()
