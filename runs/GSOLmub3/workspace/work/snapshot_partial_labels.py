#!/usr/bin/env python3
"""Freeze valid streamed judgments from our own requests, preserving native ids."""
import csv
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
ADL=ROOT/'work/adl'
OUT=ROOT/'work/partial_labels'
OUT.mkdir(exist_ok=True)


def rows(path):
    with path.open() as f:return list(csv.DictReader(f))


index={}
for request_path in sorted((ADL/'requests').glob('*.json')):
    req=json.loads(request_path.read_text())
    rid=req['id']
    matches=list((ADL/'runs').glob('*-'+rid))
    if len(matches)!=1:continue
    folder=matches[0]
    path=folder/'seed_labels_internal.csv'
    if not path.exists():continue
    left=rows(folder/'prefiltered_left.csv')
    right=rows(ROOT/req['right_csv'])
    lid=req['left_schema_map']['id']
    ridcol=req['right_schema_map']['id']
    labels=[]
    for label in rows(path):
        if label['label'].upper() not in ['TRUE','FALSE']:continue
        i=int(label['id1'].split(':')[-1])
        j=int(label['id2'].split(':')[-1])
        assert 0<=i<len(left) and 0<=j<len(right)
        labels.append(dict(id1=left[i][lid],id2=right[j][ridcol],label=label['label'].upper()))
    target=OUT/(rid+'.csv')
    tmp=target.with_name(target.name+'.tmp')
    with tmp.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['id1','id2','label'])
        writer.writeheader()
        writer.writerows(labels)
    tmp.replace(target)
    index[rid]={'labels':len(labels),'positives':sum(r['label']=='TRUE' for r in labels),'source':'Own request streamed seed judgments; frozen snapshot, not a completed labeling run.','native_conversion':'L:index resolves through that run prefiltered_left.csv; R:index through its requested complete right CSV.','run_state':json.loads((folder/'run_state.json').read_text())}
    print(req['run_name'],len(labels),index[rid]['positives'])
tmp=OUT/'index.json.tmp'
tmp.write_text(json.dumps(index,indent=2))
tmp.replace(OUT/'index.json')
