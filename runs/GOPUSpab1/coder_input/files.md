The files of workspace/work/ and workspace/submission/ as the run left them (124 files; pylibs/, bin/ and __pycache__/ left out). 38 files follow in full, each line with its number; then one line of facts per other file (86).
<<<FILE work/rebuild.sh (12 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from saved artifacts (embeddings work/emb/*.npy, model work/cache/model_pooled.json).
   3 set -euo pipefail
   4 cd "$(dirname "$0")/.."
   5 P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 mkdir -p submission/normalization submission/blocking submission/matching submission/fusion work/cache work/norm
   7 $P work/normalize.py
   8 $P work/blocking.py
   9 $P work/features.py
  10 PYTHONPATH=work $P work/match.py
  11 $P work/cluster.py
  12 $P work/fuse.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/blocking.py (46 lines)>>>
   1 """Blocking: union of (a) embedding kNN, (b) title TF-IDF kNN, (c) exact normalized title key, per source pair."""
   2 import pandas as pd, numpy as np, faiss, re, unicodedata, os, sys
   3 from sklearn.feature_extraction.text import TfidfVectorizer
   4 SRC=['crossref','dblp','open_alex']; PAIRS=[('dblp','crossref'),('dblp','open_alex'),('crossref','open_alex')]
   5 K_EMB=int(os.environ.get('K_EMB',10)); K_TF=int(os.environ.get('K_TF',10))
   6 def nt(t):
   7     t=unicodedata.normalize('NFKD',str(t)).encode('ascii','ignore').decode().lower()
   8     return re.sub(r'[^a-z0-9 ]',' ',t)
   9 N={s:pd.read_csv(f'work/norm/{s}.csv',dtype=str).fillna('') for s in SRC}
  10 E={}
  11 for s in SRC:
  12     e=np.load(f'work/emb/{s}.npy').astype('float32'); faiss.normalize_L2(e); E[s]=e
  13 def knn_emb(a,b,k):
  14     idx=faiss.IndexFlatIP(E[b].shape[1]); idx.add(E[b]); _,I=idx.search(E[a],k)
  15     return {(i,j) for i in range(len(I)) for j in I[i]}
  16 def knn_tfidf(a,b,k):
  17     vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,3),min_df=2,sublinear_tf=True)
  18     vec.fit(pd.concat([N[a].title,N[b].title]).map(nt))
  19     A=vec.transform(N[a].title.map(nt)); B=vec.transform(N[b].title.map(nt)).T.tocsr()
  20     out=set()
  21     for st in range(0,A.shape[0],2000):
  22         S=(A[st:st+2000]@B).toarray()
  23         top=np.argpartition(-S,k,axis=1)[:,:k]
  24         for r in range(top.shape[0]):
  25             for j in top[r]:
  26                 if S[r,j]>0: out.add((st+r,j))
  27     return out
  28 def exact(a,b):
  29     ka=N[a].title.map(lambda t:re.sub(' ','',nt(t))); kb=N[b].title.map(lambda t:re.sub(' ','',nt(t)))
  30     d={}
  31     for j,k in enumerate(kb):
  32         if len(k)>=10: d.setdefault(k,[]).append(j)
  33     return {(i,j) for i,k in enumerate(ka) if len(k)>=10 and len(d.get(k,[]))<=5 for j in d.get(k,[])}
  34 allp=[]
  35 for a,b in PAIRS:
  36     s1=knn_emb(a,b,K_EMB)|{(i,j) for j,i in knn_emb(b,a,K_EMB)}
  37     s2=knn_tfidf(a,b,K_TF)|{(i,j) for j,i in knn_tfidf(b,a,K_TF)}
  38     s3=exact(a,b)
  39     u=s1|s2|s3
  40     print(a,b,'emb',len(s1),'tfidf',len(s2),'exact',len(s3),'union',len(u),'exact-not-emb',len(s3-s1),'exact-not-tf',len(s3-s2),flush=True)
  41     ia=N[a].record_id.values; ib=N[b].record_id.values
  42     allp.append(pd.DataFrame([(ia[i],ib[j]) for i,j in u],columns=['id1','id2']))
  43 c=pd.concat(allp,ignore_index=True)
  44 c.to_pickle('work/cache/candidates.pkl')
  45 c.to_csv('submission/blocking/candidates.csv.tmp',index=False); os.replace('submission/blocking/candidates.csv.tmp','submission/blocking/candidates.csv')
  46 print('total',len(c))
<<<END FILE work/blocking.py>>>
<<<FILE work/cluster.py (29 lines)>>>
   1 """Greedy source-constrained clustering: process match edges by descending score; merge two clusters only if
   2 they share no source (each entity holds at most one record per source)."""
   3 import pandas as pd, numpy as np, os
   4 SRC=['crossref','dblp','open_alex']
   5 S=pd.read_pickle('work/cache/scored.pkl')
   6 E=S[S.decision==1].sort_values('score',ascending=False,kind='mergesort')
   7 ids=[]
   8 for s in SRC: ids+=pd.read_csv(f'work/norm/{s}.csv',dtype=str,usecols=['record_id']).record_id.tolist()
   9 par={i:i for i in ids}; srcs={i:{i.rsplit('-',1)[0]} for i in ids}
  10 def find(x):
  11     while par[x]!=x: par[x]=par[par[x]]; x=par[x]
  12     return x
  13 acc=[]; rej=0
  14 for a,b,sc in zip(E.id1,E.id2,E.score):
  15     ra,rb=find(a),find(b)
  16     if ra==rb: acc.append((a,b,sc)); continue
  17     if srcs[ra]&srcs[rb]: rej+=1; continue
  18     par[rb]=ra; srcs[ra]|=srcs[rb]; acc.append((a,b,sc))
  19 C=pd.DataFrame(acc,columns=['id1','id2','score'])
  20 root={i:find(i) for i in ids}
  21 M=pd.DataFrame({'record_id':ids}); M['source']=M.record_id.str.rsplit('-',n=1).str[0]; M['root']=M.record_id.map(root)
  22 cid={r:f'e{k:06d}' for k,r in enumerate(pd.unique(M.root))}
  23 M['cluster_id']=M.root.map(cid)
  24 M[['record_id','source','cluster_id']].to_pickle('work/cache/membership.pkl')
  25 for name,df in [('correspondences.csv',C),('membership.csv',M[['record_id','source','cluster_id']])]:
  26     df.to_csv(f'submission/{name}.tmp',index=False); os.replace(f'submission/{name}.tmp',f'submission/{name}')
  27 print('edges',len(E),'accepted',len(C),'rejected(conflict)',rej)
  28 print(M.groupby('cluster_id').size().value_counts().sort_index())
  29 print(M.groupby('cluster_id').source.apply(lambda x:'+'.join(sorted(x))).value_counts())
<<<END FILE work/cluster.py>>>
<<<FILE work/features.py (86 lines)>>>
   1 """Pairwise similarity features for all candidate pairs -> work/cache/features.pkl"""
   2 import pandas as pd, numpy as np, json, re, unicodedata, faiss, html
   3 from rapidfuzz.distance import Levenshtein
   4 from rapidfuzz import fuzz
   5 from rapidfuzz.process import cpdist
   6 SRC=['crossref','dblp','open_alex']
   7 SPECIAL=str.maketrans({'ł':'l','Ł':'L','ı':'i','ø':'o','Ø':'O','đ':'d','Đ':'D','ß':'ss','æ':'ae','œ':'oe','þ':'th','ð':'d'})
   8 def nt(t):
   9     t=html.unescape(str(t))
  10     t=re.sub(r'<[^>]+>',' ',t)  # MathML / HTML markup
  11     t=re.sub(r'^\s*retracted( article)?\s*:\s*','',t,flags=re.I)
  12     t=unicodedata.normalize('NFKD',t.translate(SPECIAL))
  13     t=''.join(ch for ch in t if not unicodedata.combining(ch)).lower()
  14     t=re.sub(r'[^a-z0-9]',' ',t.encode('ascii','ignore').decode() if False else t)
  15     t=re.sub(r'[^a-z0-9 ]',' ',t.encode('ascii','ignore').decode())
  16     return re.sub(r'\s+',' ',t).strip()
  17 def nametoks(a):
  18     if not a: return set()
  19     return {w for x in json.loads(a) for w in nt(x).split() if len(w)>1}
  20 def lastnames(a):
  21     if not a: return []
  22     out=[]
  23     for x in json.loads(a):
  24         t=nt(x).split()
  25         if t: out.append(t[-1])
  26     return out
  27 N={}; E={}; ROW={}
  28 for s in SRC:
  29     n=pd.read_csv(f'work/norm/{s}.csv',dtype=str).fillna('')
  30     n['nt']=n.title.map(nt); n['ln']=n.authors.map(lastnames); n['nv']=n.journal.map(nt); n['tk']=n.authors.map(nametoks); n['as']=n.authors.map(lambda a:' '.join(nt(x).replace(' ','') for x in json.loads(a)) if a else '')
  31     N[s]=n.set_index('record_id')
  32     e=np.load(f'work/emb/{s}.npy').astype('float32'); faiss.normalize_L2(e); E[s]=e
  33     ROW[s]={r:i for i,r in enumerate(n.record_id)}
  34 def src(i): return i.rsplit('-',1)[0]
  35 def feats(c):
  36     sa=src(c.id1.iloc[0]); sb=src(c.id2.iloc[0])
  37     A=N[sa].loc[c.id1.values]; B=N[sb].loc[c.id2.values]
  38     f=pd.DataFrame(index=c.index)
  39     ta=A.nt.tolist(); tb=B.nt.tolist()
  40     f['t_ratio']=cpdist(ta,tb,scorer=fuzz.ratio,workers=-1)/100
  41     f['t_tset']=cpdist(ta,tb,scorer=fuzz.token_set_ratio,workers=-1)/100
  42     f['t_partial']=cpdist(ta,tb,scorer=fuzz.partial_ratio,workers=-1)/100
  43     f['t_lenratio']=[min(len(x),len(y))/max(len(x),len(y),1) for x,y in zip(ta,tb)]
  44     f['t_exact']=(np.array(ta)==np.array(tb)).astype(int)
  45     f['t_prefix']=[int(len(x)>0 and len(y)>0 and (x.startswith(y) or y.startswith(x))) for x,y in zip(ta,tb)]
  46     ca=A.title.map(lambda t:nt(t.split(':')[0])).tolist(); cb=B.title.map(lambda t:nt(t.split(':')[0])).tolist()
  47     f['t_colon']=[int(len(x)>=3 and len(y)>=3 and (p==y or q==x)) for x,y,p,q in zip(ta,tb,ca,cb)]
  48     f['t_colon2']=[int(len(p)>=3 and p==q) for p,q in zip(ca,cb)]
  49     la=A.ln.tolist(); lb=B.ln.tolist()
  50     ov=[];jac=[];first=[];nd=[];miss=[]
  51     for x,y in zip(la,lb):
  52         if not x or not y: ov.append(-1);jac.append(-1);first.append(-1);nd.append(-1);miss.append(1);continue
  53         X=set(x);Y=set(y); i=len(X&Y)
  54         ov.append(i/min(len(X),len(Y))); jac.append(i/len(X|Y)); first.append(int(x[0]==y[0])); nd.append(abs(len(x)-len(y))); miss.append(0)
  55     f['a_tok']=[len(x&y)/max(1,min(len(x),len(y))) if x and y else -1 for x,y in zip(A.tk,B.tk)]
  56     sa_=A['as'].tolist(); sb_=B['as'].tolist()
  57     f['a_str']=np.where([not x or not y for x,y in zip(sa_,sb_)],-1,cpdist(sa_,sb_,scorer=fuzz.token_set_ratio,workers=-1)/100)
  58     f['a_ov']=ov;f['a_jac']=jac;f['a_first']=first;f['a_ndiff']=nd;f['a_miss']=miss
  59     ya=pd.to_numeric(A.publication_year.values,errors='coerce'); yb=pd.to_numeric(B.publication_year.values,errors='coerce')
  60     f['y_diff']=np.abs(ya-yb)
  61     va=A.nv.tolist(); vb=B.nv.tolist()
  62     vs=cpdist(va,vb,scorer=fuzz.token_set_ratio,workers=-1)/100
  63     f['v_sim']=np.where((np.array([len(x) for x in va])==0)|(np.array([len(x) for x in vb])==0),-1,vs)
  64     def eq(col):
  65         x=A[col].values; y=B[col].values
  66         return np.where((x=='')|(y==''),-1,(x==y).astype(int))
  67     for col in ['volume','issue','first_page','last_page']: f['eq_'+col]=eq(col)
  68     f['type_eq']=(A.type.values==B.type.values).astype(int)
  69     f['type_a_inproc']=(A.type.values=='inproceedings').astype(int)
  70     f['type_b_inproc']=(B.type.values=='inproceedings').astype(int)
  71     ia=np.array([ROW[sa][r] for r in c.id1]); ib=np.array([ROW[sb][r] for r in c.id2])
  72     f['emb_cos']=(E[sa][ia]*E[sb][ib]).sum(1)
  73     f['pair']=f'{sa}|{sb}'
  74     return f
  75 if __name__=='__main__':
  76     c=pd.read_pickle('work/cache/candidates.pkl')
  77     c['pair']=c.id1.map(src)+'|'+c.id2.map(src)
  78     out=[]
  79     for p,g in c.groupby('pair'):
  80         f=feats(g.reset_index(drop=True)); f.insert(0,'id1',g.id1.values); f.insert(1,'id2',g.id2.values); out.append(f); print(p,len(f),flush=True)
  81     F=pd.concat(out,ignore_index=True)
  82     # rank features: is this the best title/emb candidate for each side within the pair
  83     for col in ['emb_cos','t_ratio']:
  84         F['rk1_'+col]=F.groupby(['pair','id1'])[col].rank(ascending=False,method='min')
  85         F['rk2_'+col]=F.groupby(['pair','id2'])[col].rank(ascending=False,method='min')
  86     F.to_pickle('work/cache/features.pkl'); print(F.describe().T)
<<<END FILE work/features.py>>>
<<<FILE work/fuse.py (52 lines)>>>
   1 """Fusion: per-attribute vote over normalized comparison keys, deterministic source-priority tie-break; provenance."""
   2 import pandas as pd, json, re, unicodedata, html, os
   3 from collections import defaultdict
   4 SRC=['crossref','dblp','open_alex']
   5 TARGET=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','referenced_works_count','cited_by_count']
   6 PRI={'type':['dblp','crossref','open_alex'],'title':['open_alex','crossref','dblp'],'authors':['crossref','dblp','open_alex'],
   7  'publication_year':['crossref','dblp','open_alex'],'journal':['crossref','open_alex','dblp'],
   8  'volume':['crossref','open_alex','dblp'],'issue':['crossref','open_alex','dblp'],'first_page':['crossref','open_alex','dblp'],
   9  'last_page':['crossref','open_alex','dblp'],'referenced_works_count':['open_alex','crossref'],'cited_by_count':['open_alex','crossref']}
  10 # attributes where a lower-priority source is only a fallback (does not vote against preferred sources)
  11 FALLBACK={'journal':{'dblp'},'referenced_works_count':{'crossref'},'cited_by_count':{'crossref'}}
  12 def fold(t):
  13     t=unicodedata.normalize('NFKD',html.unescape(str(t))).encode('ascii','ignore').decode().lower()
  14     return ' '.join(re.sub(r'[^a-z0-9]',' ',t).split())
  15 def akey(a):
  16     return '|'.join(sorted(' '.join(sorted(fold(x).split())) for x in json.loads(a)))
  17 KEY={'title':fold,'journal':fold,'authors':akey}
  18 def main():
  19     M=pd.read_pickle('work/cache/membership.pkl')
  20     N=pd.concat([pd.read_csv(f'work/norm/{s}.csv',dtype=str).fillna('') for s in SRC]).set_index('record_id')
  21     REC={rid:dict(zip(N.columns,vals)) for rid,vals in zip(N.index,N.values.tolist())}
  22     G=defaultdict(list)
  23     for rid,src,cid in zip(M.record_id,M.source,M.cluster_id): G[cid].append((src,rid))
  24     rows=[];prov=[]
  25     for cid in sorted(G):
  26         g=G[cid]; r={'_id':cid}
  27         for att in TARGET:
  28             pri=PRI[att]; cand=[(src,rid,REC[rid][att]) for src,rid in g if REC[rid][att]!='' and src in pri]
  29             fb=FALLBACK.get(att,set())
  30             main_c=[c for c in cand if c[0] not in fb]
  31             if main_c: cand=main_c
  32             if not cand: r[att]=''; continue
  33             kf=KEY.get(att,lambda v:v.strip())
  34             votes=defaultdict(list)
  35             keys=[kf(c[2]) for c in cand]
  36             if att=='title':
  37                 # a title that is a strict prefix of another member's title (dropped subtitle / truncation) supports the longer one
  38                 keys=[max([k2 for k2 in keys if k2.startswith(k)],key=len) if len(k)>=3 else k for k in keys]
  39             for k,c in zip(keys,cand): votes[k].append(c)
  40             best=max(votes.values(),key=lambda cs:(len(cs),-min(pri.index(c[0]) for c in cs)))
  41             full=[c for c in best if kf(c[2])==kf(best[0][2])] if att!='title' else [c for c in best if fold(c[2])==max((fold(x[2]) for x in best),key=len)]
  42             rep=min(full or best,key=lambda c:pri.index(c[0]))
  43             v=rep[2]
  44             if att=='authors': v='|'.join(json.loads(v))
  45             r[att]=v; prov.append((cid,att,'|'.join(c[1] for c in best)))
  46         rows.append(r)
  47     F=pd.DataFrame(rows,columns=['_id']+TARGET)
  48     F.to_csv('submission/fused.csv.tmp',index=False); os.replace('submission/fused.csv.tmp','submission/fused.csv')
  49     P=pd.DataFrame(prov,columns=['_id','attribute','record_ids'])
  50     P.to_csv('submission/fusion/provenance.csv.tmp',index=False); os.replace('submission/fusion/provenance.csv.tmp','submission/fusion/provenance.csv')
  51     print(len(F),(F!='').mean().round(3).to_dict())
  52 if __name__=='__main__': main()
<<<END FILE work/fuse.py>>>
<<<FILE work/make_lab.py (8 lines)>>>
   1 import pandas as pd, json
   2 for src in ['crossref','dblp','open_alex']:
   3     n=pd.read_csv(f'work/norm/{src}.csv',dtype=str).fillna('')
   4     out=pd.DataFrame({'id':n.record_id,'title':n.title,
   5       'authors':n.authors.map(lambda a:'; '.join(json.loads(a)) if a else ''),
   6       'year':n.publication_year,'venue':n.journal,'volume':n.volume,'issue':n.issue,
   7       'pages':[f'{a}-{b}' if a else '' for a,b in zip(n.first_page,n.last_page)],'type':n.type})
   8     out.to_csv(f'work/lab/{src}.csv',index=False)
<<<END FILE work/make_lab.py>>>
<<<FILE work/match.py (38 lines)>>>
   1 """Score all candidate pairs. Uses trained model work/cache/model_<pair>.json if present, else heuristic."""
   2 import pandas as pd, numpy as np, os, json, sys
   3 import xgboost as xgb
   4 FEATS=['t_ratio','t_tset','t_partial','t_lenratio','t_exact','t_prefix','t_colon','t_colon2','a_tok','a_str','a_ov','a_jac','a_first','a_ndiff','a_miss','y_diff','v_sim',
   5  'eq_volume','eq_issue','eq_first_page','eq_last_page','type_eq','type_a_inproc','type_b_inproc','emb_cos','rk1_emb_cos','rk2_emb_cos','rk1_t_ratio','rk2_t_ratio']
   6 def heur(F):
   7     t=np.maximum(F.t_ratio,F.t_partial*(F.t_lenratio>0.5))
   8     a=np.where(F.a_tok<0,0.5,F.a_tok)
   9     s=0.55*t+0.3*a+0.15*F.emb_cos
  10     return s
  11 def score(F):
  12     out=np.zeros(len(F)); thr=np.zeros(len(F))
  13     mp='work/cache/model_pooled.json'
  14     if os.path.exists(mp):
  15         m=xgb.XGBClassifier(); m.load_model(mp); cfg=json.load(open(mp+'.thr'))
  16         x=F[FEATS].copy()
  17         for k,p in [('p_dc','dblp|crossref'),('p_do','dblp|open_alex'),('p_co','crossref|open_alex')]: x[k]=(F.pair==p).astype(int)
  18         return m.predict_proba(x[cfg['feats']].values)[:,1],np.full(len(F),cfg['thr'])
  19     for p,idx in F.groupby('pair').indices.items():
  20         mp=f'work/cache/model_{p.replace("|","__")}.json'
  21         if os.path.exists(mp):
  22             m=xgb.XGBClassifier(); m.load_model(mp)
  23             out[idx]=m.predict_proba(F.iloc[idx][FEATS].values)[:,1]
  24             thr[idx]=json.load(open(mp+'.thr'))['thr']
  25         else:
  26             out[idx]=heur(F.iloc[idx]); thr[idx]=0.8
  27     return out,thr
  28 if __name__=='__main__':
  29     F=pd.read_pickle('work/cache/features.pkl')
  30     s,thr=score(F)
  31     # veto: both author lists present and clearly different -> not the same publication
  32     veto=((F.a_tok>=0)&(F.a_tok<0.25)&(F.a_str<0.5)).values
  33     s=np.where(veto,np.minimum(s,0.01),s)
  34     S=pd.DataFrame({'id1':F.id1,'id2':F.id2,'score':np.round(s,5),'decision':(s>=thr).astype(int),'pair':F.pair})
  35     S.to_pickle('work/cache/scored.pkl')
  36     S[['id1','id2','score','decision']].to_csv('submission/matching/scored_pairs.csv.tmp',index=False)
  37     os.replace('submission/matching/scored_pairs.csv.tmp','submission/matching/scored_pairs.csv')
  38     print(S.groupby('pair').decision.agg(['sum','count']))
<<<END FILE work/match.py>>>
<<<FILE work/normalize.py (70 lines)>>>
   1 """Schema mapping + normalization: source jsonl -> work/norm/<src>.csv and submission/normalization/<src>.csv"""
   2 import pandas as pd, re, json, os, unicodedata, html
   3 IN='task/input/data'
   4 TARGET=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page','referenced_works_count','cited_by_count']
   5 MAP={
   6  'crossref':{'id':'id','work_type':'type','title_text':'title','contributor_names':'authors','issued_year':'publication_year',
   7    'container_title':'journal','volume_id':'volume','issue_id':'issue','page_first':'first_page','page_last':'last_page',
   8    'reference_total':'referenced_works_count','cited_total':'cited_by_count'},
   9  'dblp':{'id':'id','entry_type':'type','publication_title':'title','author_list':'authors','pub_year':'publication_year',
  10    'venue_name':'journal','volume_no':'volume','issue_no':'issue','page_start':'first_page','page_finish':'last_page'},
  11  'open_alex':{'id':'id','work_kind':'type','display_title':'title','authors_list':'authors','year_published':'publication_year',
  12    'source_name':'journal','volume_tag':'volume','issue_tag':'issue','start_page':'first_page','end_page':'last_page',
  13    'refs_count':'referenced_works_count','citations_count':'cited_by_count'},
  14 }
  15 ENUM={"article","inproceedings","incollection","posted-content","review","editorial","letter","preprint","erratum","book-chapter","paratext"}
  16 def nul(v):
  17     if v is None: return True
  18     if isinstance(v,float) and v!=v: return True
  19     return isinstance(v,str) and v.strip() in ('','None','nan','null')
  20 def s(v):
  21     return '' if nul(v) else re.sub(r'\s+',' ',str(v)).strip()
  22 def intstr(v):
  23     if nul(v): return ''
  24     try: return str(int(float(v)))
  25     except: return ''
  26 def code(v):
  27     # volume / issue / pages: strip, unify dashes; drop values violating the schema pattern
  28     v=s(v)
  29     if v.endswith('.0') and v[:-2].isdigit(): v=v[:-2]
  30     v=v.replace('–','-').replace('—','-')
  31     return v
  32 def title(v,src):
  33     t=s(v)
  34     if '&' in t: t=html.unescape(t)
  35     if src=='dblp' and t.endswith('.') : t=t[:-1]
  36     return t
  37 def authors(v,src):
  38     if nul(v) if not isinstance(v,list) else False: return ''
  39     if not isinstance(v,list): return ''
  40     out=[]
  41     for a in v:
  42         a=s(a)
  43         if src=='dblp': a=re.sub(r' \d{4}$','',a)
  44         if a: out.append(a)
  45     return json.dumps(out,ensure_ascii=False) if out else ''
  46 def run():
  47     os.makedirs('submission/normalization',exist_ok=True)
  48     rows=[]
  49     for src,m in MAP.items():
  50         df=pd.read_json(f'{IN}/{src}.jsonl',lines=True,dtype=False)
  51         out=pd.DataFrame({'record_id':df['id'].astype(str)})
  52         inv={v:k for k,v in m.items()}
  53         for t in TARGET:
  54             if t not in inv: out[t]=''; continue
  55             col=df[inv[t]]
  56             if t=='type': out[t]=[x if x in ENUM else '' for x in col.map(s)]
  57             elif t=='title': out[t]=col.map(lambda v:title(v,src))
  58             elif t=='authors': out[t]=col.map(lambda v:authors(v,src))
  59             elif t in('publication_year','referenced_works_count','cited_by_count'): out[t]=col.map(intstr)
  60             elif t=='journal': out[t]=col.map(lambda v:html.unescape(s(v)))
  61             else: out[t]=col.map(code)
  62         out.to_csv(f'work/norm/{src}.csv',index=False)
  63         out.to_csv(f'submission/normalization/{src}.csv.tmp',index=False)
  64         os.replace(f'submission/normalization/{src}.csv.tmp',f'submission/normalization/{src}.csv')
  65         for sc,t in m.items():
  66             if sc!='id': rows.append((src,sc,'target',t,1.0))
  67         print(src,len(out),(out!='').mean().round(3).to_dict())
  68     pd.DataFrame(rows,columns=['source_dataset','source_column','target_dataset','target_column','score']).to_csv('submission/sm_mapping.csv.tmp',index=False)
  69     os.replace('submission/sm_mapping.csv.tmp','submission/sm_mapping.csv')
  70 if __name__=='__main__': run()
<<<END FILE work/normalize.py>>>
<<<FILE work/train.py (45 lines)>>>
   1 """Train pooled XGBoost matcher on teacher labels (with documented corrections); hash split train/val."""
   2 import pandas as pd, numpy as np, glob, json, hashlib, xgboost as xgb, os
   3 from sklearn.metrics import precision_recall_fscore_support
   4 from match import FEATS
   5 F=pd.read_pickle('work/cache/features.pkl')
   6 labs=[]
   7 done={f.split('/')[-2] for f in glob.glob('work/adl/runs/*/labels_final.csv')}
   8 files=sorted(glob.glob('work/adl/runs/*/labels_final.csv'))+[f for f in sorted(glob.glob('work/adl/runs/*/seed_labels.csv')) if f.split('/')[-2] not in done]
   9 for f in files:
  10     l=pd.read_csv(f)[['id1','id2','label']]; labs.append(l); print(f,len(l),l.label.sum())
  11 L=pd.concat(labs).drop_duplicates(['id1','id2'])
  12 L['label']=L.label.astype(str).str.upper().eq('TRUE').astype(int)
  13 # canonical direction as in candidates
  14 key=lambda a,b:tuple(sorted((a,b)))
  15 Fk=F.set_index(['id1','id2'])
  16 rows=[]
  17 for a,b,y in zip(L.id1,L.id2,L.label):
  18     if (a,b) in Fk.index: rows.append((a,b,y))
  19     elif (b,a) in Fk.index: rows.append((b,a,y))
  20 L2=pd.DataFrame(rows,columns=['id1','id2','label']); print('labels in candidates',len(L2),'of',len(L))
  21 D=L2.merge(F,on=['id1','id2'])
  22 # correction: teacher rejects same-paper pairs over OpenAlex type (article vs inproceedings) or online-first year
  23 strong=((D.t_ratio>0.9)|(D.t_colon==1))&(D.a_tok>0.7)&((D.y_diff<=1)|((D.y_diff<=2)&(D.eq_volume==1)))&(D[['eq_volume','eq_issue','eq_first_page']]!=0).all(1)
  24 D['label_raw']=D.label; D.loc[strong&(D.label==0),'label']=1
  25 print('relabelled to 1:',int((D.label!=D.label_raw).sum()))
  26 D['val']=[int(hashlib.md5(f'{a}|{b}'.encode()).hexdigest(),16)%4==0 for a,b in zip(D.id1,D.id2)]
  27 D[['id1','id2','label','label_raw','val']].to_csv('work/cache/labels_used.csv',index=False)
  28 FE=FEATS+['p_dc','p_do','p_co']
  29 def X(d):
  30     x=d[FEATS].copy(); x['p_dc']=(d.pair=='dblp|crossref').astype(int); x['p_do']=(d.pair=='dblp|open_alex').astype(int); x['p_co']=(d.pair=='crossref|open_alex').astype(int); return x.values
  31 tr=D[~D.val]; va=D[D.val]
  32 m=xgb.XGBClassifier(n_estimators=300,max_depth=4,learning_rate=0.05,subsample=0.9,colsample_bytree=0.8)
  33 m.fit(X(tr),tr.label)
  34 p=m.predict_proba(X(va))[:,1]
  35 best=None
  36 for t in np.arange(0.2,0.85,0.05):
  37     pr,rc,f1,_=precision_recall_fscore_support(va.label,p>=t,average='binary',zero_division=0)
  38     print(f'thr {t:.2f} P {pr:.3f} R {rc:.3f} F1 {f1:.3f}')
  39     if best is None or f1>best[1]+1e-9 or (abs(f1-best[1])<1e-9 and abs(t-0.5)<abs(best[0]-0.5)): best=(t,f1)
  40 for pp,g in va.assign(p=p).groupby('pair'):
  41     pr,rc,f1,_=precision_recall_fscore_support(g.label,g.p>=best[0],average='binary',zero_division=0); print(pp,len(g),f'P {pr:.3f} R {rc:.3f} F1 {f1:.3f}')
  42 # final model on all labels
  43 m.fit(X(D),D.label); m.save_model('work/cache/model_pooled.json')
  44 json.dump({'thr':float(best[0]),'feats':FE},open('work/cache/model_pooled.json.thr','w'))
  45 print('thr',best)
<<<END FILE work/train.py>>>
<<<FILE work/report_template.md (68 lines)>>>
   1 # Papers integration — method report
   2 
   3 Sources: crossref (60,749), dblp (60,591), open_alex (60,719). Pipeline scripts in `work/`, entrypoint `work/rebuild.sh`
   4 (normalize → blocking → features → match → cluster → fuse). Training (`work/train.py`) is run offline; the saved model
   5 `work/cache/model_pooled.json` is used by rebuild.
   6 
   7 ## Schema matching
   8 Rule-based, by meaning and verified on sample values (`work/normalize.py`, `MAP`). All source columns that carry a target
   9 attribute are mapped (score 1.0). Not mapped: crossref `publisher_name`, `abstract_text`; open_alex `topic_terms`
  10 (no target attribute). dblp has no reference/citation counts.
  11 
  12 ## Normalization
  13 - `'None'`/null/empty → empty cell; whitespace collapsed; integers without `.0` (dblp pages were floats).
  14 - type: kept the source value when it is in the target enum (all observed values are).
  15 - title: dblp trailing period removed; HTML entities (`&amp;`) unescaped. Markup (MathML) kept as in source.
  16 - authors: JSON list, leading spaces stripped (crossref), dblp homonym suffixes (` 0001`) removed.
  17 - journal: HTML entities unescaped; dblp abbreviations kept (they are only used as fallback in fusion).
  18 - volume/issue/pages: en-dash → hyphen; strings otherwise unchanged.
  19 
  20 ## Blocking
  21 Per source pair (dblp–crossref, dblp–open_alex, crossref–open_alex), union of
  22 (a) OpenAI text-embedding-3-small (256-d; title+authors+venue+year) exact cosine kNN, k=10 in both directions,
  23 (b) char-3gram TF-IDF title kNN, k=10 both directions, (c) exact normalized title key (blocks ≤5).
  24 ≈4.93M candidate pairs (~1.64M per pair, reduction ratio ≈99.95%). Exact-title pairs missed by the embedding kNN: 1/1/17,
  25 all recovered by TF-IDF. Inspection of singleton records' top candidates showed genuinely unrelated papers.
  26 
  27 ## Matching
  28 Features (`work/features.py`): title ratio/token-set/partial/length-ratio/exact/prefix, colon-prefix (subtitle dropped)
  29 flags, author token overlap / last-name overlap / fuzzy full-name string, year diff, venue similarity, volume/issue/page
  30 equality (missing = −1), type flags, embedding cosine, per-record rank features. Title/author folding removes markup,
  31 "RETRACTED ARTICLE:" prefix, diacritics and unicode hyphens.
  32 
  33 Labels: the harness LLM teacher, 1,500 dblp–open_alex pairs (375 pos) plus 100 seed labels each for dblp–crossref and
  34 crossref–open_alex (the latter two full runs timed out in the harness). LABELS_EXTRA
  35 **Teacher bias found and corrected**: the teacher rejected ~670 pairs that are the same publication but where OpenAlex
  36 types a conference paper as `article`, or reports the online-first year (same volume/pages), or drops the subtitle.
  37 Correction rule (documented in `train.py`): teacher-negative pairs with (title ratio > 0.9 or colon-prefix title) AND
  38 author-token overlap > 0.7 AND year diff ≤ 1 AND no conflict on volume/issue/first page → relabelled positive.
  39 These corrected labels are my own judgment, not ground truth.
  40 
  41 Model: one pooled XGBoost (300 trees, depth 4) with source-pair indicators; hash split 75/25 train/validation;
  42 threshold chosen on validation. VAL_RESULTS Validation is optimistic (teacher-surfaced pairs, and the relabel rule
  43 is feature-defined). Post-model veto: if both author lists are present and clearly disagree (token overlap < 0.25 and fuzzy
  44 string < 0.5) the pair is rejected (fixed truncated-dblp-title false positives like "Quantum (").
  45 
  46 ## Clustering
  47 Greedy, source-constrained union: positive edges in descending score; two clusters merge only if they share no source
  48 (each source holds one record per publication; within-source near-duplicates have distinct DOIs and are separate
  49 entities). Correspondences = accepted edges (merging edges plus positive edges inside the final cluster).
  50 CLUSTER_STATS
  51 
  52 ## Fusion
  53 Per attribute vote over normalized comparison keys among cluster members, deterministic source-priority tie-break;
  54 provenance in `fusion/provenance.csv`.
  55 - type: vote, tie dblp > crossref > open_alex (OpenAlex labels proceedings papers `article`).
  56 - title: vote on folded title; a title that is a strict prefix of another member's (dropped subtitle/truncation) supports
  57   the longer one; tie open_alex > crossref > dblp.
  58 - authors: vote on order-free folded name sets; tie crossref > dblp > open_alex; `|`-separated.
  59 - publication_year: vote, tie crossref > dblp > open_alex (crossref and dblp agree 99%; OpenAlex often gives online year).
  60 - journal: crossref/open_alex vote (full names), dblp abbreviation only as fallback.
  61 - volume/issue/pages: vote, tie crossref > open_alex > dblp.
  62 - referenced_works_count / cited_by_count: open_alex (target names follow OpenAlex), crossref as fallback.
  63 
  64 ## Known weaknesses
  65 - Teacher labels for dblp–crossref and crossref–open_alex are few; the pooled model transfers from dblp–open_alex.
  66 - Within-source duplicate records: only the highest-scoring one joins a cluster; the choice may be wrong.
  67 - Fusion source preferences (year, counts, title variants) are assumptions, not validated against ground truth.
  68 - Retracted papers: the crossref "RETRACTED ARTICLE:" title can win when only crossref+open_alex disagree.
<<<END FILE work/report_template.md>>>
<<<FILE submission/report.md (70 lines)>>>
   1 # Papers integration — method report
   2 
   3 Sources: crossref (60,749), dblp (60,591), open_alex (60,719). Pipeline scripts in `work/`, entrypoint `work/rebuild.sh`
   4 (normalize → blocking → features → match → cluster → fuse). Training (`work/train.py`) is run offline; the saved model
   5 `work/cache/model_pooled.json` is used by rebuild.
   6 
   7 ## Schema matching
   8 Rule-based, by meaning and verified on sample values (`work/normalize.py`, `MAP`). All source columns that carry a target
   9 attribute are mapped (score 1.0). Not mapped: crossref `publisher_name`, `abstract_text`; open_alex `topic_terms`
  10 (no target attribute). dblp has no reference/citation counts.
  11 
  12 ## Normalization
  13 - `'None'`/null/empty → empty cell; whitespace collapsed; integers without `.0` (dblp pages were floats).
  14 - type: kept the source value when it is in the target enum (all observed values are).
  15 - title: dblp trailing period removed; HTML entities (`&amp;`) unescaped. Markup (MathML) kept as in source.
  16 - authors: JSON list, leading spaces stripped (crossref), dblp homonym suffixes (` 0001`) removed.
  17 - journal: HTML entities unescaped; dblp abbreviations kept (they are only used as fallback in fusion).
  18 - volume/issue/pages: en-dash → hyphen; strings otherwise unchanged.
  19 
  20 ## Blocking
  21 Per source pair (dblp–crossref, dblp–open_alex, crossref–open_alex), union of
  22 (a) OpenAI text-embedding-3-small (256-d; title+authors+venue+year) exact cosine kNN, k=10 in both directions,
  23 (b) char-3gram TF-IDF title kNN, k=10 both directions, (c) exact normalized title key (blocks ≤5).
  24 ≈4.93M candidate pairs (~1.64M per pair, reduction ratio ≈99.95%). Exact-title pairs missed by the embedding kNN: 1/1/17,
  25 all recovered by TF-IDF. Inspection of singleton records' top candidates showed genuinely unrelated papers.
  26 
  27 ## Matching
  28 Features (`work/features.py`): title ratio/token-set/partial/length-ratio/exact/prefix, colon-prefix (subtitle dropped)
  29 flags, author token overlap / last-name overlap / fuzzy full-name string, year diff, venue similarity, volume/issue/page
  30 equality (missing = −1), type flags, embedding cosine, per-record rank features. Title/author folding removes markup,
  31 "RETRACTED ARTICLE:" prefix, diacritics and unicode hyphens.
  32 
  33 Labels: the harness LLM teacher, 1,500 dblp–open_alex pairs (375 pos) plus 100 seed labels each for dblp–crossref and
  34 crossref–open_alex (the latter two full runs timed out in the harness). A further dblp–crossref run (800 pairs, 200 pos) completed. In total 2,413 teacher labels, 2,281 inside my candidate set.
  35 **Teacher bias found and corrected**: the teacher rejected 773 pairs that are the same publication but where OpenAlex
  36 types a conference paper as `article`, or reports the online-first year (same volume/pages), or drops the subtitle.
  37 Correction rule (documented in `train.py`): teacher-negative pairs with (title ratio > 0.9 or colon-prefix title) AND
  38 author-token overlap > 0.7 AND (year diff ≤ 1, or ≤ 2 with equal volume) AND no conflict on volume/issue/first page → relabelled positive.
  39 These corrected labels are my own judgment, not ground truth.
  40 
  41 Model: one pooled XGBoost (300 trees, depth 4) with source-pair indicators; hash split 75/25 train/validation;
  42 threshold chosen on validation. Validation (25% hash split, 570 pairs): threshold 0.60, P 0.988 / R 1.000 / F1 0.996 (dblp–open_alex P 0.992 R 1.0; dblp–crossref P 0.987 R 1.0; crossref–open_alex 20 pairs, all correct). Validation is optimistic (teacher-surfaced pairs, and the relabel rule
  43 is feature-defined). Post-model veto: if both author lists are present and clearly disagree (token overlap < 0.25 and fuzzy
  44 string < 0.5) the pair is rejected (fixed truncated-dblp-title false positives like "Quantum (").
  45 
  46 ## Clustering
  47 Greedy, source-constrained union: positive edges in descending score; two clusters merge only if they share no source
  48 (each source holds one record per publication; within-source near-duplicates have distinct DOIs and are separate
  49 entities). Correspondences = accepted edges (merging edges plus positive edges inside the final cluster).
  50 Result: 76,699 entities — 49,779 three-source, 5,069 dblp+open_alex, 718 crossref+open_alex, 15 crossref+dblp, and
  51 21,118 singletons (crossref 10,237, dblp 5,728, open_alex 5,153). Positive pairwise decisions: 155,400; accepted edges (correspondences.csv)
  52 154,812; the rest were rejected by the one-record-per-source constraint (mostly within-source duplicate records).
  53 
  54 ## Fusion
  55 Per attribute vote over normalized comparison keys among cluster members, deterministic source-priority tie-break;
  56 provenance in `fusion/provenance.csv`.
  57 - type: vote, tie dblp > crossref > open_alex (OpenAlex labels proceedings papers `article`).
  58 - title: vote on folded title; a title that is a strict prefix of another member's (dropped subtitle/truncation) supports
  59   the longer one; tie open_alex > crossref > dblp.
  60 - authors: vote on order-free folded name sets; tie crossref > dblp > open_alex; `|`-separated.
  61 - publication_year: vote, tie crossref > dblp > open_alex (crossref and dblp agree 99%; OpenAlex often gives online year).
  62 - journal: crossref/open_alex vote (full names), dblp abbreviation only as fallback.
  63 - volume/issue/pages: vote, tie crossref > open_alex > dblp.
  64 - referenced_works_count / cited_by_count: open_alex (target names follow OpenAlex), crossref as fallback.
  65 
  66 ## Known weaknesses
  67 - Teacher labels for dblp–crossref and crossref–open_alex are few; the pooled model transfers from dblp–open_alex.
  68 - Within-source duplicate records: only the highest-scoring one joins a cluster; the choice may be wrong.
  69 - Fusion source preferences (year, counts, title variants) are assumptions, not validated against ground truth.
  70 - Retracted papers: the crossref "RETRACTED ARTICLE:" title can win when only crossref+open_alex disagree.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (32 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 crossref,work_type,target,type,1.0
   3 crossref,title_text,target,title,1.0
   4 crossref,contributor_names,target,authors,1.0
   5 crossref,issued_year,target,publication_year,1.0
   6 crossref,container_title,target,journal,1.0
   7 crossref,volume_id,target,volume,1.0
   8 crossref,issue_id,target,issue,1.0
   9 crossref,page_first,target,first_page,1.0
  10 crossref,page_last,target,last_page,1.0
  11 crossref,reference_total,target,referenced_works_count,1.0
  12 crossref,cited_total,target,cited_by_count,1.0
  13 dblp,entry_type,target,type,1.0
  14 dblp,publication_title,target,title,1.0
  15 dblp,author_list,target,authors,1.0
  16 dblp,pub_year,target,publication_year,1.0
  17 dblp,venue_name,target,journal,1.0
  18 dblp,volume_no,target,volume,1.0
  19 dblp,issue_no,target,issue,1.0
  20 dblp,page_start,target,first_page,1.0
  21 dblp,page_finish,target,last_page,1.0
  22 open_alex,work_kind,target,type,1.0
  23 open_alex,display_title,target,title,1.0
  24 open_alex,authors_list,target,authors,1.0
  25 open_alex,year_published,target,publication_year,1.0
  26 open_alex,source_name,target,journal,1.0
  27 open_alex,volume_tag,target,volume,1.0
  28 open_alex,issue_tag,target,issue,1.0
  29 open_alex,start_page,target,first_page,1.0
  30 open_alex,end_page,target,last_page,1.0
  31 open_alex,refs_count,target,referenced_works_count,1.0
  32 open_alex,citations_count,target,cited_by_count,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/crossref_open_alex.log (38 lines)>>>
   1 labeling request 40447aa22603 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL timed out after 7200s (spend below is from its checkpoint)
   4 {
   5  "id": "40447aa22603",
   6  "ok": false,
   7  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_open_alex_b-40447aa22603/left_full.npy",
  15    "n_rows": 60749,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/open_alex.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_open_alex_b-40447aa22603/right_full.npy",
  21    "n_rows": 60719,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.034647,
  26  "note": "this failure was not caused by your request, but the refund cap (3/episode) is already spent, so the invocation slot stays consumed",
  27  "invocation": 3,
  28  "quota": {
  29   "invocations_used": 2,
  30   "invocations_left": 10,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 3,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.3461,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 14.6539
  37  }
  38 }
<<<END FILE work/adl/crossref_open_alex.log>>>
<<<FILE work/adl/dblp_crossref.log (38 lines)>>>
   1 labeling request bc89483d471f submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL timed out after 7200s (spend below is from its checkpoint)
   4 {
   5  "id": "bc89483d471f",
   6  "ok": false,
   7  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/dblp.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_b-bc89483d471f/left_full.npy",
  15    "n_rows": 60591,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_b-bc89483d471f/right_full.npy",
  21    "n_rows": 60749,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.027006,
  26  "quota_refunded": true,
  27  "invocation": 2,
  28  "quota": {
  29   "invocations_used": 2,
  30   "invocations_left": 10,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 3,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.3115,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 14.6885
  37  }
  38 }
<<<END FILE work/adl/dblp_crossref.log>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 3,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.5045,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.4955
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/27fd03c3cc63.json (33 lines)>>>
   1 {
   2  "id": "27fd03c3cc63",
   3  "left_csv": "work/lab/dblp.csv",
   4  "right_csv": "work/lab/crossref.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "crossref.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "venue": "venue",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "type"
  18  },
  19  "right_schema_map": {
  20   "id": "id",
  21   "title": "title",
  22   "authors": "authors",
  23   "year": "year",
  24   "venue": "venue",
  25   "volume": "volume",
  26   "issue": "issue",
  27   "pages": "pages",
  28   "type": "type"
  29  },
  30  "target_size": 1500,
  31  "target_positives": 400,
  32  "run_name": "dblp_crossref"
  33 }
<<<END FILE work/adl/requests/27fd03c3cc63.json>>>
<<<FILE work/adl/requests/3f343614628c.json (33 lines)>>>
   1 {
   2  "id": "3f343614628c",
   3  "left_csv": "work/lab/crossref.csv",
   4  "right_csv": "work/lab/open_alex.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "crossref.npy",
   7  "right_emb": "open_alex.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "venue": "venue",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "type"
  18  },
  19  "right_schema_map": {
  20   "id": "id",
  21   "title": "title",
  22   "authors": "authors",
  23   "year": "year",
  24   "venue": "venue",
  25   "volume": "volume",
  26   "issue": "issue",
  27   "pages": "pages",
  28   "type": "type"
  29  },
  30  "target_size": 1500,
  31  "target_positives": 400,
  32  "run_name": "crossref_open_alex"
  33 }
<<<END FILE work/adl/requests/3f343614628c.json>>>
<<<FILE work/adl/requests/40447aa22603.json (33 lines)>>>
   1 {
   2  "id": "40447aa22603",
   3  "left_csv": "work/lab/crossref.csv",
   4  "right_csv": "work/lab/open_alex.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "crossref.npy",
   7  "right_emb": "open_alex.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "venue": "venue",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "type"
  18  },
  19  "right_schema_map": {
  20   "id": "id",
  21   "title": "title",
  22   "authors": "authors",
  23   "year": "year",
  24   "venue": "venue",
  25   "volume": "volume",
  26   "issue": "issue",
  27   "pages": "pages",
  28   "type": "type"
  29  },
  30  "target_size": 1500,
  31  "target_positives": 375,
  32  "run_name": "crossref_open_alex_b"
  33 }
