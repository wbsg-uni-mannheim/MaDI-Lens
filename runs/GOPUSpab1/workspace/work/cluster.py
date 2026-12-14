"""Greedy source-constrained clustering: process match edges by descending score; merge two clusters only if
they share no source (each entity holds at most one record per source)."""
import pandas as pd, numpy as np, os
SRC=['crossref','dblp','open_alex']
S=pd.read_pickle('work/cache/scored.pkl')
E=S[S.decision==1].sort_values('score',ascending=False,kind='mergesort')
ids=[]
for s in SRC: ids+=pd.read_csv(f'work/norm/{s}.csv',dtype=str,usecols=['record_id']).record_id.tolist()
par={i:i for i in ids}; srcs={i:{i.rsplit('-',1)[0]} for i in ids}
def find(x):
    while par[x]!=x: par[x]=par[par[x]]; x=par[x]
    return x
acc=[]; rej=0
for a,b,sc in zip(E.id1,E.id2,E.score):
    ra,rb=find(a),find(b)
    if ra==rb: acc.append((a,b,sc)); continue
    if srcs[ra]&srcs[rb]: rej+=1; continue
    par[rb]=ra; srcs[ra]|=srcs[rb]; acc.append((a,b,sc))
C=pd.DataFrame(acc,columns=['id1','id2','score'])
root={i:find(i) for i in ids}
M=pd.DataFrame({'record_id':ids}); M['source']=M.record_id.str.rsplit('-',n=1).str[0]; M['root']=M.record_id.map(root)
cid={r:f'e{k:06d}' for k,r in enumerate(pd.unique(M.root))}
M['cluster_id']=M.root.map(cid)
M[['record_id','source','cluster_id']].to_pickle('work/cache/membership.pkl')
for name,df in [('correspondences.csv',C),('membership.csv',M[['record_id','source','cluster_id']])]:
    df.to_csv(f'submission/{name}.tmp',index=False); os.replace(f'submission/{name}.tmp',f'submission/{name}')
print('edges',len(E),'accepted',len(C),'rejected(conflict)',rej)
print(M.groupby('cluster_id').size().value_counts().sort_index())
print(M.groupby('cluster_id').source.apply(lambda x:'+'.join(sorted(x))).value_counts())
