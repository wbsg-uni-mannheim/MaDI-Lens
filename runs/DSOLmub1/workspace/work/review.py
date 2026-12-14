import importlib.util
from pathlib import Path
import csv,collections,random
import numpy as np
spec=importlib.util.spec_from_file_location('pipeline',Path(__file__).with_name('pipeline.py'));p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
records=[]
for s in p.SOURCES:
 for r in csv.DictReader((p.OUT/f'normalization/{s}.csv').open()):records.append(p.prepare(r,s))
byid={r['r']['id']:i for i,r in enumerate(records)}
pairs=np.load(p.ROOT/'work/candidates_v2.npz')['pairs']; ff=np.load(p.ROOT/'work/features_v2.npz')['features']
sc=list(csv.DictReader((p.OUT/'matching/scored_pairs.csv').open()))
accepted={tuple(sorted([byid[r['id1']],byid[r['id2']]])) for r in csv.DictReader((p.OUT/'correspondences.csv').open())}
matched=set(x for pair in accepted for x in pair)
print('MATCHED',collections.Counter(records[i]['source'] for i in matched))
def show(n):
 i,j=pairs[n];print('\n',sc[n]['score'],'accepted',tuple([i,j]) in accepted)
 for r in (records[i],records[j]):print(r['r']['id'],r['r']['name'],'::',r['r']['artist'],r['date'],r['country'],r['duration'],'TRACKS',len(r['trackkeys']),r['trackkeys'][:5])
 print('F',np.round(ff[n],3))
random.seed(837)
for label,choices,num in [('CORE LOW', [n for n,(i,j) in enumerate(pairs) if tuple([i,j]) in accepted and records[i]['source']!='lastfm' and records[j]['source']!='lastfm'],35),('LF LOW',[n for n,(i,j) in enumerate(pairs) if tuple([i,j]) in accepted and 'lastfm' in (records[i]['source'],records[j]['source'])],35)]:
 print('\n',label)
 for n in sorted(choices,key=lambda n:float(sc[n]['score']))[:num]: show(n)
print('\nUNMATCHED MB BEST')
best={}
for n,((i,j),s) in enumerate(zip(pairs,sc)):
 if records[i]['source']=='discogs' and records[j]['source']=='musicbrainz' and j not in matched:
  if j not in best or float(s['score'])>float(sc[best[j]]['score']):best[j]=n
for n in sorted(best.values(),key=lambda n:-float(sc[n]['score']))[:45]:show(n)
