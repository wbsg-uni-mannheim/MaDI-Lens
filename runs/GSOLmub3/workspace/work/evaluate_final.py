#!/usr/bin/env python3
"""Evaluate only our saved held-out teacher judgments; no independent gold."""
import csv
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
WORK=ROOT/'work'
OUT=ROOT/'submission'


def pair(a,b):return tuple(sorted((a,b)))


def metrics(truth,pred):
    tp=sum(label==1 and pred.get(key,False) for key,label in truth.items())
    fp=sum(label==0 and pred.get(key,False) for key,label in truth.items())
    fn=sum(label==1 and not pred.get(key,False) for key,label in truth.items())
    precision=tp/(tp+fp) if tp+fp else 0
    recall=tp/(tp+fn) if tp+fn else 0
    return dict(tp=tp,fp=fp,fn=fn,precision=precision,recall=recall,f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0)


def main():
    label_path=WORK/'labels_val.csv'
    if not label_path.exists():return
    with label_path.open() as f:
        truth={pair(r['id1'],r['id2']):int(r['label'].upper() in ['TRUE','1','1.0']) for r in csv.DictReader(f)}
    candidates=set()
    decisions={}
    with (OUT/'matching/scored_pairs.csv').open() as f:
        for r in csv.DictReader(f):
            k=pair(r['id1'],r['id2'])
            if k in truth:
                candidates.add(k)
                decisions[k]=r['decision']=='1'
    accepted={}
    with (OUT/'correspondences.csv').open() as f:
        for r in csv.DictReader(f):
            k=pair(r['id1'],r['id2'])
            if k in truth:accepted[k]=True
    with (OUT/'membership.csv').open() as f:
        membership={r['record_id']:r['cluster_id'] for r in csv.DictReader(f)}
    closure={k:membership[k[0]]==membership[k[1]] for k in truth}
    result=dict(validation_pairs=len(truth),validation_positives=sum(truth.values()),candidate_retention_all=sum(k in candidates for k in truth)/len(truth),candidate_retention_positive=sum(label and k in candidates for k,label in truth.items())/max(sum(truth.values()),1),preclustering_decisions=metrics(truth,decisions),accepted_edges=metrics(truth,accepted),same_final_cluster=metrics(truth,closure),interpretation='Own teacher/manual-label split only, selected during development; candidate retention is optimistic, not measured blocking recall. Accepted edges and cluster closure are distinct.')
    temp=WORK/'final_validation_metrics.json.tmp'
    temp.write_text(json.dumps(result,indent=2))
    temp.replace(WORK/'final_validation_metrics.json')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
