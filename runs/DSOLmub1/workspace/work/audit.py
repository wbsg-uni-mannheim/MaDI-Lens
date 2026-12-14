import importlib.util
from pathlib import Path
import csv,collections,random,json
import numpy as np
spec=importlib.util.spec_from_file_location('pipeline',Path(__file__).with_name('pipeline.py')); p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
records=[]
for s in p.SOURCES:
 for row in csv.DictReader((p.ROOT/f'task/input/data/{s}.csv').open()): records.append(p.prepare(p.normalize(s,row),s))
byid={r['r']['id']:i for i,r in enumerate(records)}
pairs=np.load(p.ROOT/'work/candidates.npz')['pairs'];ff=np.load(p.ROOT/'work/features.npz')['features']
sc=list(csv.DictReader((p.OUT/'matching/scored_pairs.csv').open()))
accepted={tuple(sorted([byid[r['id1']],byid[r['id2']]])) for r in csv.DictReader((p.OUT/'correspondences.csv').open())}
matched=set(x for pair in accepted for x in pair)
print('MATCHED BY SOURCE',collections.Counter(records[i]['source'] for i in matched))
best={}
for n,((i,j),s) in enumerate(zip(pairs,sc)):
 for a,b in [(int(i),int(j)),(int(j),int(i))]:
  k=(a,records[b]['source'])
  if k not in best or float(s['score'])>float(sc[best[k]]['score']): best[k]=n
random.seed(34)
def show(n):
 i,j=pairs[n];a,b=records[i],records[j]
 print('\n',sc[n]['score'],'ACCEPTED',tuple([i,j]) in accepted)
 for r in [a,b]: print(r['r']['id'],r['r']['name'],'::',r['r']['artist'],'::',r['date'],r['country'],r['duration'],'::',len(r['trackkeys']),r['trackkeys'][:5])
 print('F',np.round(ff[n],3))
print('\nACCEPTED RANDOM')
choices=[n for n,ij in enumerate(pairs) if tuple(ij) in accepted]
for n in random.sample(choices,60):show(n)
print('\nUNMATCHED BEST .65-.85')
choices=sorted(set(n for (i,s),n in best.items() if i not in matched and .65<=float(sc[n]['score'])<.85))
for n in random.sample(choices,min(80,len(choices))):show(n)
print('\nLOWEST ACCEPTED')
for n in sorted([n for n,ij in enumerate(pairs) if tuple(ij) in accepted],key=lambda n:float(sc[n]['score']))[:40]:show(n)
