"""Interpretable bibliographic pair features, shared by training and inference."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'work'))
import numpy as np
import json,re
from rapidfuzz import fuzz
from retrieval import load,fold
from pipeline import SOURCES,WORK

def jacc(a,b):return len(a&b)/len(a|b) if a and b else 0.
def contain(a,b):return len(a&b)/min(len(a),len(b)) if a and b else 0.
def ratio(a,b):return fuzz.ratio(a,b)/100 if a and b else 0.

def prepare(rows):
 out=[]
 for r in rows:
  t=fold(r['title']); names=[fold(a) for a in json.loads(r['authors'] or '[]')]; names=[a for a in names if a]
  surnames={a.split()[-1] for a in names}
  initials={a.split()[-1]+' '+a[0] for a in names}
  out.append({'t':t,'ts':set(t.split()),'tl':len(t),'names':set(names),'as':set(' '.join(names).split()),'astr':' '.join(sorted(names)),'surnames':surnames,'initials':initials,'year':int(r['publication_year'] or 0),'venue':fold(r['journal']),'vs':set(fold(r['journal']).split()),'type':r['type'],'src':SOURCES.index(r['source']),**{a:r[a].casefold() for a in ['volume','issue','first_page','last_page','referenced_works_count','cited_by_count']}})
 return out

NAMES=['title_ratio','title_token_sort','title_token_set','title_jaccard','title_containment','title_exact','title_prefix','title_len_ratio','title_min_len','title_max_len','title_missing','author_name_jaccard','author_name_containment','author_tokens_jaccard','author_tokens_containment','author_string_ratio','surname_jaccard','surname_containment','initial_jaccard','author_min_count','author_max_count','author_missing','year_equal','year_diff','venue_ratio','venue_tokens','venue_containment','venue_missing','type_equal','left_source','right_source','embedding_cosine']
for a in ['volume','issue','first_page','last_page']:
 NAMES += [a+'_equal',a+'_conflict',a+'_missing']
for a in ['referenced_works_count','cited_by_count']:
 NAMES += [a+'_equal',a+'_reldiff',a+'_missing']

def feature(a,b,emb=0):
 t,u=a['t'],b['t']; x,y=a['ts'],b['ts']; al,bl=a['tl'],b['tl']
 v=[ratio(t,u),fuzz.token_sort_ratio(t,u)/100 if t and u else 0,fuzz.token_set_ratio(t,u)/100 if t and u else 0,jacc(x,y),contain(x,y),int(t==u and bool(t)),int(bool(t and u) and (t.startswith(u) or u.startswith(t))),min(al,bl)/max(al,bl) if max(al,bl) else 0,min(al,bl),max(al,bl),int(not t or not u),jacc(a['names'],b['names']),contain(a['names'],b['names']),jacc(a['as'],b['as']),contain(a['as'],b['as']),ratio(a['astr'],b['astr']),jacc(a['surnames'],b['surnames']),contain(a['surnames'],b['surnames']),jacc(a['initials'],b['initials']),min(len(a['names']),len(b['names'])),max(len(a['names']),len(b['names'])),int(not a['names'] or not b['names']),int(a['year']==b['year']),min(abs(a['year']-b['year']),5),ratio(a['venue'],b['venue']),jacc(a['vs'],b['vs']),contain(a['vs'],b['vs']),int(not a['venue'] or not b['venue']),int(a['type']==b['type']),a['src'],b['src'],emb]
 for k in ['volume','issue','first_page','last_page']:
  missing=not a[k] or not b[k]
  v += [int(not missing and a[k]==b[k]),int(not missing and a[k]!=b[k]),int(missing)]
 for k in ['referenced_works_count','cited_by_count']:
  missing=not a[k] or not b[k]
  v += [int(not missing and a[k]==b[k]),abs(int(a[k])-int(b[k]))/max(int(a[k]),int(b[k]),1) if not missing else 1,int(missing)]
 return v

def build():
 rows,_=load(); prep=prepare(rows); pairs=np.load(WORK/'candidates.npy')
 embs=np.concatenate([np.load(WORK/f'emb/{s}.npy') for s in SOURCES]);embs/=np.maximum(np.linalg.norm(embs,axis=1,keepdims=True),1e-8)
 X=np.lib.format.open_memmap(WORK/'features.npy.tmp',mode='w+',dtype=np.float32,shape=(len(pairs),len(NAMES)))
 for start in range(0,len(pairs),10000):
  pp=pairs[start:start+10000]; ee=np.einsum('ij,ij->i',embs[pp[:,0]],embs[pp[:,1]])
  for offset,((i,j),e) in enumerate(zip(pp,ee)):X[start+offset]=feature(prep[i],prep[j],float(e))
  if start%200000==0:print('Features',start,'/',len(pairs),flush=True)
 X.flush();del X
 (WORK/'features.npy.tmp').replace(WORK/'features.npy')
 (WORK/'feature_names.json').write_text(json.dumps(NAMES))
 print('Features complete',len(pairs),len(NAMES),flush=True)
if __name__=='__main__':build()
