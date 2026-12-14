import json,csv,collections,random,sys
import numpy as np
from normalize import ROOT
from match import load,FEATURES
rows,_=load();pairs=np.load(ROOT/'work/pairs.npy');X=np.load(ROOT/'work/features.npy',mmap_mode='r');scores=np.load(ROOT/'work/scores.npy')
conds={
 'positive':(scores>.73),
 'near':(scores>.5)&(scores<.73),
 'title_artist':(X[:,0]>.8)&(X[:,4]>.8),
 'track_strong':(X[:,11]>.8),
}
name=sys.argv[1] if len(sys.argv)>1 else 'positive'
ix=np.flatnonzero(conds[name]);print(name,'total',len(ix))
for q in random.Random(27).sample(list(ix),min(45,len(ix))):
 i,j=pairs[q];print('\nPAIR',int(q),'SCORE',round(float(scores[q]),3))
 for r in [rows[i],rows[j]]:
  print({k:r[k] for k in ['id','name','artist','release-date','release-country','duration']},'tracks',len(r['tracklist']),r['tracklist'][:3])
 print({k:round(float(X[q,k2]),3) for k2,k in enumerate(FEATURES) if k2 in [0,1,4,8,11,12,15,19,21,23]})