<<<END FILE work/adl/requests/40447aa22603.json>>>
<<<FILE work/adl/requests/5d68797bb8a6.json (33 lines)>>>
   1 {
   2  "id": "5d68797bb8a6",
   3  "left_csv": "work/lab/dblp.csv",
   4  "right_csv": "work/lab/crossref.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "crossref.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "venue": "venue",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "type"
  18  },
  19  "right_schema_map": {
  20   "id": "id",
  21   "title": "title",
  22   "authors": "authors",
  23   "year": "year",
  24   "venue": "venue",
  25   "volume": "volume",
  26   "issue": "issue",
  27   "pages": "pages",
  28   "type": "type"
  29  },
  30  "target_size": 800,
  31  "target_positives": 200,
  32  "run_name": "dblp_crossref_c"
  33 }
<<<END FILE work/adl/requests/5d68797bb8a6.json>>>
<<<FILE work/adl/requests/7fd05182b01b.json (33 lines)>>>
   1 {
   2  "id": "7fd05182b01b",
   3  "left_csv": "work/lab/dblp.csv",
   4  "right_csv": "work/lab/open_alex.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "open_alex.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "venue": "venue",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "type"
  18  },
  19  "right_schema_map": {
  20   "id": "id",
  21   "title": "title",
  22   "authors": "authors",
  23   "year": "year",
  24   "venue": "venue",
  25   "volume": "volume",
  26   "issue": "issue",
  27   "pages": "pages",
  28   "type": "type"
  29  },
  30  "target_size": 1500,
  31  "target_positives": 400,
  32  "run_name": "dblp_open_alex"
  33 }
