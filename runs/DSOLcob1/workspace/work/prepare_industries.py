import csv,json,os
from pathlib import Path
from collections import Counter,defaultdict
import numpy as np
from openai import OpenAI
ROOT=Path(__file__).resolve().parent.parent
raw=Counter()
for source,col in [('dbpedia','sector'),('forbes','business_segment')]:
    raw.update(r[col] for r in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()) if r[col])
tax=list(csv.DictReader((ROOT/'task/input/schemamatching/GICS_Industry_Taxonomy.csv').open()))
texts=['Company industry: '+s for s in sorted(raw)]
labels=[]
for r in tax:
    labels.append('Company industry: '+r['Sub-Industry Name']+'. Industry: '+r['Industry Name']+'. Sector: '+r['Sector Name'])
cache=ROOT/'work/industry_embeddings.npz'
if not cache.exists():
    c=OpenAI();alltext=texts+labels;emb=[]
    for start in range(0,len(alltext),100):
        res=c.embeddings.create(model='text-embedding-3-small',input=alltext[start:start+100])
        emb.extend(d.embedding for d in sorted(res.data,key=lambda d:d.index))
    np.savez_compressed(cache,emb=np.array(emb,dtype=np.float32))
a=np.load(cache)['emb'];a/=np.linalg.norm(a,axis=1,keepdims=True)
sim=a[:len(texts)]@a[len(texts):].T
out=[]
for s,ss in zip(sorted(raw),sim):
    best={}
    for j in np.argsort(-ss):
        ind=tax[j]['Industry Name']
        if ind not in best:best[ind]=float(ss[j])
    ranks=list(best.items())
    out.append({'raw':s,'count':raw[s],'industry':ranks[0][0],'similarity':round(ranks[0][1],4),'alternatives':json.dumps(ranks[:5])})
out.sort(key=lambda r:(-r['count'],r['raw']))
p=ROOT/'work/industry_map.csv'
with p.open('w') as f:
    w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
print('Mapped',len(out),'source industry labels')
