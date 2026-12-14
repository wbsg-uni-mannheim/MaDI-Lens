#!/usr/bin/env python3
"""Train on our teacher requests and explicit manual judgments; save offline models."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
import numpy as np
from catboost import CatBoostClassifier
from sklearn.metrics import precision_recall_fscore_support, average_precision_score, roc_auc_score


def main():
    records=p.prepare(p.load_records())
    byid={r['id']:r for rows in records.values() for r in rows}
    positions={r['id']:i for rows in records.values() for i,r in enumerate(rows)}
    embs={s:np.load(p.WORK/'emb'/(s+'.npy')) for s in p.SOURCES}
    import faiss
    for v in embs.values():faiss.normalize_L2(v)
    observations=p.collections.defaultdict(list)
    label_paths=[]
    completed=set()
    for path in sorted((p.WORK/'adl/responses').glob('*.json')):
        response=p.json.loads(path.read_text())
        if not response.get('ok') or not response.get('labels_csv'):continue
        completed.add(response['id'])
        lp=Path(response['labels_csv'])
        if not lp.is_absolute():lp=p.ROOT/lp
        label_paths.append(str(lp.relative_to(p.ROOT)))
        for row in p.read_csv(lp):
            a,b=row['id1'],row['id2']
            if a not in byid or b not in byid:continue
            if p.SOURCES.index(byid[a]['_source'])>p.SOURCES.index(byid[b]['_source']):a,b=b,a
            label=int(str(row['label']).strip().lower() in ['true','1','1.0','yes'])
            observations[(a,b)].append(label)
    for lp in sorted((p.WORK/'partial_labels').glob('*.csv')):
        if lp.stem in completed:continue
        label_paths.append(str(lp.relative_to(p.ROOT)))
        for row in p.read_csv(lp):
            a,b=row['id1'],row['id2']
            if a not in byid or b not in byid:continue
            if p.SOURCES.index(byid[a]['_source'])>p.SOURCES.index(byid[b]['_source']):a,b=b,a
            observations[(a,b)].append(int(row['label'].upper()=='TRUE'))
    manual_path=p.WORK/'manual_judgments.csv'
    if manual_path.exists():
        label_paths.append(str(manual_path.relative_to(p.ROOT)))
        for row in p.read_csv(manual_path):
            a,b=row['id1'],row['id2']
            assert a in byid and b in byid
            if p.SOURCES.index(byid[a]['_source'])>p.SOURCES.index(byid[b]['_source']):a,b=b,a
            observations[(a,b)].append(int(row['label'].upper()=='TRUE'))
    labels={pair:int(2*sum(votes)>len(votes)) for pair,votes in observations.items()}
    p.write_csv(p.WORK/'label_disagreements.csv',['id1','id2','votes','resolved_label'],(dict(id1=a,id2=b,votes='|'.join(map(str,votes)),resolved_label=labels[(a,b)]) for (a,b),votes in sorted(observations.items()) if len(set(votes))>1))
    if not labels:raise RuntimeError('No completed labeling responses')
    pairs=sorted(labels)
    y=np.array([labels[pair] for pair in pairs],dtype=np.int32)
    x=[]
    for a,b in pairs:
        ra,rb=byid[a],byid[b]
        cosine=float(embs[ra['_source']][positions[a]]@embs[rb['_source']][positions[b]])
        x.append(p.features(ra,rb,cosine))
    x=np.asarray(x,dtype=np.float32)
    indices=np.arange(len(y))
    is_val=np.array([int(p.hashlib.sha256(f'2026|{a}|{b}'.encode()).hexdigest()[:12],16)%4==0 for a,b in pairs])
    train,val=indices[~is_val],indices[is_val]
    p.write_csv(p.WORK/'labels_train.csv',['id1','id2','label'],(dict(id1=pairs[i][0],id2=pairs[i][1],label='TRUE' if y[i] else 'FALSE') for i in train))
    p.write_csv(p.WORK/'labels_val.csv',['id1','id2','label'],(dict(id1=pairs[i][0],id2=pairs[i][1],label='TRUE' if y[i] else 'FALSE') for i in val))
    models=[]
    importances=[]
    val_predictions=[]
    for seed,depth in [(17,5),(29,6),(43,7)]:
        model=CatBoostClassifier(iterations=1800,depth=depth,learning_rate=.035,l2_leaf_reg=6,loss_function='Logloss',eval_metric='Logloss',random_seed=seed,thread_count=6,verbose=False,allow_writing_files=False)
        model.fit(x[train],y[train],eval_set=(x[val],y[val]),early_stopping_rounds=120,verbose=False)
        name=f'matcher_{seed}.cbm'
        model.save_model(str(p.WORK/name))
        models.append(name)
        importances.append(model.feature_importances_)
        val_predictions.append(model.predict_proba(x[val])[:,1])
        print('saved',name,'iterations',model.tree_count_,flush=True)
    p.write_csv(p.WORK/'feature_importance.csv',['feature','importance'],[dict(feature=name,importance=float(value)) for name,value in sorted(zip(p.FEATURE_NAMES,np.mean(importances,axis=0)),key=lambda item:-item[1])])
    raw_scores=np.mean(val_predictions,axis=0)
    scores=p.apply_issue_constraints(raw_scores,x[val])
    sweep=[]
    for threshold in np.arange(.05,.951,.01):
        precision,recall,f1,_=precision_recall_fscore_support(y[val],scores>=threshold,average='binary',zero_division=0)
        sweep.append(dict(threshold=round(float(threshold),2),precision=float(precision),recall=float(recall),f1=float(f1)))
    best=max(sweep,key=lambda r:(r['f1'],r['precision'],-abs(r['threshold']-.5)))
    config=dict(models=models,threshold=best['threshold'],features=p.FEATURE_NAMES,label_sources=label_paths,training_pairs=len(train),validation_pairs=len(val),split='stable SHA-256 pair partition, about 75/25 train/validation; salt 2026; labels never affect partition; no train-pair overlap; adding labels never moves existing pairs',model='three CatBoost classifiers, depths 5/6/7, seeds 17/29/43, learning rate .035, logloss early stopping 120; mean probability')
    config['label_collection']='Completed own requests when available; otherwise explicitly frozen valid streamed seed judgments from those same own requests. Internal row indices are converted through the run-specific CSVs to native ids. Additional manual judgments with per-pair rationales inspect ambiguous scores, incomplete tracklists, and distinct numbered or remix issues; they use the same stable pair partition. Both are own labels, not independent truth. The manually reviewed sample is development-selected and not an unbiased test. No live labeling dependency at rebuild.'
    config['duplicate_teacher_labels']='Repeated pair judgments use majority label, with unresolved ties negative; correlated judgments are not independent truth.'
    config['issue_constraints']={'country':'Known disjoint release markets reject; Europe and explicit market combinations expand for overlap.','year':'Known release years more than one year apart reject.','conflict_probability_cap':.001}
    p.write_json(p.WORK/'model_config.json',config)
    metrics={'all_labels':len(labels),'positives':int(y.sum()),'train':len(train),'validation':len(val),'validation_positives':int(y[val].sum()),'selected':best,'average_precision':float(average_precision_score(y[val],scores)),'roc_auc':float(roc_auc_score(y[val],scores)),'interpretation':'Own teacher and explicit manual judgments on development-selected candidates, not independent truth; blocking recall is optimistic.'}
    metrics['issue_gate_conflicts_with_teacher_positives']=int(((raw_scores>scores)&(y[val]==1)).sum())
    metrics['raw_classifier_at_selected_threshold']=dict(zip(['precision','recall','f1'],map(float,precision_recall_fscore_support(y[val],raw_scores>=best['threshold'],average='binary',zero_division=0)[:3])))
    metrics['source_pairs']={}
    for s,t in p.itertools.combinations(p.SOURCES,2):
        mask=np.array([byid[pairs[i][0]]['_source']==s and byid[pairs[i][1]]['_source']==t for i in val])
        prec,rec,f1,_=precision_recall_fscore_support(y[val][mask],scores[mask]>=best['threshold'],average='binary',zero_division=0)
        metrics['source_pairs'][s+':'+t]={'n':int(mask.sum()),'positives':int(y[val][mask].sum()),'precision':float(prec),'recall':float(rec),'f1':float(f1)}
    p.write_json(p.WORK/'validation_metrics.json',metrics)
    p.write_csv(p.WORK/'threshold_sweep.csv',['threshold','precision','recall','f1'],sweep)
    p.write_csv(p.WORK/'validation_scores.csv',['id1','id2','label','score','decision'],(dict(id1=pairs[i][0],id2=pairs[i][1],label=int(y[i]),score=f'{score:.8f}',decision=int(score>=best['threshold'])) for i,score in zip(val,scores)))
    print(p.json.dumps(metrics,indent=2))


if __name__=='__main__':main()