<<<END FILE work/adl/requests/7fd05182b01b.json>>>
<<<FILE work/adl/requests/bc89483d471f.json (33 lines)>>>
   1 {
   2  "id": "bc89483d471f",
   3  "left_csv": "work/lab/dblp.csv",
   4  "right_csv": "work/lab/crossref.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "crossref.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "venue": "venue",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "type"
  18  },
  19  "right_schema_map": {
  20   "id": "id",
  21   "title": "title",
  22   "authors": "authors",
  23   "year": "year",
  24   "venue": "venue",
  25   "volume": "volume",
  26   "issue": "issue",
  27   "pages": "pages",
  28   "type": "type"
  29  },
  30  "target_size": 1500,
  31  "target_positives": 375,
  32  "run_name": "dblp_crossref_b"
  33 }
<<<END FILE work/adl/requests/bc89483d471f.json>>>
<<<FILE work/adl/responses/27fd03c3cc63.json (39 lines)>>>
   1 {
   2  "id": "27fd03c3cc63",
   3  "ok": false,
   4  "error": "ADL exit -9: ",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/dblp.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-27fd03c3cc63/left_full.npy",
  12    "n_rows": 60591,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-27fd03c3cc63/right_full.npy",
  18    "n_rows": 60749,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.0,
  23  "clamped": {
  24   "target_positives": 375
  25  },
  26  "note": "target_positives clamped 400->375",
  27  "quota_refunded": true,
  28  "invocation": 1,
  29  "quota": {
  30   "invocations_used": 2,
  31   "invocations_left": 10,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 1,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.0,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 15.0
  38  }
  39 }
