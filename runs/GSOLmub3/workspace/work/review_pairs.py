import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
import numpy as np
records=p.prepare(p.load_records())
accepted=set()
for row in p.read_csv(p.OUT/'correspondences.csv'):
    accepted.add((row['id1'],row['id2']))
mode=sys.argv[1] if len(sys.argv)>1 else 'uncertain'
selected=[]
for s,t in p.itertools.combinations(p.SOURCES,2):
    pairs=np.load(p.WORK/f'candidates_{s}_{t}.npz')['pairs']
    x=np.load(p.WORK/f'features_{s}_{t}.npy',mmap_mode='r')
    if mode=='uncertain':
        mask=((x[:,1]>.9)&(x[:,7]>.6)&(x[:,7]<.94)&(x[:,14]<0)) | ((x[:,14]>.75)&(x[:,7]>.6)&(x[:,1]>.6))
    elif mode=='issues':
        mask=(x[:,1]>.94)&(x[:,7]>.94)&((x[:,26]>0)|(x[:,28]==0))
    else:
        mask=(x[:,1]>.94)&(x[:,7]>.8)&(x[:,17]>.2)&(x[:,17]<.8)
    ii=np.flatnonzero(mask)
    rng=np.random.default_rng(42)
    rng.shuffle(ii)
    for k in ii:
        a,b=pairs[k]
        ra,rb=records[s][a],records[t][b]
        if mode=='uncertain' and (ra['id'],rb['id']) in accepted:continue
        selected.append((ra,rb,x[k]))
        if len(selected)>90:break
for a,b,x in selected[:90]:
    print(a['id'],b['id'],'features',np.round(x[[1,7,14,15,17,22,26,28]],2).tolist())
    for r in [a,b]:
        print(' | '.join(r[k] for k in ['name','artist','release-date','release-country','duration']),f"tracks({len(r['_tracks'])})",repr(r['_tracks_raw'][:3]))
