"""Train on this run's teacher judgments; save an offline inference artifact."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT/'work/pylibs'))
sys.path.insert(0,str(ROOT/'work'))
import json,csv
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.metrics import precision_recall_fscore_support,average_precision_score
from catboost import CatBoostClassifier
from pipeline import WORK,write_csv
from retrieval import load
from features import NAMES

def main():
 rows,_=load();idmap={r['id']:i for i,r in enumerate(rows)};n=len(rows)
 pairs=np.load(WORK/'candidates.npy');keys=pairs[:,0].astype(np.int64)*n+pairs[:,1]
 labels={};sources={}
 for p in sorted((WORK/'adl/responses').glob('*.json')):
  response=json.loads(p.read_text())
  if not response.get('ok'):continue
  path=Path(response['labels_csv']);path=path if path.is_absolute() else ROOT/path
  with path.open() as f:
   for r in csv.DictReader(f):
    if r['id1'] not in idmap or r['id2'] not in idmap:continue
    i,j=sorted((idmap[r['id1']],idmap[r['id2']]))
    labels[i*n+j]=int(str(r['label']).lower() in ('true','1','yes'))
    sources[i*n+j]=str(p)
 if not labels:raise ValueError('No completed labels')
 kk=np.array(sorted(labels),dtype=np.int64);yy=np.array([labels[k] for k in kk]);loc=np.searchsorted(keys,kk)
 covered=(loc<len(keys))
 covered[covered]&=keys[loc[covered]]==kk[covered]
 report={'labels':len(labels),'positives':int(yy.sum()),'labeled_positive_candidates':int(yy[covered].sum()),'labeled_positive_not_candidates':int(yy[~covered].sum()),'labeled_negative_not_candidates':int((1-yy[~covered]).sum())}
 if not covered.all():
  write_csv(WORK/'labels_outside_candidates.csv',['id1','id2','label'],((rows[k//n]['id'],rows[k%n]['id'],labels[k]) for k in kk[~covered]))
 kk=kk[covered];yy=yy[covered];loc=loc[covered]
 X=np.load(WORK/'features.npy',mmap_mode='r')
 train,val=train_test_split(np.arange(len(yy)),test_size=.25,random_state=719,stratify=yy)
 write_csv(WORK/'labels_train.csv',['id1','id2','label'],((rows[kk[k]//n]['id'],rows[kk[k]%n]['id'],int(yy[k])) for k in train))
 write_csv(WORK/'labels_val.csv',['id1','id2','label'],((rows[kk[k]//n]['id'],rows[kk[k]%n]['id'],int(yy[k])) for k in val))
 model=CatBoostClassifier(iterations=1400,depth=5,learning_rate=.035,l2_leaf_reg=5,loss_function='Logloss',eval_metric='Logloss',random_seed=719,thread_count=8,verbose=False,allow_writing_files=False)
 model.fit(X[loc[train]],yy[train],eval_set=(X[loc[val]],yy[val]),early_stopping_rounds=120)
 prob=model.predict_proba(X[loc[val]])[:,1]
 sweep=[]
 for t in np.arange(.1,.951,.025):
  p,r,f,_=precision_recall_fscore_support(yy[val],prob>=t,average='binary',zero_division=0)
  sweep.append({'threshold':float(t),'precision':float(p),'recall':float(r),'f1':float(f)})
 best=max(sweep,key=lambda r:(r['f1'],r['precision'],-abs(r['threshold']-.5)))
 model.save_model(str(WORK/'matcher.cbm'))
 config={'threshold':best['threshold'],'validation':best,'validation_n':len(val),'train_n':len(train),'iterations':int(model.tree_count_),'features':NAMES,'label_coverage':report,'average_precision':float(average_precision_score(yy[val],prob)),'threshold_sweep':sweep,'note':'Teacher judgments on actively selected source pairs, not independent ground truth; no held-out labels used for fitting.'}
 (WORK/'model_config.json').write_text(json.dumps(config,indent=2))
 importance=sorted(zip(NAMES,model.feature_importances_.tolist()),key=lambda x:-x[1])
 (WORK/'feature_importance.json').write_text(json.dumps(importance,indent=2))
 write_csv(WORK/'validation_predictions.csv',['id1','id2','label','score'],((rows[kk[k]//n]['id'],rows[kk[k]%n]['id'],int(yy[k]),float(p)) for k,p in zip(val,prob)))
 print(json.dumps({k:v for k,v in config.items() if k not in ('features','threshold_sweep')},indent=2))
 print('Feature importance',importance)
if __name__=='__main__':main()