<<<END FILE work/adl/responses/27fd03c3cc63.json>>>
<<<FILE work/adl/responses/3f343614628c.json (39 lines)>>>
   1 {
   2  "id": "3f343614628c",
   3  "ok": false,
   4  "error": "ADL exit -9: ",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_open_alex-3f343614628c/left_full.npy",
  12    "n_rows": 60749,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/open_alex.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_open_alex-3f343614628c/right_full.npy",
  18    "n_rows": 60719,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.0,
  23  "clamped": {
  24   "target_positives": 375
  25  },
  26  "note": "target_positives clamped 400->375",
  27  "quota_refunded": true,
  28  "invocation": 2,
  29  "quota": {
  30   "invocations_used": 1,
  31   "invocations_left": 11,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 2,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.0,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 15.0
  38  }
  39 }
<<<END FILE work/adl/responses/3f343614628c.json>>>
<<<FILE work/adl/responses/40447aa22603.json (35 lines)>>>
   1 {
   2  "id": "40447aa22603",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_open_alex_b-40447aa22603/left_full.npy",
  12    "n_rows": 60749,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/open_alex.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_open_alex_b-40447aa22603/right_full.npy",
  18    "n_rows": 60719,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.034647,
  23  "note": "this failure was not caused by your request, but the refund cap (3/episode) is already spent, so the invocation slot stays consumed",
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.3461,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.6539
  34  }
  35 }
