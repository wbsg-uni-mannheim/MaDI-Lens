"""Train pooled XGBoost matcher on teacher labels (with documented corrections); hash split train/val."""
import pandas as pd, numpy as np, glob, json, hashlib, xgboost as xgb, os
from sklearn.metrics import precision_recall_fscore_support
from match import FEATS
F=pd.read_pickle('work/cache/features.pkl')
labs=[]
done={f.split('/')[-2] for f in glob.glob('work/adl/runs/*/labels_final.csv')}
files=sorted(glob.glob('work/adl/runs/*/labels_final.csv'))+[f for f in sorted(glob.glob('work/adl/runs/*/seed_labels.csv')) if f.split('/')[-2] not in done]
for f in files:
    l=pd.read_csv(f)[['id1','id2','label']]; labs.append(l); print(f,len(l),l.label.sum())
L=pd.concat(labs).drop_duplicates(['id1','id2'])
L['label']=L.label.astype(str).str.upper().eq('TRUE').astype(int)
# canonical direction as in candidates
key=lambda a,b:tuple(sorted((a,b)))
Fk=F.set_index(['id1','id2'])
rows=[]
for a,b,y in zip(L.id1,L.id2,L.label):
    if (a,b) in Fk.index: rows.append((a,b,y))
    elif (b,a) in Fk.index: rows.append((b,a,y))
L2=pd.DataFrame(rows,columns=['id1','id2','label']); print('labels in candidates',len(L2),'of',len(L))
D=L2.merge(F,on=['id1','id2'])
# correction: teacher rejects same-paper pairs over OpenAlex type (article vs inproceedings) or online-first year
strong=((D.t_ratio>0.9)|(D.t_colon==1))&(D.a_tok>0.7)&((D.y_diff<=1)|((D.y_diff<=2)&(D.eq_volume==1)))&(D[['eq_volume','eq_issue','eq_first_page']]!=0).all(1)
D['label_raw']=D.label; D.loc[strong&(D.label==0),'label']=1
print('relabelled to 1:',int((D.label!=D.label_raw).sum()))
D['val']=[int(hashlib.md5(f'{a}|{b}'.encode()).hexdigest(),16)%4==0 for a,b in zip(D.id1,D.id2)]
D[['id1','id2','label','label_raw','val']].to_csv('work/cache/labels_used.csv',index=False)
FE=FEATS+['p_dc','p_do','p_co']
def X(d):
    x=d[FEATS].copy(); x['p_dc']=(d.pair=='dblp|crossref').astype(int); x['p_do']=(d.pair=='dblp|open_alex').astype(int); x['p_co']=(d.pair=='crossref|open_alex').astype(int); return x.values
tr=D[~D.val]; va=D[D.val]
m=xgb.XGBClassifier(n_estimators=300,max_depth=4,learning_rate=0.05,subsample=0.9,colsample_bytree=0.8)
m.fit(X(tr),tr.label)
p=m.predict_proba(X(va))[:,1]
best=None
for t in np.arange(0.2,0.85,0.05):
    pr,rc,f1,_=precision_recall_fscore_support(va.label,p>=t,average='binary',zero_division=0)
    print(f'thr {t:.2f} P {pr:.3f} R {rc:.3f} F1 {f1:.3f}')
    if best is None or f1>best[1]+1e-9 or (abs(f1-best[1])<1e-9 and abs(t-0.5)<abs(best[0]-0.5)): best=(t,f1)
for pp,g in va.assign(p=p).groupby('pair'):
    pr,rc,f1,_=precision_recall_fscore_support(g.label,g.p>=best[0],average='binary',zero_division=0); print(pp,len(g),f'P {pr:.3f} R {rc:.3f} F1 {f1:.3f}')
# final model on all labels
m.fit(X(D),D.label); m.save_model('work/cache/model_pooled.json')
json.dump({'thr':float(best[0]),'feats':FE},open('work/cache/model_pooled.json.thr','w'))
print('thr',best)
