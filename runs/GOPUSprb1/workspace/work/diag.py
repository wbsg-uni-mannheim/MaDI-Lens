import pandas as pd, sys
v=pd.read_csv('labels_val.csv',dtype=str); v['y']=v.label.str.upper().isin(['1','TRUE'])
mem=pd.read_csv('../submission/membership.csv',dtype=str); w=dict(zip(mem.record_id,mem.cluster_id))
ps=pd.read_pickle('state/pair_scores.pkl'); S={}
for a,b,s in zip(ps.id1,ps.id2,ps.score): S[(a,b)]=s;S[(b,a)]=s
n={}
for i in range(1,5):
  for r in pd.read_pickle(f'norm/dataset_{i}.pkl').to_dict('records'): n[str(r['id'])]=r
v['same']=[w[a]==w[b] for a,b in zip(v.id1,v.id2)]; v['s']=[S.get((a,b),-1) for a,b in zip(v.id1,v.id2)]
print(pd.crosstab(v.y,v.same))
fn=v[v.y&~v.same]
print(fn.s.describe())
for r in fn.sample(min(15,len(fn)),random_state=int(sys.argv[1]) if len(sys.argv)>1 else 0).itertuples():
  a,b=n[r.id1],n[r.id2]
  print(f'{r.s:.2f} | {a["title"][:90]} || {b["title"][:90]}')
fp=v[~v.y&v.same]
print('FP')
for r in fp.head(15).itertuples():
  a,b=n[r.id1],n[r.id2]
  print(f'{r.s:.2f} | {a["title"][:90]} || {b["title"][:90]}')
