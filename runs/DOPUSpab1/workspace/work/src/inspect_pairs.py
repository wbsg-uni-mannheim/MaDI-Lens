import sys; sys.path.insert(0,'work/src')
import pandas as pd, numpy as np
from common import *
S=pd.read_csv('submission/matching/scored_pairs.csv')
N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
cols=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page']
def show(df,n=8,seed=0):
    for _,r in df.sample(min(n,len(df)),random_state=seed).iterrows():
        print('--- %.3f'%r.score)
        for i in (r.id1,r.id2): print('  ',i, '|'.join(str(R.loc[i][c])[:55] for c in cols))
q=sys.argv[1]; n=int(sys.argv[2]) if len(sys.argv)>2 else 8
if q=='rej':
    C=pd.read_csv('submission/correspondences.csv'); k=set(zip(C.id1,C.id2))
    d=S[S.decision==1]; d=d[[ (a,b) not in k for a,b in zip(d.id1,d.id2)]]; print(len(d)); show(d,n)
elif q=='single':
    M=pd.read_csv('work/cache/membership.csv'); sz=M.groupby('cluster_id').size(); sg=set(M[M.cluster_id.isin(sz[sz==1].index)].record_id)
    d=S[S.id1.isin(sg)|S.id2.isin(sg)].sort_values('score').groupby('id1').tail(1); d=d[(d.id1.isin(sg))&(d.id2.isin(sg))]
    print(len(d)); print(pd.cut(d.score,[0,.01,.1,.3,.5,1]).value_counts().sort_index()); show(d[d.score>float(sys.argv[3])],n)
else:
    lo,hi=map(float,q.split(':')); d=S[(S.score>=lo)&(S.score<hi)]; print(len(d)); show(d,n)
