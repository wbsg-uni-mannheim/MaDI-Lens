"""Complementary candidate generators, cached offline for deterministic rebuilds."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT/'work/pylibs'))
sys.path.insert(0,str(ROOT/'work'))
import csv,json,re,unicodedata
from collections import defaultdict,Counter
import numpy as np
from pipeline import SOURCES,WORK,SUB,write_csv

def fold(s):
 s=unicodedata.normalize('NFKD',s.casefold())
 s=''.join(c for c in s if not unicodedata.combining(c))
 return ' '.join(re.findall(r'[^\W_]+',s))

def load():
 rows=[]; offsets={}
 for s in SOURCES:
  offsets[s]=len(rows)
  with (SUB/f'normalization/{s}.csv').open() as f:
   for r in csv.DictReader(f):r['source']=s;rows.append(r)
 return rows,offsets

def build():
 from sklearn.feature_extraction.text import TfidfVectorizer
 from sparse_dot_topn import sp_matmul_topn
 import torch
 rows,offsets=load(); n=len(rows)
 texts=[fold(r['title']) for r in rows]
 spans={s:(offsets[s],offsets[SOURCES[i+1]] if i+1<len(SOURCES) else n) for i,s in enumerate(SOURCES)}
 pairs=set(); stats={}
 def add(i,j):
  if i>j:i,j=j,i
  if rows[i]['source']!=rows[j]['source']:pairs.add(i*n+j)
 def keypass(name,keyfunc,maxblock=150):
  before=len(pairs);blocks=defaultdict(list)
  for i,r in enumerate(rows):
   keys=keyfunc(r)
   for key in keys:
    if key:blocks[key].append(i)
  for ids in blocks.values():
   if len(ids)>maxblock:continue
   for x,i in enumerate(ids):
    for j in ids[x+1:]:add(i,j)
  stats[name]={'unique_additions':len(pairs)-before,'largest_block':max(map(len,blocks.values()),default=0)}
 keypass('exact_title',lambda r:[fold(r['title'])] if len(fold(r['title']))>=8 else [])
 keypass('author_name_near_year',lambda r:[(fold(a),y) for a in json.loads(r['authors'] or '[]') if len(fold(a))>=7 for y in (int(r['publication_year']),int(r['publication_year'])+1)],80)
 keypass('venue_volume_page',lambda r:[(fold(r['journal']),r['volume'],r['first_page'])] if r['journal'] and r['volume'] and r['first_page'] not in ('','1') else [])
 for mode in ['word','char']:
  before=len(pairs)
  vec=TfidfVectorizer(analyzer='word' if mode=='word' else 'char_wb',ngram_range=(1,2) if mode=='word' else (3,4),min_df=2,max_df=.2,max_features=250000,dtype=np.float32)
  mat=vec.fit_transform(texts).tocsr()
  for ai,a in enumerate(SOURCES):
   aa,ab=spans[a]
   for b in SOURCES[ai+1:]:
    ba,bb=spans[b]
    for x,y in [(a,b),(b,a)]:
     xa,xb=spans[x];ya,yb=spans[y]
     z=sp_matmul_topn(mat[xa:xb],mat[ya:yb].T.tocsr(),top_n=8,threshold=.18 if mode=='word' else .27,sort=True,n_threads=8).tocoo()
     vals=(z.row.astype(np.int64)+xa)*n+z.col.astype(np.int64)+ya
     for v in vals:
      i,j=divmod(int(v),n);add(i,j)
  stats[mode]={'unique_additions':len(pairs)-before}
  print(mode,len(pairs),flush=True)
 device='cuda' if torch.cuda.is_available() else 'cpu'
 emb={s:np.load(WORK/f'emb/{s}.npy').astype(np.float32) for s in SOURCES}
 for s in emb:emb[s]/=np.maximum(np.linalg.norm(emb[s],axis=1,keepdims=True),1e-8)
 before=len(pairs)
 with torch.inference_mode():
  tensors={s:torch.tensor(v,device=device) for s,v in emb.items()}
  for a in SOURCES:
   for b in SOURCES:
    if a==b:continue
    for start in range(0,len(emb[a]),1024):
     vals,inds=torch.topk(tensors[a][start:start+1024]@tensors[b].T,k=12,dim=1)
     vals=vals.cpu().numpy();inds=inds.cpu().numpy()
     for ii,jj in zip(*np.where(vals>=.45)):
      add(offsets[a]+start+int(ii),offsets[b]+int(inds[ii,jj]))
 stats['embedding']={'unique_additions':len(pairs)-before,'device':device}
 keys=np.array(sorted(pairs),dtype=np.int64)
 ij=np.stack([keys//n,keys%n],axis=1).astype(np.int32)
 np.save(WORK/'candidates.npy',ij)
 write_csv(SUB/'blocking/candidates.csv',['id1','id2'],((rows[i]['id'],rows[j]['id']) for i,j in ij))
 counts=np.bincount(ij.ravel(),minlength=n)
 stats['total']=len(ij);stats['all_possible']=sum((spans[a][1]-spans[a][0])*(spans[b][1]-spans[b][0]) for ai,a in enumerate(SOURCES) for b in SOURCES[ai+1:])
 stats['source_pairs']=dict(Counter(rows[i]['source']+'__'+rows[j]['source'] for i,j in ij))
 stats['per_source']={s:{'zero_candidate':int((counts[lo:hi]==0).sum()),'quantiles':np.quantile(counts[lo:hi],[0,.25,.5,.9,.99,1]).tolist()} for s,(lo,hi) in spans.items()}
 (WORK/'blocking_stats.json').write_text(json.dumps(stats,indent=2))
 print(json.dumps(stats,indent=2),flush=True)
if __name__=='__main__':build()
