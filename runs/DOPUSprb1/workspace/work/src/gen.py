import numpy as np
from prep import prepare, STOP
from pairs import block, features, FEATS
import xgboost as xgb, os
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
m=xgb.XGBClassifier(); m.load_model('../cache/pair_model.json')
out=[]
for i,j in cands:
    a,b=recs[i],recs[j]
    if a.src==b.src: continue
    f=features(a,b,S,strong,idf,STOP)
    if f['generic'] and not f['type_conf']:
        p=m.predict_proba(np.array([[f[c] for c in FEATS]]))[0,1]
        out.append((p,f['cos'],a.n['title'][:70],b.n['title'][:70]))
out.sort(reverse=True)
print(len(out))
for o in out[:40]: print('%.2f %.2f %s || %s'%o)
