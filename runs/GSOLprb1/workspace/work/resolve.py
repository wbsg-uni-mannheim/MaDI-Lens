import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from normalize import *
import numpy as np
NUMERIC=['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']
def compatible(r,s):
 for k in ['product_type','vram_gb','chipset_name']:
  if r[k] and s[k] and key(r[k])!=key(s[k]):return False
 if r['storage_gb'] and s['storage_gb']:
  a,b=float(r['storage_gb']),float(s['storage_gb'])
  if abs(a-b)>.02*max(a,b):return False
 if r['brand'] and s['brand'] and r['brand']!=s['brand'] and {r['brand'],s['brand']}!={'HP','HPE'}:return False
 a,b=r['form_factor'],s['form_factor']
 physical={'2.5-inch','3.5-inch','M.2','M.2 2280','mSATA','AIC'}
 if a in physical and b in physical and a!=b and {a,b}!={'M.2','M.2 2280'}:return False
 return True

def resolve(rows,pairs,scores,threshold):
 decisions=scores>=threshold
 write_csv(ROOT/'submission/matching/scored_pairs.csv',['id1','id2','score','decision'],[dict(id1=rows[a]['id'],id2=rows[b]['id'],score='%.7f'%v,decision=int(d)) for (a,b),v,d in zip(pairs,scores,decisions)])
 parent=list(range(len(rows)));members={i:[i] for i in range(len(rows))}
 def find(a):
  while a!=parent[a]:parent[a]=parent[parent[a]];a=parent[a]
  return a
 accepted=[];rejected=[]
 for ix in sorted(np.flatnonzero(decisions),key=lambda i:(-scores[i],tuple(pairs[i]))):
  a,b=map(int,pairs[ix]);ra,rb=find(a),find(b)
  if ra!=rb:
   # These source samples have near-identical per-category inventories; resolve alternative offers one per source.
   duplicate_sources=bool({rows[x]['source'] for x in members[ra]} & {rows[y]['source'] for y in members[rb]})
   if duplicate_sources or any(not compatible(rows[x],rows[y]) for x in members[ra] for y in members[rb]):
    rejected.append((a,b,float(scores[ix])));continue
   parent[rb]=ra;members[ra]+=members.pop(rb)
  accepted.append(dict(id1=rows[a]['id'],id2=rows[b]['id'],score='%.7f'%scores[ix]))
 write_csv(ROOT/'submission/correspondences.csv',['id1','id2','score'],accepted)
 membership=[];fused=[];prov=[];conflicts=collections.Counter();nonempty=collections.Counter()
 for inds in sorted(members.values(),key=lambda inds:min(rows[i]['id'] for i in inds)):
  rs=[rows[i] for i in sorted(inds,key=lambda i:rows[i]['id'])];cid='product_'+min(r['id'] for r in rs)
  membership.extend(dict(record_id=r['id'],source=r['source'],cluster_id=cid) for r in rs)
  result={'_id':cid}
  anchor=next((r for r in rs if r['url']),rs[0])
  for k in ATTRS:
   vs=[r[k] for r in rs if r[k]]
   if not vs:result[k]='';continue
   nonempty[k]+=1
   buckets=collections.defaultdict(list)
   for r in rs:
    if not r[k]:continue
    v=r[k]
    if k in NUMERIC:
     # Numeric votes are tolerance buckets; retain a member's value rather than average.
     same=next((q for q in buckets if abs(float(q)-float(v))<=.02*max(abs(float(q)),abs(float(v)),.001)),v)
    elif k in ['title','description','url']:same=v
    else:same=key(v)
    buckets[same].append(r)
   if len(buckets)>1:conflicts[k]+=1
   if k in ['title','description']:
    # Choose a supported, informative representative with moderate text length.
    chosen=max(vs,key=lambda v:(min(len(v),250 if k=='title' else 2000),v))
    support=[r for r in rs if r[k]==chosen]
   elif k in ['url','price','priceCurrency']:
    chosen=anchor[k];support=[r for r in rs if r[k]==chosen] if chosen else []
   else:
    winning=max(buckets.values(),key=lambda group:(len(group),max(len(r[k]) for r in group),min(r['id'] for r in group)))
    counts=collections.Counter(r[k] for r in winning);chosen=max(counts,key=lambda v:(counts[v],len(v),v));support=[r for r in winning if r[k]==chosen]
   result[k]=chosen
   if chosen:prov.append(dict(_id=cid,attribute=k,record_ids='|'.join(r['id'] for r in support)))
  result['id']=cid
  fused.append(result)
 write_csv(ROOT/'submission/membership.csv',['record_id','source','cluster_id'],membership)
 write_csv(ROOT/'submission/fused.csv',['_id']+ATTRS,fused)
 write_csv(ROOT/'submission/fusion/provenance.csv',['_id','attribute','record_ids'],prov)
 sizes=collections.Counter(len(x) for x in members.values());multiplicity=sum(len({rows[i]['source'] for i in ids})<len(ids) for ids in members.values())
 diag={'entities':len(members),'size_distribution':dict(sizes),'within_source_multiplicity_clusters':multiplicity,'pairwise_positive':int(decisions.sum()),'accepted_edges':len(accepted),'contradictory_merges_rejected':len(rejected),'disagreement_rate':{k:conflicts[k]/nonempty[k] for k in nonempty},'fused_missing':{k:sum(not r[k] for r in fused) for k in ATTRS}}
 (ROOT/'work/final_diagnostics.json').write_text(json.dumps(diag,indent=2))
 (ROOT/'work/rejected_merges.json').write_text(json.dumps(rejected))
 print(json.dumps(diag,indent=2))
