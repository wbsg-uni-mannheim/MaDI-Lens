#!/usr/bin/env python3
"""Train from requested teacher labels and documented own judgments; not in rebuild."""
import csv
import json
from pathlib import Path
import sys
import time

import joblib
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import precision_recall_fscore_support, average_precision_score
from sklearn.model_selection import train_test_split

ROOT=Path(__file__).resolve().parent.parent
WORK=ROOT/'work'
sys.path.insert(0,str(WORK))
import pipeline as p

prepared=p.prepare(p.normalize(p.load_sources()))
records=prepared[0]
lookup={r['id']:i for i,r in enumerate(records)}
labels={}
origins={}
label_sources=[]
for response_file in sorted((WORK/'adl/responses').glob('*.json')):
    response=json.loads(response_file.read_text())
    if response.get('ok'):
        path=Path(response['labels_csv'])
        if not path.is_absolute(): path=ROOT/path
        status='completed'
    else:
        checkpoints=list((WORK/'adl/runs').glob(f'*{response["id"]}/seed_labels.csv'))
        if len(checkpoints)!=1: continue
        path=checkpoints[0]
        status='seed checkpoint after request timeout'
    label_sources.append({'request':response['id'],'status':status,'path':str(path.relative_to(ROOT))})
    for row in csv.DictReader(path.open()):
        a,b=lookup[row['id1']],lookup[row['id2']]
        pair=tuple(sorted((a,b)))
        value=int(row['label'].lower() in ['true','1','yes'])
        labels[pair]=value
        origins[pair]=path.name
if not labels:
    raise RuntimeError('No completed label requests available')
cache=np.load(WORK/'candidate_features.npz')
cp=cache['pairs']; cx=cache['X']
positions={tuple(pair):k for k,pair in enumerate(cp)}
label_pairs=sorted(labels)
missing=[pair for pair in label_pairs if pair not in positions]
missing_x=p.features(prepared,np.array(missing,dtype=np.int32)) if missing else []
extra={pair:x for pair,x in zip(missing,missing_x)}
X=np.array([cx[positions[pair]] if pair in positions else extra[pair] for pair in label_pairs],dtype=np.float32)
y=np.array([labels[pair] for pair in label_pairs],dtype=np.int8)
strata=[f'{records[a]["source"]}:{records[b]["source"]}:{labels[(a,b)]}' for a,b in label_pairs]
indices=np.arange(len(y))
train,val=train_test_split(indices,test_size=0.25,random_state=1729,stratify=strata)
for kind,ix in [('train',train),('val',val)]:
    p.write_csv(WORK/f'labels_{kind}.csv',['id1','id2','label'],[{'id1':records[label_pairs[i][0]]['id'],'id2':records[label_pairs[i][1]]['id'],'label':'TRUE' if y[i] else 'FALSE'} for i in ix])
# Add only our own source-supported judgments to training, never holdout pairs.
# The teacher's seed negatives are mostly easy; these cover unrelated names
# within the actual blocking population and make sampling shift explicit.
augmented={}
for row in csv.DictReader((WORK/'pair_overrides.csv').open()):
    pair=tuple(sorted((lookup[row['id1']],lookup[row['id2']])))
    if pair not in labels:
        augmented[pair]=(int(row['label']),'analyst review')
prior_scores=np.fromiter((float(r['score']) for r in csv.DictReader((ROOT/'submission/matching/scored_pairs.csv').open())),dtype=np.float64)
assert len(prior_scores)==len(cp)
no_acronym=(cx[:,21:26].max(axis=1)==0)
unrelated=((cx[:,3]<0.65)&(cx[:,15]<0.15)&(cx[:,27]<0.72)&(cx[:,29]==0))|((cx[:,3]<0.45)&(cx[:,15]<0.05)&(cx[:,27]<0.65))
mask=unrelated&no_acronym&(cx[:,53:55].max(axis=1)<0.8)
rng=np.random.default_rng(1729)
for col in [42,43,44]:
    pool=np.flatnonzero(mask&(cx[:,col]>0))
    pool=np.array([i for i in pool if tuple(cp[i]) not in labels and tuple(cp[i]) not in augmented],dtype=int)
    hardest=pool[np.argsort(prior_scores[pool],kind='stable')[-450:]]
    remaining=np.setdiff1d(pool,hardest)
    random=rng.choice(remaining,size=min(450,len(remaining)),replace=False)
    for i in np.concatenate([hardest,random]):
        augmented[tuple(cp[i])]=(0,'unrelated names with low profile similarity; conservative source-only pseudo-label')