<<<END FILE work/adl/responses/40447aa22603.json>>>
<<<FILE work/adl/responses/5d68797bb8a6.json (55 lines)>>>
   1 {
   2  "id": "5d68797bb8a6",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_c-5d68797bb8a6/labels_final.csv",
   6  "n_labeled": 800,
   7  "n_positive": 200,
   8  "cost_usd": 0.1584492,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/dblp.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_c-5d68797bb8a6/left_full.npy",
  13    "n_rows": 60591,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_c-5d68797bb8a6/right_full.npy",
  19    "n_rows": 60749,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 60591,
  26   "n_left_kept": 55729,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.92
  29  },
  30  "label_composition": {
  31   "n_positives": 200,
  32   "agreement": {
  33    "venue": 0.2631578947368421,
  34    "title": 0.515,
  35    "authors": 0.6413043478260869,
  36    "issue": 0.7972972972972973,
  37    "volume": 0.8526315789473684,
  38    "type": 0.925,
  39    "year": 0.95,
  40    "pages": 1.0
  41   }
  42  },
  43  "note": "label composition (n=200 positives scored): attribute agreement venue 26%, title 52%, authors 64%, issue 80%, volume 85%, type 92%, year 95%, pages 100%",
  44  "invocation": 3,
  45  "quota": {
  46   "invocations_used": 3,
  47   "invocations_left": 9,
  48   "max_invocations": 12,
  49   "quota_refunds_used": 3,
  50   "max_quota_refunds": 3,
  51   "teacher_spend_usd": 0.5045,
  52   "max_teacher_usd": 15.0,
  53   "teacher_usd_left": 14.4955
  54  }
  55 }
