import csv,json,collections,sys,os
import numpy as np
from normalize import ROOT,ATTR,write_csv,key
from match import load

def finish():
 rows,groups=load();pairs=np.load(ROOT/'work/pairs.npy');scores=np.load(ROOT/'work/scores.npy');thresholds=json.loads((ROOT/'work/model_config.json').read_text())['thresholds']
 raw_date={}
 for source,idcol,datecol in [('discogs','rec_uid','pub_dt'),('musicbrainz','Attribute_1','Attribute_4')]:
  for r in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()):raw_date[r[idcol]]=r[datecol]
 decisions=np.array([s>=thresholds['__'.join(sorted([rows[i]['source'],rows[j]['source']]))] for (i,j),s in zip(pairs,scores)])
 write_csv('submission/matching/scored_pairs.csv',['id1','id2','score','decision'],({'id1':rows[i]['id'],'id2':rows[j]['id'],'score':f'{s:.7f}','decision':int(d)} for (i,j),s,d in zip(pairs,scores,decisions)))
 parent=list(range(len(rows)));members={i:[i] for i in parent};accepted=[];rejected=collections.Counter()
 def find(i):
  while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  return i
 # High-confidence edges first, with an explicit issue constraint: never merge two Discogs issues.
 for q in sorted(np.flatnonzero(decisions),key=lambda q:(-scores[q],int(pairs[q,0]),int(pairs[q,1]))):
  i,j=map(int,pairs[q]);a,b=find(i),find(j)
  if a==b:accepted.append(q);continue
  ma,mb=members[a],members[b];sa=collections.Counter(rows[x]['source'] for x in ma);sb=collections.Counter(rows[x]['source'] for x in mb)
  if any(sa[s] and sb[s] for s in ['discogs','musicbrainz','lastfm']):rejected['same_source_competition']+=1;continue
  # For three-source groups, do not let a Last.fm bridge join contradictory release markets/years.
  conflict=False
  for x in ma:
   for y in mb:
    rx,ry=rows[x],rows[y]
    if {rx['source'],ry['source']}=={'discogs','musicbrainz'}:
     dx,dy=rx['release-date'],ry['release-date'];cx,cy=rx['release-country'],ry['release-country']
     if dx and dy and abs(int(dx[:4])-int(dy[:4]))>2:conflict=True
     if cx and cy and cx!=cy and cx not in ('Europe','Worldwide') and cy not in ('Europe','Worldwide'):conflict=True
  if conflict:rejected['issue_conflict']+=1;continue
  a,b=min(a,b),max(a,b);parent[b]=a;members[a]+=members.pop(b);accepted.append(q)
 write_csv('submission/correspondences.csv',['id1','id2','score'],({'id1':rows[pairs[q,0]]['id'],'id2':rows[pairs[q,1]]['id'],'score':f'{scores[q]:.7f}'} for q in sorted(accepted)))
 membership=[];fused=[];provenance=[];disagreements=collections.Counter();multi=0
 priority={'musicbrainz':0,'discogs':1,'lastfm':2}
 for a,ix in sorted(members.items()):
  rr=[rows[i] for i in ix];cid='release_'+min(r['id'] for r in rr);f={'_id':cid};multi+=len(rr)>1
  for r in rr:membership.append({'record_id':r['id'],'source':r['source'],'cluster_id':cid})
  for attr in ATTR:
   vals=[r for r in rr if r[attr]]
   if not vals:f[attr]='';continue
   if len({r[attr] for r in vals})>1:disagreements[attr]+=1
   if attr=='id':
    chosen=min(vals,key=lambda r:(priority[r['source']],r['id']));value=chosen[attr];support=[chosen['id']]
   elif attr=='label':
    labels=[];support=[]
    for r in vals:
     support.append(r['id'])
     for v in r[attr].split('|'):
      if v not in labels:labels.append(v)
    value='|'.join(labels)
   else:
    def equivalent(r):
     if attr in ['name','artist']:return ' '.join(sorted(key(r[attr]).split()))
     if attr=='tracks':return tuple(sorted(t.lower().strip() for t in json.loads(r[attr])))
     return r[attr]
    counts=collections.Counter(equivalent(r) for r in vals)
    # Modal evidence, then source-native richness. Last.fm duration/tracklists are often partial.
    if attr=='release-date':
     # A genuinely supplied month/day outranks an imputed first day of year.
     chosen=min(vals,key=lambda r:(-len(raw_date.get(r['id'],'')),-counts[equivalent(r)],priority[r['source']],r['id']))
    else:
     chosen=min(vals,key=lambda r:(-counts[equivalent(r)],priority[r['source']],r['id']))
    value=chosen[attr];support=[r['id'] for r in vals if equivalent(r)==equivalent(chosen)]
   f[attr]=value;provenance.append({'_id':cid,'attribute':attr,'record_ids':'|'.join(support)})
  fused.append(f)
 write_csv('submission/membership.csv',['record_id','source','cluster_id'],membership)
 write_csv('submission/fused.csv',['_id']+ATTR,fused)
 write_csv('submission/fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 diag={'records':len(rows),'entities':len(fused),'accepted_edges':len(accepted),'precluster_positive_pairs':int(sum(decisions)),'cluster_sizes':dict(collections.Counter(map(len,members.values()))),'rejected':dict(rejected),'multi_source_clusters':multi,'attribute_disagreements':dict(disagreements),'fused_nonempty':{a:sum(bool(f[a]) for f in fused) for a in ATTR}}
 (ROOT/'work/final_diagnostics.json').write_text(json.dumps(diag,indent=2))
 print(json.dumps(diag,indent=2))
if __name__=='__main__':finish()
