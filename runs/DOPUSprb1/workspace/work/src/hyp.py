import numpy as np, collections
from scipy.optimize import linear_sum_assignment
from prep import prepare, STOP
from pairs import block, features, hard
import run
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
sc=run.Scorer(recs,S,strong,idf)
res=sc.score_many(cands)
score={p:s for p,(s,_) in zip(cands,res)}
idx={s:[r.idx for r in recs if r.src==s] for s in ['dataset_1','dataset_2','dataset_3','dataset_4']}
A,B=idx['dataset_1'],idx['dataset_2']
M=np.zeros((len(A),len(B)))
pos={i:k for k,i in enumerate(A)}; posb={j:k for k,j in enumerate(B)}
for (i,j),s in score.items():
    if i in pos and j in posb: M[pos[i],posb[j]]=s
    elif j in pos and i in posb: M[pos[j],posb[i]]=s
r,c=linear_sum_assignment(-M)
v=M[r,c]
print('assigned',len(v),'hist',np.histogram(v,bins=[0,0.001,0.1,0.2,0.3,0.42,0.6,0.8,1.01])[0])
# for zero-score assignments, what's the best available ds2 for that ds1?
z=[(A[a],B[b]) for a,b,s in zip(r,c,v) if s<0.1]
import random; random.seed(0)
for i,j in random.sample(z,15):
    print(recs[i].n['title'][:70],' || ',recs[j].n['title'][:70])
print('=====')
z=[(A[a],B[b],s) for a,b,s in zip(r,c,v) if 0.001<=s<0.42]
for i,j,s in random.sample(z,30):
    print('%.2f'%s, recs[i].n['title'][:70],' || ',recs[j].n['title'][:70])