<<<END FILE work/adl/responses/5d68797bb8a6.json>>>
<<<FILE work/adl/responses/bc89483d471f.json (35 lines)>>>
   1 {
   2  "id": "bc89483d471f",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/dblp.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_b-bc89483d471f/left_full.npy",
  12    "n_rows": 60591,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/lab/crossref.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref_b-bc89483d471f/right_full.npy",
  18    "n_rows": 60749,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.027006,
  23  "quota_refunded": true,
  24  "invocation": 2,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.3115,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.6885
  34  }
  35 }
<<<END FILE work/adl/responses/bc89483d471f.json>>>
<<<FILE work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same publication of a paper, as it appeared in one venue on one occasion; a paper published again elsewhere, such as a conference paper and its later journal version, is a separate publication.
<<<END FILE work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt>>>
<<<FILE work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "title", "authors": "authors", "year": "year", "venue": "venue", "volume": "volume", "issue": "issue", "pages": "pages", "type": "type"}
<<<END FILE work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json>>>
<<<FILE work/adl/runs/crossref_open_alex-3f343614628c/run_state.json (56 lines)>>>
   1 {
   2   "stage": "init",
   3   "left_rows": 57204,
   4   "right_rows": 60719,
   5   "left_query_rows": 57204,
   6   "right_index_rows": 60719,
   7   "embedding_dim": 256,
   8   "left_schema_map": {
   9     "id": "id",
  10     "title": "title",
  11     "authors": "authors",
  12     "year": "year",
  13     "venue": "venue",
  14     "volume": "volume",
  15     "issue": "issue",
  16     "pages": "pages",
  17     "type": "type"
  18   },
  19   "right_schema_map": {
  20     "id": "id",
  21     "title": "title",
  22     "authors": "authors",
  23     "year": "year",
  24     "venue": "venue",
  25     "volume": "volume",
  26     "issue": "issue",
  27     "pages": "pages",
  28     "type": "type"
  29   },
  30   "feature_fields": [
  31     "title",
  32     "brand",
  33     "description",
  34     "price",
  35     "priceCurrency",
  36     "authors",
  37     "year",
  38     "venue",
  39     "volume",
  40     "issue",
  41     "pages",
  42     "type"
  43   ],
  44   "strict_schema": false,
  45   "token_usage": {
  46     "prompt_tokens": 0,
  47     "completion_tokens": 0,
  48     "total_tokens": 0,
  49     "seed_prompt_tokens": 0,
  50     "seed_completion_tokens": 0,
  51     "seed_total_tokens": 0,
  52     "active_prompt_tokens": 0,
  53     "active_completion_tokens": 0,
  54     "active_total_tokens": 0
  55   }
  56 }
