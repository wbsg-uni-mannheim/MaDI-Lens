import json, numpy as np, random
from load import SOURCES, load
from normalize import normalize
keys=json.load(open('../cache/emb_keys.json')); E=np.load('../cache/emb_text-embedding-3-large.npy')
E/=np.linalg.norm(E,axis=1,keepdims=True)
recs={}
for s in SOURCES:
    for r in load(s): recs[f"{s}|{r['id']}"]=normalize(r)
S=E@E.T; np.fill_diagonal(S,-1)
random.seed(0)
for i in random.sample(range(len(keys)),25):
    a=recs[keys[i]]
    print('###',keys[i],a['product_type'],a['storage_gb'] or a['vram_gb'],a['model_number'],'|',a['title'][:100])
    for j in np.argsort(-S[i])[:5]:
        b=recs[keys[j]]
        print('   %.3f'%S[i,j],keys[j][:9],b['product_type'],b['storage_gb'] or b['vram_gb'],b['model_number'],'|',b['title'][:100])
