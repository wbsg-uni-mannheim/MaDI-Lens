import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
import numpy as np
records=p.load_records()
folder=p.WORK/'label_inputs'
folder.mkdir(exist_ok=True)
for source,rows in records.items():
    p.write_csv(folder/(source+'.csv'),['record_id']+p.ATTRS,rows)
for s,t in p.itertools.combinations(p.SOURCES,2):
    pairs=np.load(p.WORK/f'candidates_{s}_{t}.npz')['pairs']
    x=np.load(p.WORK/f'features_{s}_{t}.npy',mmap_mode='r')
    mask=(x[:,1]>.82)&((x[:,7]>.78)|(x[:,39]>.75))&((x[:,14]>.3)|(x[:,15]>.86)|(x[:,14]<0))
    mask &= (x[:,47]!=0)&(x[:,26]<=1)
    # Smaller supported-query table on the left; the other source remains full.
    left=t
    eligible=np.unique(pairs[mask,1])
    rng=np.random.default_rng(2026)
    selected=np.sort(rng.choice(eligible,min(1000,len(eligible)),replace=False))
    name=f'{s}_{t}_supported'
    p.write_csv(folder/(name+'.csv'),['record_id']+p.ATTRS,[records[left][i] for i in selected])
    np.save(p.WORK/'emb'/(name+'.npy'),np.load(p.WORK/'emb'/(left+'.npy'))[selected])
    print(name,'left',left,'right',s,'selected',len(selected),'eligible',len(eligible),flush=True)
