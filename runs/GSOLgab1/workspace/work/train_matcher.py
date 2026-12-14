import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pipeline import *
from sklearn.model_selection import GroupShuffleSplit
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.metrics import precision_recall_fscore_support, average_precision_score, confusion_matrix
from xgboost import XGBClassifier

def main():
 records=load(); byid={r['record_id']:i for i,r in enumerate(records)}
 labels={}; origins={}; label_sources=[]
 for run in sorted((ROOT/'work/adl/runs').iterdir()):
  path=run/'labels_final.csv'; partial=False
  if not path.exists():path=run/'seed_labels_internal.csv';partial=True
  if not path.exists():continue
  left_rows=[];right_rows=[]
  if partial:
   request=json.loads((ROOT/f'work/adl/requests/{run.name.rsplit("-",1)[-1]}.json').read_text())
   left_rows=list(csv.DictReader((run/'prefiltered_left.csv').open()))
   right_rows=list(csv.DictReader((ROOT/request['right_csv']).open()))
  label_sources.append({'run':run.name,'artifact':path.name,'partial':partial})
  for r in csv.DictReader(path.open()):
   a,b=r['id1'],r['id2']
   if partial:
    a=left_rows[int(a.split(':')[-1])]['record_id'];b=right_rows[int(b.split(':')[-1])]['record_id']
   if a not in byid or b not in byid:continue
   pair=tuple(sorted([byid[a],byid[b]])); label=int(r['label'].strip().lower() in ['true','1','yes'])
   if pair in labels and labels[pair]!=label:
    print('Conflicting teacher label',a,b);continue
   labels[pair]=label; origins[pair]='teacher'
 teacher_count=len(labels)
 for row in csv.DictReader((ROOT/'work/manual_labels.csv').open()):
  pair=tuple(sorted([byid[row['id1']],byid[row['id2']]]))
  if pair in labels:continue
  labels[pair]=int(row['label']);origins[pair]='manual'
 pairs=np.array(sorted(labels),dtype=np.int32)
 y=np.array([labels[tuple(p)] for p in pairs]);x=np.array([features(records[a],records[b]) for a,b in pairs],dtype=np.float32)
 # Query-side game titles are grouped across all platforms before weak labeling.
 def query_group(a,b):
  return records[b if records[b]['_source']=='sales' else a if records[a]['_source']!='dbpedia' else b]['_compact']
 groups=[query_group(a,b) for a,b in pairs]
 train,val=next(GroupShuffleSplit(n_splits=1,test_size=.25,random_state=42).split(x,y,groups))
 judged_count=len(y);manual_count=judged_count-teacher_count
 val_groups={records[k]['_compact'] for i in val for k in pairs[i]}
 aliases=[(a,b) for i in train for a,b in [pairs[i]] if y[i] and origins[tuple(pairs[i])]=='manual' and records[a]['_compact'] not in val_groups and records[b]['_compact'] not in val_groups]
 write_csv(ROOT/'work/matching_aliases.csv',['id1','id2','label'],({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'label':1} for a,b in aliases))
 # Rule-derived labels are fallible coverage aids and are train-only.
 weights=np.ones(len(y),dtype=np.float32)*4
 cp=np.load(ROOT/'work/candidate_indices.npy');cx=np.load(ROOT/'work/candidate_features.npy')
 rng=np.random.default_rng(42);existing={tuple(p) for p in pairs}
 amb=collections.defaultdict(set)
 for r in records:amb[(r['_source'],r['platform'],r['_compact'])].add(r['_identity'])
 pos=np.flatnonzero((cx[:,1]>0)&(cx[:,19]>0)&(cx[:,12]>0))
 easy=np.flatnonzero((cx[:,19]>0)&(cx[:,2]<.45)&(cx[:,6]<.25))
 cross=np.flatnonzero(cx[:,20]>0)
 hard=[]
 for j in np.flatnonzero((cx[:,19]>0)&(cx[:,10]>0)):
  a,b=cp[j];ra,rb=records[a],records[b]
  if ra['_nums'] and rb['_nums'] and ra['_alpha']==rb['_alpha'] and ra['_number_ids']!=rb['_number_ids']:hard.append(j)
 auto_pairs=[];auto_y=[]
 for candidates,label,limit in [(pos,1,4000),(easy,0,7000),(cross,0,1000),(np.array(hard,dtype=int),0,2500)]:
  count=0
  for j in rng.permutation(candidates):
   a,b=map(int,cp[j]);ra,rb=records[a],records[b]
   if (a,b) in existing or ra['_aggregate'] or rb['_aggregate']:continue
   if ra['_compact'] in val_groups or rb['_compact'] in val_groups:continue
   if label and any(len(amb[(r['_source'],r['platform'],r['_compact'])])>1 for r in [ra,rb]):continue
   auto_pairs.append((a,b));auto_y.append(label);existing.add((a,b));count+=1
   if count>=limit:break
 auto_count=len(auto_pairs)
 if auto_pairs:
  start=len(y)
  x=np.concatenate([x,np.array([features(records[a],records[b]) for a,b in auto_pairs],dtype=np.float32)])
  y=np.concatenate([y,np.array(auto_y)]);pairs=np.concatenate([pairs,np.array(auto_pairs,dtype=np.int32)])
  train=np.concatenate([train,np.arange(start,len(y))]);weights=np.concatenate([weights,np.ones(auto_count,dtype=np.float32)])
 for name,indices in [('train',train),('val',val)]:
  write_csv(ROOT/f'work/labels_{name}.csv',['id1','id2','label'],({'id1':records[pairs[i,0]]['record_id'],'id2':records[pairs[i,1]]['record_id'],'label':int(y[i])} for i in indices))
 models={
  'extra_trees':ExtraTreesClassifier(n_estimators=700,min_samples_leaf=2,max_features=.9,class_weight='balanced',random_state=42,n_jobs=4),
  'random_forest':RandomForestClassifier(n_estimators=500,min_samples_leaf=2,max_features=.8,class_weight='balanced',random_state=42,n_jobs=4),
  'xgboost':XGBClassifier(n_estimators=500,max_depth=4,learning_rate=.035,subsample=.9,colsample_bytree=.9,min_child_weight=3,reg_lambda=5,n_jobs=4,random_state=42,eval_metric='logloss')
 }
 results={};best=None;bestkey=(-1,-1,-1)
 for name,model in models.items():
  model.fit(x[train],y[train],sample_weight=weights[train]);score=constrain(records,pairs[val],x[val],model.predict_proba(x[val])[:,1])
  sweep=[]
  for threshold in np.arange(.15,.951,.01):
   pred=score>=threshold;p,r,f,_=precision_recall_fscore_support(y[val],pred,average='binary',zero_division=0)
   sweep.append((f,p,r,float(threshold)))
  f,p,r,threshold=max(sweep,key=lambda v:(v[0],v[1],-abs(v[3]-.5)))
  results[name]={'threshold':threshold,'precision':p,'recall':r,'f1':f,'average_precision':average_precision_score(y[val],score),'confusion_matrix':confusion_matrix(y[val],score>=threshold).tolist()}
  print(name,results[name],flush=True)
  key_=(f,p,results[name]['average_precision'])
  if key_>bestkey:bestkey=key_;best=(name,model,threshold,score)
 name,model,threshold,scores=best
 joblib.dump({'model':model,'threshold':threshold,'features':FEATURES,'name':name},ROOT/'work/matcher.joblib')
 details={'label_sources':label_sources,'labels':len(y),'teacher_labels':teacher_count,'own_manual_labels':manual_count,'rule_derived_train_only_labels':auto_count,'positive_labels':int(y.sum()),'train':len(train),'validation':len(val),'validation_positives':int(y[val].sum()),'validation_label_origins':dict(collections.Counter(origins[tuple(pairs[i])] for i in val)),'split':'25% held-out query-title groups from teacher and manual judgments, seed 42; weak labels train-only and exclude both held-out endpoint titles; model fitted on train only','selected_model':name,'models':results,'warning':'All labels are own judgments, candidate-biased, not independent ground truth. Manual labels include reviewed model errors and aliases. Metrics include platform/exact-title/variant rules and must not be interpreted as benchmark accuracy.'}
 write_csv(ROOT/'work/validation_predictions.csv',['id1','id2','score','label','prediction'],({'id1':records[pairs[i,0]]['record_id'],'id2':records[pairs[i,1]]['record_id'],'score':f'{s:.8f}','label':int(y[i]),'prediction':int(s>=threshold)} for i,s in zip(val,scores)))
 issues=[]
 for i,s in zip(val,scores):
  if (s>=threshold)!=bool(y[i]):
   a,b=pairs[i];issues.append({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'title1':records[a]['_rawtitle'],'title2':records[b]['_rawtitle'],'platform1':records[a]['platform'],'platform2':records[b]['platform'],'year1':records[a]['releaseYear'],'year2':records[b]['releaseYear'],'score':float(s),'label':int(y[i])})
 (ROOT/'work/validation_errors.json').write_text(json.dumps(issues,indent=2))
 (ROOT/'work/model_validation.json').write_text(json.dumps(details,indent=2))
 print(json.dumps(details,indent=2))
if __name__=='__main__':main()