<<<END FILE work/adl/runs/crossref_open_alex-3f343614628c/run_state.json>>>
<<<FILE work/adl/runs/crossref_open_alex_b-40447aa22603/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 430,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 41,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 130059,
  13     "completion_tokens": 58708,
  14     "total_tokens": 188767,
  15     "seed_prompt_tokens": 130059,
  16     "seed_completion_tokens": 58708,
  17     "seed_total_tokens": 188767,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/crossref_open_alex_b-40447aa22603/run_state.json>>>
<<<FILE work/adl/runs/dblp_crossref-27fd03c3cc63/run_state.json (56 lines)>>>
   1 {
   2   "stage": "init",
   3   "left_rows": 55729,
   4   "right_rows": 60749,
   5   "left_query_rows": 55729,
   6   "right_index_rows": 60749,
   7   "embedding_dim": 256,
   8   "left_schema_map": {
   9     "id": "id",
  10     "title": "title",
  11     "authors": "authors",
  12     "year": "year",
  13     "venue": "venue",
  14     "volume": "volume",
  15     "issue": "issue",
  16     "pages": "pages",
  17     "type": "type"
  18   },
  19   "right_schema_map": {
  20     "id": "id",
  21     "title": "title",
  22     "authors": "authors",
  23     "year": "year",
  24     "venue": "venue",
  25     "volume": "volume",
  26     "issue": "issue",
  27     "pages": "pages",
  28     "type": "type"
  29   },
  30   "feature_fields": [
  31     "title",
  32     "brand",
  33     "description",
  34     "price",
  35     "priceCurrency",
  36     "authors",
  37     "year",
  38     "venue",
  39     "volume",
  40     "issue",
  41     "pages",
  42     "type"
  43   ],
  44   "strict_schema": false,
  45   "token_usage": {
  46     "prompt_tokens": 0,
  47     "completion_tokens": 0,
  48     "total_tokens": 0,
  49     "seed_prompt_tokens": 0,
  50     "seed_completion_tokens": 0,
  51     "seed_total_tokens": 0,
  52     "active_prompt_tokens": 0,
  53     "active_completion_tokens": 0,
  54     "active_total_tokens": 0
  55   }
  56 }
<<<END FILE work/adl/runs/dblp_crossref-27fd03c3cc63/run_state.json>>>
<<<FILE work/adl/runs/dblp_crossref_b-bc89483d471f/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 340,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 36,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 104476,
  13     "completion_tokens": 44211,
  14     "total_tokens": 148687,
  15     "seed_prompt_tokens": 104476,
  16     "seed_completion_tokens": 44211,
  17     "seed_total_tokens": 148687,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/dblp_crossref_b-bc89483d471f/run_state.json>>>
