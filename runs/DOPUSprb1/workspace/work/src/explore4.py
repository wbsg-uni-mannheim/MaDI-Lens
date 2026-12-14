import pickle, numpy as np, xgboost as xgb
from prep import prepare, STOP
from pairs import block, features
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
pickle.dump((cands,F),open('/tmp/pf.pkl','wb'))
FEATS=['cos','brand','flag_conf','oc_mis','line_diff','line_shared','wj','wdiff','same_src','uniq_min','uniq_max','num_min','model_eq']
def hard(f): return f['type_conf'] or f['brand']==-1 or f['cap']==1 or f['vram']==1 or f['chip']==1
idx=[k for k,f in enumerate(F) if not hard(f) and f['code'] in (2,-1)]
X=np.array([[F[k][c] for c in FEATS] for k in idx]); y=np.array([F[k]['code']==2 for k in idx]).astype(int)
from sklearn.model_selection import cross_val_predict
from sklearn.metrics import roc_auc_score
m=xgb.XGBClassifier(n_estimators=200,max_depth=3,learning_rate=0.05,subsample=0.8)
p=cross_val_predict(m,X,y,cv=5,method='predict_proba')[:,1]
print('AUC',roc_auc_score(y,p), 'n',len(y), y.mean())
for c in FEATS:
    k=FEATS.index(c); print(c, roc_auc_score(y,X[:,k]).round(3))
