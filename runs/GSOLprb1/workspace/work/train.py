import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
sys.path.append(str(pathlib.Path(__file__).resolve().parent/'pylibs'))
from matcher import Evidence
from normalize import *
import numpy as np,pickle
from catboost import CatBoostClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import precision_recall_fscore_support,average_precision_score

def labels_from_responses():
 labels={};responses=[]
 for p in sorted((ROOT/'work/adl/responses').glob('*.json')):
  response=json.load(open(p))
  if not response.get('ok'):continue
  responses.append(response)
  label_path=pathlib.Path(response['labels_csv'])
  if not label_path.is_absolute():label_path=ROOT/label_path
  for r in csv.DictReader(open(label_path)):
   a,b=sorted((r['id1'],r['id2']));labels[(a,b)]=int(r['label'].lower() in ['true','1','yes'])
 if not responses:
  # Completed seed phases are usable teacher judgments even before the active phase returns.
  for run in sorted((ROOT/'work/adl/runs').glob('*')):
   state=run/'run_state.json';lp=run/'seed_labels_internal.csv'
   if not state.exists() or not lp.exists() or json.load(open(state)).get('stage')!='seed_done':continue
   req=json.load(open(ROOT/'work/adl/requests'/f'{run.name.split("-")[-1]}.json'))
   left=list(csv.DictReader(open(run/'prefiltered_left.csv')));right=list(csv.DictReader(open(ROOT/req['right_csv'])))
   for r in csv.DictReader(open(lp)):
    a=left[int(r['id1'].split(':')[-1])]['id'];b=right[int(r['id2'].split(':')[-1])]['id']
    labels[tuple(sorted((a,b)))]=int(r['label'].lower() in ['true','1','yes'])
   responses.append({'seed_run':run.name})
 return labels,responses

def main():
 e=Evidence();labels,responses=labels_from_responses()
 assert len(responses)>=2, f'Only {len(responses)} labeling responses ready'
 (ROOT/'work/training_label_sources.json').write_text(json.dumps(responses,indent=2))
 pairs=[];y=[];native=[]
 for (a,b),label in sorted(labels.items()):
  if a not in e.ids or b not in e.ids:raise ValueError((a,b))
  i,j=sorted((e.ids[a],e.ids[b]));pairs.append((i,j));y.append(label);native.append((a,b,label))
 X=e.matrix(pairs);y=np.array(y);indices=np.arange(len(y));tr,va=train_test_split(indices,test_size=.25,random_state=8723,stratify=y)
 write_csv(ROOT/'work/labels_train.csv',['id1','id2','label'],[dict(id1=native[i][0],id2=native[i][1],label=native[i][2]) for i in tr])
 write_csv(ROOT/'work/labels_val.csv',['id1','id2','label'],[dict(id1=native[i][0],id2=native[i][1],label=native[i][2]) for i in va])
 model=CatBoostClassifier(iterations=1800,depth=6,learning_rate=.035,l2_leaf_reg=5,loss_function='Logloss',eval_metric='PRAUC',random_seed=8723,thread_count=8,verbose=200,allow_writing_files=False)
 model.fit(X[tr],y[tr],eval_set=(X[va],y[va]),early_stopping_rounds=180)
 model.save_model(str(ROOT/'work/matcher.cbm'))
 scores=model.predict_proba(X[va])[:,1];sweep=[]
 for threshold in np.arange(.1,.951,.025):
  p,r,f,_=precision_recall_fscore_support(y[va],scores>=threshold,average='binary',zero_division=0)
  sweep.append(dict(threshold=round(float(threshold),4),precision=p,recall=r,f1=f))
 best=max(sweep,key=lambda d:(d['f1'],d['precision'],d['threshold']))
 (ROOT/'work/model_config.json').write_text(json.dumps({'threshold':best['threshold'],'train_size':len(tr),'val_size':len(va),'train_positive':int(y[tr].sum()),'val_positive':int(y[va].sum()),'validation':best,'average_precision':average_precision_score(y[va],scores),'iterations':model.tree_count_,'seed':8723,'features':e.names},indent=2))
 write_csv(ROOT/'work/threshold_sweep.csv',['threshold','precision','recall','f1'],sweep)
 write_csv(ROOT/'work/validation_predictions.csv',['id1','id2','label','score'],[dict(id1=native[i][0],id2=native[i][1],label=int(y[i]),score=float(s)) for i,s in zip(va,scores)])
 write_csv(ROOT/'work/feature_importance.csv',['feature','importance'],[dict(feature=n,importance=float(v)) for n,v in sorted(zip(e.names,model.feature_importances_),key=lambda x:-x[1])])
 print('SAVED',best)
if __name__=='__main__':main()