<<<FILE work/adl/runs/dblp_crossref_c-5d68797bb8a6/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 800,
   4   "final_pos": 200,
   5   "final_neg": 600,
   6   "token_usage": {
   7     "prompt_tokens": 416282,
   8     "completion_tokens": 357749,
   9     "total_tokens": 774031,
  10     "seed_prompt_tokens": 109699,
  11     "seed_completion_tokens": 48232,
  12     "seed_total_tokens": 157931,
  13     "active_prompt_tokens": 306583,
  14     "active_completion_tokens": 309517,
  15     "active_total_tokens": 616100
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 416282,
  21     "completion_tokens": 357749,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/dblp_crossref_c-5d68797bb8a6/run_state.json>>>
<<<FILE work/adl/runs/dblp_crossref_c-5d68797bb8a6/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 800,
   6   "final_pos": 200,
   7   "final_neg": 600,
   8   "target_total": 800,
   9   "target_pos": 200,
  10   "target_neg": 600,
  11   "faiss": {
  12     "faiss_queries": 55729,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 1114580,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 1114580,
  22     "unique_pairs_after_cap": 1114580,
  23     "source_pair_dedup_before": 1114580,
  24     "source_pair_dedup_after": 1114580,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 416282,
  31     "completion_tokens": 357749,
  32     "total_tokens": 774031,
  33     "seed_prompt_tokens": 109699,
  34     "seed_completion_tokens": 48232,
  35     "seed_total_tokens": 157931,
  36     "active_prompt_tokens": 306583,
  37     "active_completion_tokens": 309517,
  38     "active_total_tokens": 616100
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 416282,
  44     "completion_tokens": 357749,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/dblp_crossref_c-5d68797bb8a6/summary.json>>>
<<<FILE work/adl/runs/dblp_open_alex-7fd05182b01b/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 722902,
   8     "completion_tokens": 654429,
   9     "total_tokens": 1377331,
  10     "seed_prompt_tokens": 127255,
  11     "seed_completion_tokens": 56627,
  12     "seed_total_tokens": 183882,
  13     "active_prompt_tokens": 595647,
  14     "active_completion_tokens": 597802,
  15     "active_total_tokens": 1193449
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 722902,
  21     "completion_tokens": 654429,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/dblp_open_alex-7fd05182b01b/run_state.json>>>
<<<FILE work/adl/runs/dblp_open_alex-7fd05182b01b/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 375,
   7   "final_neg": 1125,
   8   "target_total": 1500,
   9   "target_pos": 375,
  10   "target_neg": 1125,
  11   "faiss": {
  12     "faiss_queries": 56486,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 1129720,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 1129720,
  22     "unique_pairs_after_cap": 1129720,
  23     "source_pair_dedup_before": 1129720,
  24     "source_pair_dedup_after": 1129720,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 722902,
  31     "completion_tokens": 654429,
  32     "total_tokens": 1377331,
  33     "seed_prompt_tokens": 127255,
  34     "seed_completion_tokens": 56627,
  35     "seed_total_tokens": 183882,
  36     "active_prompt_tokens": 595647,
  37     "active_completion_tokens": 597802,
  38     "active_total_tokens": 1193449
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 722902,
  44     "completion_tokens": 654429,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/dblp_open_alex-7fd05182b01b/summary.json>>>
<<<FILE work/cache/model_pooled.json.thr (1 line)>>>
   1 {"thr": 0.5999999999999999, "feats": ["t_ratio", "t_tset", "t_partial", "t_lenratio", "t_exact", "t_prefix", "t_colon", "t_colon2", "a_tok", "a_str", "a_ov", "a_jac", "a_first", "a_ndiff", "a_miss", "y_diff", "v_sim", "eq_volume", "eq_issue", "eq_first_page", "eq_last_page", "type_eq", "type_a_inproc", "type_b_inproc", "emb_cos", "rk1_emb_cos", "rk2_emb_cos", "rk1_t_ratio", "rk2_t_ratio", "p_dc", "p_do", "p_co"]}
<<<END FILE work/cache/model_pooled.json.thr>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795720637.5315456, "out": "crossref.npy", "n": 60749, "tokens": 2577320, "cost_usd": 0.051546}
   2 {"ts": 1795720638.0149765, "out": "dblp.npy", "n": 60591, "tokens": 2664010, "cost_usd": 0.05328}
   3 {"ts": 1795720639.0626943, "out": "open_alex.npy", "n": 60719, "tokens": 2590170, "cost_usd": 0.051803}
<<<END FILE work/embed_cost.jsonl>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 137,918,710 bytes; CSV, 4,925,829 data rows; header: id1,id2
submission/correspondences.csv: 7,254,706 bytes; CSV, 154,812 data rows; header: id1,id2,score
submission/fused.csv: 16,340,261 bytes; CSV, 76,699 data rows; header: _id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/fusion/provenance.csv: 33,720,721 bytes; CSV, 740,479 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 186,702,484 bytes; CSV, 4,925,829 data rows; header: id1,id2,score,decision
submission/membership.csv: 5,462,626 bytes; CSV, 182,059 data rows; header: record_id,source,cluster_id
submission/normalization/crossref.csv: 14,321,715 bytes; the same bytes as work/norm/crossref.csv (shown once)
submission/normalization/dblp.csv: 13,243,868 bytes; the same bytes as work/norm/dblp.csv (shown once)
submission/normalization/open_alex.csv: 14,411,731 bytes; the same bytes as work/norm/open_alex.csv (shown once)
work/adl/dblp_crossref_c.log: 2,860 bytes; text, 60 lines
work/adl/dblp_open_alex.log: 2,961 bytes; text, 63 lines
work/adl/responses/7fd05182b01b.json: 2,009 bytes; JSON object of 14 keys, the first key "id", values boolean / null / number / object / string
work/adl/runs/crossref_open_alex-3f343614628c/left_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/crossref_open_alex-3f343614628c/prefiltered_left.csv: 11,967,853 bytes; CSV, 57,204 data rows; header: id,title,authors,year,venue,volume,issue,pages,type
work/adl/runs/crossref_open_alex-3f343614628c/prefiltered_left.npy: 58,577,024 bytes; binary (.npy), not opened
work/adl/runs/crossref_open_alex-3f343614628c/right_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/crossref_open_alex-3f343614628c/right_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/crossref_open_alex_b-40447aa22603/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt (shown once)
work/adl/runs/crossref_open_alex_b-40447aa22603/faiss_candidates.csv: 74,962,934 bytes; CSV, 1,144,080 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/crossref_open_alex_b-40447aa22603/left_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/crossref_open_alex_b-40447aa22603/left_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/crossref_open_alex_b-40447aa22603/prefiltered_left.csv: 11,967,853 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/prefiltered_left.csv (shown once)
work/adl/runs/crossref_open_alex_b-40447aa22603/prefiltered_left.npy: 58,577,024 bytes; binary (.npy), not opened
work/adl/runs/crossref_open_alex_b-40447aa22603/right_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/crossref_open_alex_b-40447aa22603/right_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/crossref_open_alex_b-40447aa22603/seed_labels.csv: 7,879 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/crossref_open_alex_b-40447aa22603/seed_labels_internal.csv: 4,769 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/dblp_crossref-27fd03c3cc63/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt (shown once)
work/adl/runs/dblp_crossref-27fd03c3cc63/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-27fd03c3cc63/left_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref-27fd03c3cc63/prefiltered_left.csv: 10,935,584 bytes; CSV, 55,729 data rows; header: id,title,authors,year,venue,volume,issue,pages,type
work/adl/runs/dblp_crossref-27fd03c3cc63/prefiltered_left.npy: 57,066,624 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-27fd03c3cc63/right_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-27fd03c3cc63/right_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref_b-bc89483d471f/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt (shown once)
work/adl/runs/dblp_crossref_b-bc89483d471f/faiss_candidates.csv: 67,502,994 bytes; CSV, 1,114,580 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/dblp_crossref_b-bc89483d471f/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref_b-bc89483d471f/left_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref_b-bc89483d471f/prefiltered_left.csv: 10,935,584 bytes; the same bytes as work/adl/runs/dblp_crossref-27fd03c3cc63/prefiltered_left.csv (shown once)
work/adl/runs/dblp_crossref_b-bc89483d471f/prefiltered_left.npy: 57,066,624 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref_b-bc89483d471f/right_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref_b-bc89483d471f/right_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref_b-bc89483d471f/seed_labels.csv: 7,381 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/dblp_crossref_b-bc89483d471f/seed_labels_internal.csv: 4,771 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/dblp_crossref_c-5d68797bb8a6/active_labels_latest.csv: 119,959 bytes; CSV, 1,124 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/dblp_crossref_c-5d68797bb8a6/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt (shown once)
work/adl/runs/dblp_crossref_c-5d68797bb8a6/faiss_candidates.csv: 67,502,994 bytes; the same bytes as work/adl/runs/dblp_crossref_b-bc89483d471f/faiss_candidates.csv (shown once)
work/adl/runs/dblp_crossref_c-5d68797bb8a6/labels_final.csv: 84,960 bytes; CSV, 800 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/dblp_crossref_c-5d68797bb8a6/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref_c-5d68797bb8a6/left_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref_c-5d68797bb8a6/prefiltered_left.csv: 10,935,584 bytes; the same bytes as work/adl/runs/dblp_crossref-27fd03c3cc63/prefiltered_left.csv (shown once)
work/adl/runs/dblp_crossref_c-5d68797bb8a6/prefiltered_left.npy: 57,066,624 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref_c-5d68797bb8a6/right_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref_c-5d68797bb8a6/right_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref_c-5d68797bb8a6/seed_labels.csv: 7,383 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/dblp_crossref_c-5d68797bb8a6/seed_labels_internal.csv: 4,773 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/dblp_open_alex-7fd05182b01b/active_labels_latest.csv: 221,883 bytes; CSV, 2,032 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/dblp_open_alex-7fd05182b01b/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/entity_definition.txt (shown once)
work/adl/runs/dblp_open_alex-7fd05182b01b/faiss_candidates.csv: 69,519,352 bytes; CSV, 1,129,720 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/dblp_open_alex-7fd05182b01b/labels_final.csv: 163,681 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/dblp_open_alex-7fd05182b01b/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex-7fd05182b01b/left_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_open_alex-7fd05182b01b/prefiltered_left.csv: 11,078,836 bytes; CSV, 56,486 data rows; header: id,title,authors,year,venue,volume,issue,pages,type
work/adl/runs/dblp_open_alex-7fd05182b01b/prefiltered_left.npy: 57,841,792 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex-7fd05182b01b/right_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex-7fd05182b01b/right_schema_map.json: 158 bytes; the same bytes as work/adl/runs/crossref_open_alex-3f343614628c/left_schema_map.json (shown once)
work/adl/runs/dblp_open_alex-7fd05182b01b/seed_labels.csv: 7,488 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/dblp_open_alex-7fd05182b01b/seed_labels_internal.csv: 4,778 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/cache/candidates.pkl: 51,238,513 bytes; binary (.pkl), not opened
work/cache/features.pkl: 1,100,462,031 bytes; binary (.pkl), not opened
work/cache/labels_used.csv: 83,410 bytes; CSV, 2,281 data rows; header: id1,id2,label,label_raw,val
work/cache/membership.pkl: 6,030,855 bytes; binary (.pkl), not opened
work/cache/model_pooled.json: 338,888 bytes; JSON object of 2 keys, the first key "learner", values list / object
work/cache/scored.pkl: 135,003,851 bytes; binary (.pkl), not opened
work/emb/crossref.log: 5,506 bytes; text, 239 lines
work/emb/crossref.npy: 62,207,104 bytes; binary (.npy), not opened
work/emb/dblp.log: 5,479 bytes; text, 238 lines
work/emb/dblp.npy: 62,045,312 bytes; binary (.npy), not opened
work/emb/open_alex.log: 5,507 bytes; text, 239 lines
work/emb/open_alex.npy: 62,176,384 bytes; binary (.npy), not opened
work/lab/crossref.csv: 12,721,419 bytes; CSV, 60,749 data rows; header: id,title,authors,year,venue,volume,issue,pages,type
work/lab/dblp.csv: 11,832,673 bytes; CSV, 60,591 data rows; header: id,title,authors,year,venue,volume,issue,pages,type
work/lab/open_alex.csv: 12,789,260 bytes; CSV, 60,719 data rows; header: id,title,authors,year,venue,volume,issue,pages,type
work/norm/crossref.csv: 14,321,715 bytes; CSV, 60,749 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/norm/dblp.csv: 13,243,868 bytes; CSV, 60,591 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/norm/open_alex.csv: 14,411,731 bytes; CSV, 60,719 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count