aug_pairs=sorted(augmented)
aug_missing=[pair for pair in aug_pairs if pair not in positions]
aug_extra={pair:x for pair,x in zip(aug_missing,p.features(prepared,np.array(aug_missing,dtype=np.int32)) if aug_missing else [])}
aug_X=np.array([cx[positions[pair]] if pair in positions else aug_extra[pair] for pair in aug_pairs],dtype=np.float32)
aug_y=np.array([augmented[pair][0] for pair in aug_pairs],dtype=np.int8)
fit_X=np.concatenate([X[train],aug_X])
fit_y=np.concatenate([y[train],aug_y])
p.write_csv(WORK/'training_augmented.csv',['id1','id2','label','reason'],[{'id1':records[a]['id'],'id2':records[b]['id'],'label':augmented[(a,b)][0],'reason':augmented[(a,b)][1]} for a,b in aug_pairs])
models=[('extra_trees',ExtraTreesClassifier(n_estimators=600,min_samples_leaf=2,max_features=0.85,class_weight=None,n_jobs=4,random_state=1729)),('hist_gradient',HistGradientBoostingClassifier(max_iter=300,max_leaf_nodes=15,max_depth=5,min_samples_leaf=12,l2_regularization=2,learning_rate=0.06,random_state=1729)),('random_forest',RandomForestClassifier(n_estimators=500,min_samples_leaf=2,max_features=0.8,n_jobs=4,random_state=1729))]
predictions={}
for name,m in models:
    m.fit(fit_X,fit_y)
    predictions[name]=m.predict_proba(X[val])[:,1]
    print('trained',name,'AP',average_precision_score(y[val],predictions[name]),flush=True)
choices=[]
for desc,weights in [('extra_trees',[1,0,0]),('hist_gradient',[0,1,0]),('random_forest',[0,0,1]),('et_hgb',[0.5,0.5,0]),('all',[0.35,0.45,0.2])]:
    probs=sum(w*predictions[n] for w,(n,m) in zip(weights,models))
    for threshold in np.arange(0.20,0.951,0.01):
        pr,re,f1,_=precision_recall_fscore_support(y[val],probs>=threshold,average='binary',zero_division=0)
        choices.append({'description':desc,'weights':weights,'threshold':float(round(threshold,3)),'precision':float(pr),'recall':float(re),'f1':float(f1)})
choices.sort(key=lambda r:(-r['f1'],-r['precision'],abs(r['threshold']-0.5)))
best=choices[0]
print('BEST',best,flush=True)
# Threshold and ensemble are chosen on a disjoint pair-level holdout only.
joblib.dump({'models':[(w,m) for w,(n,m) in zip(best['weights'],models) if w],'threshold':best['threshold'],'description':best['description'],'feature_count':X.shape[1]},WORK/'matcher.joblib',compress=3)
valprobs=sum(w*predictions[n] for w,(n,m) in zip(best['weights'],models))
p.write_csv(WORK/'validation_predictions.csv',['id1','id2','label','score','decision'],[{'id1':records[label_pairs[i][0]]['id'],'id2':records[label_pairs[i][1]]['id'],'label':int(y[i]),'score':float(prob),'decision':int(prob>=best['threshold'])} for i,prob in zip(val,valprobs)])
metrics={'labels':len(labels),'positives':int(y.sum(dtype=np.int64)),'train_pairs':len(train),'validation_pairs':len(val),'train_positives':int(y[train].sum(dtype=np.int64)),'validation_positives':int(y[val].sum(dtype=np.int64)),'seed':1729,'best':best,'top_choices':choices[:20],'blocking_labeled_pairs_retained':len(labels)-len(missing),'blocking_labeled_matches_retained':sum(labels[pair] for pair in labels if pair in positions),'labeled_matches':int(y.sum(dtype=np.int64)),'caveat':'Teacher judgments are not independent truth; actively surfaced labels make recall optimistic. Pair-level random split can share records across train and validation.'}
metrics['label_sources']=label_sources
metrics['additional_training_pairs']=len(aug_pairs)
metrics['additional_training_positives']=int(aug_y.sum(dtype=np.int64))
metrics['additional_training_analyst_pairs']=sum(v[1]=='analyst review' for v in augmented.values())
metrics['additional_training_rule_negatives']=sum(v[1]!='analyst review' for v in augmented.values())
metrics['total_fit_pairs']=len(fit_y)
metrics['augmentation_caveat']='Additional labels are our own analyst and conservative rule judgments, not independent truth. All teacher-label pairs, including validation, are excluded from augmentation.'
metrics['validation_by_source_pair']={}
for source_pair in sorted(set(':'.join(s.split(':')[:2]) for s in strata)):
    take=np.array([k for k,i in enumerate(val) if strata[i].startswith(source_pair+':')])
    pr,re,f1,_=precision_recall_fscore_support(y[val[take]],valprobs[take]>=best['threshold'],average='binary',zero_division=0)
    metrics['validation_by_source_pair'][source_pair]={'pairs':len(take),'positives':int(sum(y[val[take]])),'precision':float(pr),'recall':float(re),'f1':float(f1)}
p.write_json(WORK/'training_metrics.json',metrics)
if hasattr(models[0][1],'feature_importances_'):
    p.write_json(WORK/'feature_importance.json',dict(sorted(enumerate(map(float,models[0][1].feature_importances_)),key=lambda z:-z[1])))
