"""Offline scoring, constrained clustering, and provenance-preserving fusion."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT/'work/pylibs'))
sys.path.insert(0,str(ROOT/'work'))
import csv,json,re
from collections import Counter,defaultdict
import numpy as np
from pipeline import ATTRS,SCHEMA,SUB,WORK,SOURCES,write_csv
from retrieval import load,fold
from features import NAMES

def baseline(X):
 c={n:X[:,i] for i,n in enumerate(NAMES)}
 t=c['title_ratio'];auth=c['author_tokens_jaccard']; ac=c['author_tokens_containment'];year=c['year_diff']
 strong=(t>.94)&((auth>.25)|(c['author_missing']>0))&(c['title_min_len']>25)&(year<=1)
 exact=(c['title_exact']>0)&(c['title_min_len']>20)&(year<=1)
 fuzzy=(t>.82)&(auth>.65)&(year<=1)
 truncated=(c['title_containment']>.94)&(ac>.8)&(auth>.4)&(c['title_min_len']>=12)&(year<=1)
 missing=(c['title_min_len']<12)&(auth>.9)&(c['author_min_count']>=2)&(year==0)&(c['volume_equal']>0)&((c['issue_equal']>0)|(c['first_page_equal']>0))
 p=np.minimum(.48,.1+.25*t+.1*auth)
 p=np.where(truncated,.88+.06*t,p)
 p=np.where(fuzzy,.91+.05*t,p)
 p=np.where(strong,.96+.025*t,p)
 p=np.where(exact,.985+.01*auth,p)
 p=np.where(missing,.9,p)
 return p.astype(np.float32)

def score():
 X=np.load(WORK/'features.npy',mmap_mode='r')
 model_path=WORK/'matcher.cbm'
 if model_path.exists():
  from catboost import CatBoostClassifier
  model=CatBoostClassifier();model.load_model(str(model_path))
  p=np.empty(len(X),dtype=np.float32)
  for start in range(0,len(X),100000):p[start:start+100000]=model.predict_proba(X[start:start+100000],thread_count=8)[:,1]
  config=json.loads((WORK/'model_config.json').read_text());threshold=config['threshold']
  if config.get('origin')=='self_labeled_anchors':
   c={name:X[:,i] for i,name in enumerate(NAMES)}
   p=np.maximum(p,baseline(X))
   # Online/print year gaps can exceed one year when the publication coordinates agree.
   year_rescue=(c['title_ratio']>.97)&(c['author_tokens_jaccard']>.35)&(c['volume_equal']>0)&(c['first_page_equal']>0)&(c['year_diff']<=2)
   short_rescue=(c['title_exact']>0)&(c['title_min_len']>=8)&(c['author_tokens_jaccard']>.45)&(c['year_diff']<=1)
   p=np.where(year_rescue|short_rescue,np.maximum(p,.97),p)
   sparse=c['title_min_len']<8
   sparse_ok=(c['author_tokens_jaccard']>.85)&(c['author_name_containment']>.8)&(c['year_diff']<=1)&(c['volume_equal']>0)&(c['issue_conflict']==0)&(((c['venue_missing']==0)&(c['venue_ratio']>.4))|((c['first_page_equal']>0)&(c['last_page_equal']>0)))
   # Exact short titles remain useful with strong publication-coordinate evidence.
   sparse_exact=(c['title_exact']>0)&(c['author_tokens_jaccard']>.35)&(c['year_diff']<=1)&(((c['volume_equal']>0)&(c['last_page_equal']>0))|((c['title_min_len']>=3)&(c['author_name_containment']>.5)&(c['author_min_count']>=2)))
   p=np.where(sparse&~(sparse_ok|sparse_exact),np.minimum(p,.49),p)
   misleading_short_title=(c['title_min_len']>=3)&(c['title_min_len']<25)&(c['title_len_ratio']<.65)&(c['title_prefix']==0)&(c['title_ratio']<.85)&~((c['volume_equal']>0)&(c['first_page_equal']>0)&(c['last_page_equal']>0))
   p=np.where(misleading_short_title,np.minimum(p,.49),p)
   publication_conflict=((c['volume_conflict']>0)&(c['first_page_conflict']>0)&(c['venue_ratio']>.7))|((c['issue_conflict']>0)&(c['first_page_conflict']>0)&(c['last_page_conflict']>0)&(c['venue_ratio']>.8))|((c['volume_conflict']>0)&(c['venue_ratio']>.4)&(c['title_ratio']<.97))
   year_unsupported=(c['year_diff']>1)&~((c['volume_equal']>0)&((c['first_page_equal']>0)|(c['venue_ratio']>.6)))
   unrelated=(c['title_min_len']>=15)&(c['title_ratio']<.45)&(c['title_containment']<.5)
   p=np.where(publication_conflict|year_unsupported|unrelated,np.minimum(p,.49),p)
 else:p=baseline(X);threshold=.8
 np.save(WORK/'scores.npy',p)
 return p,threshold

def attr_key(a,v):
 if a in ('title','journal'):return fold(v.rstrip('.'))
 if a=='authors':return tuple(sorted(fold(n) for n in json.loads(v)))
 return v

PRIORITY={'crossref':0,'open_alex':1,'dblp':2}
def select(a,members):
 vals=[(r[a],r) for r in members if r[a]!='']
 spec=SCHEMA[a]
 if 'pattern' in spec:vals=[(v,r) for v,r in vals if re.fullmatch(spec['pattern'],v)]
 if spec['type']=='integer':vals=[(v,r) for v,r in vals if spec.get('minimum',0)<=int(v)<=spec.get('maximum',float('inf'))]
 if a in ('first_page','last_page'):vals=[(v,r) for v,r in vals if not v.isdigit() or int(v)>0]
 if not vals:return '',[]
 if a=='id':return '|'.join(sorted(r['id'] for r in members)),[r['id'] for r in members]
 if a=='authors':
  lists=[(json.loads(v),r) for v,r in vals]
  def author_signature(names):
   return tuple(sorted((t[-1],t[0][0]) for name in names if (t:=fold(name).split())))
  votes=Counter(author_signature(names) for names,r in lists)
  base,br=max(lists,key=lambda z:(votes[author_signature(z[0])],len(z[0]),sum(len(fold(n)) for n in z[0]),-PRIORITY[z[1]['source']]))
  chosen=[];used=[]
  for name in base:
   toks=fold(name).split(); candidates=[]
   for names,r in lists:
    for n in names:
     nt=fold(n).split()
     if toks and nt and toks[-1]==nt[-1] and toks[0][0]==nt[0][0]:
      # Compatible initials may be expanded, but conflicting full names cannot.
      if all(x==y or (min(len(x),len(y))==1 and x[0]==y[0]) for x,y in zip(toks[:-1],nt[:-1])):
       candidates.append((n,r))
   candidates=[(n,r) for n,r in candidates if n not in chosen]
   if candidates:
    n,r=max(candidates,key=lambda z:(len(fold(z[0])), -PRIORITY[z[1]['source']]))
    chosen.append(n);used.append(r['id'])
   else:chosen.append(name);used.append(br['id'])
  return json.dumps(list(dict.fromkeys(chosen)),ensure_ascii=False),sorted(set(used))
 if a=='title':
  content_length=max(len(re.sub(r'</?[A-Za-z][^>]*>','',v)) for v,r in vals)
  plain=[(v,r) for v,r in vals if not re.search(r'</?[A-Za-z][^>]*>',v) and len(v)>=.6*content_length]
  if plain:vals=plain
 if a=='type':
  # OpenAlex's article includes proceedings, unlike the two bibliographic types.
  specific=[(v,r) for v,r in vals if r['source']!='open_alex']
  if specific:vals=specific
 if a=='publication_year':
  valid=[(v,r) for v,r in vals if 2018<=int(v)<=2020]
  if valid:vals=valid
 if a in ('referenced_works_count','cited_by_count') and any(int(v)>0 for v,r in vals):
  vals=[(v,r) for v,r in vals if int(v)>0]
 counts=Counter(attr_key(a,v) for v,r in vals)
 # Agreement first, then a fixed, explicit source tie-break; no invented averaging.
 priorities={'open_alex':0,'crossref':1,'dblp':2} if a=='cited_by_count' else PRIORITY
 v,r=max(vals,key=lambda z:(counts[attr_key(a,z[0])],-priorities[z[1]['source']]))
 return v,[rr['id'] for vv,rr in vals if attr_key(a,vv)==attr_key(a,v)]

def produce(p=None,threshold=None):
 rows,_=load();n=len(rows);pairs=np.load(WORK/'candidates.npy')
 if p is None:p,threshold=score()
 decisions=p>=threshold
 write_csv(SUB/'blocking/candidates.csv',['id1','id2'],((rows[i]['id'],rows[j]['id']) for i,j in pairs))
 write_csv(SUB/'matching/scored_pairs.csv',['id1','id2','score','decision'],((rows[i]['id'],rows[j]['id'],f'{float(s):.7f}',int(d)) for (i,j),s,d in zip(pairs,p,decisions)))
 parent=list(range(n)); masks=[1<<SOURCES.index(r['source']) for r in rows]
 def find(i):
  while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  return i
 accepted=[];rejected=[]
 idx=np.where(decisions)[0]
 evidence=np.load(WORK/'features.npy',mmap_mode='r')
 rank=p[idx].copy()
 for field,weight in [('volume_equal',.004),('issue_equal',.002),('first_page_equal',.004),('last_page_equal',.004),('volume_conflict',-.008),('issue_conflict',-.002),('first_page_conflict',-.004),('last_page_conflict',-.004)]:rank+=weight*evidence[idx,NAMES.index(field)]
 idx=idx[np.argsort(-rank,kind='stable')]
 for k in idx:
  i,j=map(int,pairs[k]);a,b=find(i),find(j)
  if a==b:accepted.append(k);continue
  if masks[a]&masks[b]:rejected.append(k);continue
  if a>b:a,b=b,a
  parent[b]=a;masks[a]|=masks[b];accepted.append(k)
 groups=defaultdict(list)
 for i,r in enumerate(rows):groups[find(i)].append(r)
 write_csv(SUB/'correspondences.csv',['id1','id2','score'],((rows[pairs[k,0]]['id'],rows[pairs[k,1]]['id'],f'{float(p[k]):.7f}') for k in sorted(accepted)))
 fused=[];membership=[];provenance=[];conflicts=Counter()
 for root,members in groups.items():
  cid='pub-'+min(r['id'] for r in members)
  record=[]
  for a in ATTRS:
   value,ids=select(a,members);record.append(value)
   if value:provenance.append((cid,a,'|'.join(ids)))
   if len({attr_key(a,r[a]) for r in members if r[a]})>1:conflicts[a]+=1
  first,last=record[ATTRS.index('first_page')],record[ATTRS.index('last_page')]
  if first.isdigit() and last.isdigit() and int(last)<int(first):
   record[ATTRS.index('last_page')]=''
   provenance=[p for p in provenance if p[:2]!=(cid,'last_page')]
  fused.append([cid]+record)
  membership.extend((r['id'],r['source'],cid) for r in members)
 write_csv(SUB/'membership.csv',['record_id','source','cluster_id'],membership)
 write_csv(SUB/'fused.csv',['_id']+ATTRS,fused)
 write_csv(SUB/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 stats={'records':n,'entities':len(groups),'candidate_pairs':len(pairs),'matcher_positive':int(decisions.sum()),'accepted_edges':len(accepted),'source_conflict_edges_rejected':len(rejected),'cluster_size':dict(Counter(len(m) for m in groups.values())),'attribute_disagreement_clusters':dict(conflicts),'threshold':threshold,'missing_fused':{a:sum(not r[i+1] for r in fused) for i,a in enumerate(ATTRS)}}
 (WORK/'integration_stats.json').write_text(json.dumps(stats,indent=2))
 print(json.dumps(stats,indent=2),flush=True)
if __name__=='__main__':produce()
