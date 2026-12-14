import csv,json,collections,sys
import numpy as np
from catboost import CatBoostClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import precision_recall_fscore_support,precision_recall_curve,average_precision_score
from normalize import ROOT,write_csv
from match import load,features,FEATURES

def train():
 rows,groups=load();ids={r['id']:r for r in rows};emb=np.load(ROOT/'work/emb/all.npy');labels={}
 responses=list((ROOT/'work/adl/responses').glob('*.json'))
 for p in sorted(responses):
  resp=json.loads(p.read_text())
  if not resp.get('ok'):continue
  path=ROOT/resp['labels_csv']
  for r in csv.DictReader(path.open()):
   a,b=sorted([r['id1'],r['id2']]);v=int(r['label'].lower() in ['1','true','yes']);labels[(a,b)]=v
 # Recover completed source-native seed judgments from the timed-out pair request.
 for path in sorted((ROOT/'work/adl/runs').glob('*/seed_labels.csv')):
  for r in csv.DictReader(path.open()):
   a,b=sorted([r['id1'],r['id2']]);v=int(r['label'].lower() in ['1','true','yes'])
   labels.setdefault((a,b),v)
 if len(labels)<100:raise RuntimeError('Not enough completed labels')
 lr=[]
 for (a,b),v in sorted(labels.items()):
  if a not in ids or b not in ids:continue
  lr.append({'id1':a,'id2':b,'label':v,'source_pair':'__'.join(sorted([ids[a]['source'],ids[b]['source']]))})
 X=np.array([features(ids[r['id1']],ids[r['id2']],emb) for r in lr],dtype=np.float32);y=np.array([r['label'] for r in lr])
 strata=[r['source_pair']+str(r['label']) for r in lr]
 tr,va=train_test_split(np.arange(len(y)),test_size=.25,random_state=2026,stratify=strata)
 write_csv('work/labels_train.csv',['id1','id2','label','source_pair'],[lr[i] for i in tr]);write_csv('work/labels_val.csv',['id1','id2','label','source_pair'],[lr[i] for i in va])
 model=CatBoostClassifier(iterations=1000,depth=5,learning_rate=.035,l2_leaf_reg=8,loss_function='Logloss',eval_metric='Logloss',random_seed=2026,verbose=False,thread_count=6,allow_writing_files=False)
 model.fit(X[tr],y[tr],eval_set=(X[va],y[va]),early_stopping_rounds=100)
 model.save_model(str(ROOT/'work/matcher.cbm'))
 pv=model.predict_proba(X[va])[:,1];thresholds={};metrics={};pred=[]
 for sp in sorted({r['source_pair'] for r in lr}):
  ix=np.array([q for q,i in enumerate(va) if lr[i]['source_pair']==sp]);yv=y[va[ix]];pp=pv[ix]
  pr,rc,th=precision_recall_curve(yv,pp);fb=1.64*pr[:-1]*rc[:-1]/np.maximum(.64*pr[:-1]+rc[:-1],1e-9)
  # Precision-biased validation objective, since issue over-merges propagate.
  t=float(th[np.argmax(fb)]);thresholds[sp]=t
  p,r,f,_=precision_recall_fscore_support(yv,pp>=t,average='binary',zero_division=0)
  metrics[sp]={'n':len(yv),'positive':int(yv.sum()),'threshold':t,'precision':p,'recall':r,'f1':f,'average_precision':average_precision_score(yv,pp)}
 for q,i in enumerate(va):pred.append(dict(lr[i],score=float(pv[q]),decision=int(pv[q]>=thresholds[lr[i]['source_pair']])))
 write_csv('work/validation_predictions.csv',['id1','id2','label','source_pair','score','decision'],pred)
 config={'thresholds':thresholds,'validation_metrics':metrics,'n_labels':len(y),'n_positive':int(sum(y)),'tree_count':model.tree_count_,'features':FEATURES,'feature_importance':dict(zip(FEATURES,map(float,model.feature_importances_)))}
 (ROOT/'work/model_config.json').write_text(json.dumps(config,indent=2));print(json.dumps(config,indent=2))
 # Do not retrain on validation: retain the exact validated model.
 score()

def score():
 model=CatBoostClassifier();model.load_model(str(ROOT/'work/matcher.cbm'))
 X=np.load(ROOT/'work/features.npy',mmap_mode='r');scores=np.empty(len(X),dtype=np.float32)
 for start in range(0,len(X),100000):scores[start:start+100000]=model.predict_proba(X[start:start+100000])[:,1]
 np.save(ROOT/'work/scores.npy',scores)
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='score':score()
 else:train()
