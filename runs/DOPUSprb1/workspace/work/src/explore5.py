import pickle, numpy as np, xgboost as xgb, random, sys
from prep import prepare
recs,E,strong,idf=prepare()
cands,F=pickle.load(open('/tmp/pf.pkl','rb'))
FEATS=['cos','brand','flag_conf','oc_mis','line_diff','line_shared','wj','wdiff','same_src','uniq_min','uniq_max','num_min','model_eq']
def hard(f): return f['type_conf'] or f['brand']==-1 or f['cap']==1 or f['vram']==1 or f['chip']==1
idx=[k for k,f in enumerate(F) if not hard(f) and f['code'] in (2,-1)]
X=np.array([[F[k][c] for c in FEATS] for k in idx]); y=np.array([F[k]['code']==2 for k in idx]).astype(int)
m=xgb.XGBClassifier(n_estimators=200,max_depth=3,learning_rate=0.05,subsample=0.8).fit(X,y)
U=[k for k,f in enumerate(F) if not hard(f) and f['code']==0]
P=m.predict_proba(np.array([[F[k][c] for c in FEATS] for k in U]))[:,1]
print(len(U), np.histogram(P,bins=10,range=(0,1))[0])
lo,hi=float(sys.argv[1]),float(sys.argv[2]); random.seed(0)
sel=[(U[t],P[t]) for t in range(len(U)) if lo<=P[t]<hi]
for k,p in random.sample(sel,min(25,len(sel))):
    i,j=cands[k]; a,b=recs[i],recs[j]
    print('%.2f cos=%.3f'%(p,F[k]['cos'])); print('    ',a.n['title'][:110]); print('    ',b.n['title'][:110])
