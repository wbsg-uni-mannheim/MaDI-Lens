import pickle, collections
from prep import prepare, STOP
from pairs import block, features
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
print('cands',len(cands))
F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
pickle.dump((cands,F),open('/tmp/pf.pkl','wb'))
c=collections.Counter((f['code'], f['cap']==1 or f['vram']==1 or f['chip']==1) for f in F)
print(c)
import numpy as np
for code in (2,1,0,-1):
    cs=[f['cos'] for f in F if f['code']==code and not (f['cap']==1 or f['vram']==1 or f['chip']==1 or f['type_conf'] or f['brand']==-1)]
    print(code, len(cs), np.percentile(cs,[5,25,50,75,95]).round(3))
