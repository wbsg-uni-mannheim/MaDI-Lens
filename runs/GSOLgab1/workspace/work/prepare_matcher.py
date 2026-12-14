import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pipeline import *
normalize()
records=load()
pairs=block(records)
x=np.asarray([features(records[a],records[b]) for a,b in pairs],dtype=np.float32)
np.save(ROOT/'work/candidate_features.npy',x)
print('Prepared',len(pairs),'pairs and',len(FEATURES),'features',flush=True)
