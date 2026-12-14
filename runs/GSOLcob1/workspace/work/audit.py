#!/usr/bin/env python3
import collections,csv,json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'work'))
import pipeline as p
rows=[]
for s in p.SOURCES:
    rows += [dict(r,source=s) for r in csv.DictReader((p.SUB/'normalization'/f'{s}.csv').open())]
lookup={r['id']:i for i,r in enumerate(rows)}
c=np.load(p.WORK/'candidate_features.npz'); pairs=c['pairs']; X=c['X']
if (p.WORK/'matcher.joblib').exists():
    import joblib
    m=joblib.load(p.WORK/'matcher.joblib'); scores=sum(w*model.predict_proba(X)[:,1] for w,model in m['models'])
else:
    scores=np.maximum(X[:,3],X[:,10])*.55+X[:,26]*.2+X[:,27]*.1+(X[:,29]==1)*.075+(X[:,30]==1)*.075
membership={r['record_id']:r['cluster_id'] for r in csv.DictReader((p.SUB/'membership.csv').open())}
outputs=collections.defaultdict(list)
for source in ['forbes','fullcontact']:
    for target in ['dbpedia','forbes']:
        if source==target: continue
        candidate=collections.defaultdict(list)
        for k,(i,j) in enumerate(pairs):
            if rows[i]['source']==target and rows[j]['source']==source: candidate[j].append((float(scores[k]),int(i),k))
        for i,vals in candidate.items():
            vals.sort(reverse=True)
            for rank,(score,j,k) in enumerate(vals[:3]):
                r,s=rows[i],rows[j]
                outputs[f'{source}_{target}'].append(dict(id1=r['id'],id2=s['id'],rank=rank+1,score=round(score,4),name1=r['name'],name2=s['name'],country1=r['country'],country2=s['country'],city1=r['city'],city2=s['city'],founded1=r['founded'],founded2=s['founded'],lexical=round(float(X[k,3]),3),core=round(float(X[k,10]),3),char=round(float(X[k,26]),3),embedding=round(float(X[k,27]),3),clustered=int(membership[r['id']]==membership[s['id']])))
for name,data in outputs.items():
    data.sort(key=lambda r:(r['rank'],-r['score'],r['id1']))
    p.write_csv(p.WORK/f'review_{name}.csv',list(data[0]),data)
# Accepted edges with nonexact source names.
accepted=[]
for edge in csv.DictReader((p.SUB/'correspondences.csv').open()):
    i,j=lookup[edge['id1']],lookup[edge['id2']]
    r,s=rows[i],rows[j]
    if p.namekey(r['name'])!=p.namekey(s['name']):
        accepted.append(dict(edge,name1=r['name'],name2=s['name'],country1=r['country'],country2=s['country'],city1=r['city'],city2=s['city']))
accepted.sort(key=lambda r:float(r['score']))
p.write_csv(p.WORK/'review_accepted.csv',list(accepted[0]) if accepted else ['id1','id2'],accepted)
print('review files', {k:len(v) for k,v in outputs.items()},'nonexact accepted',len(accepted))
