import os, pandas as pd
from common import SOURCES, CACHE
from features import pair_features, track_keys
N = {}
for s in SOURCES:
    d = pd.read_pickle(os.path.join(CACHE, f"norm_{s}.pkl"))
    d["_tk"] = d["tracks"].map(track_keys)
    N[s] = d.set_index("record_id").to_dict("index")
rec = {k: v for s in SOURCES for k, v in N[s].items()}
c = pd.read_pickle(os.path.join(CACHE, "cands.pkl"))
F = pd.DataFrame([pair_features(rec[a], rec[b]) for a, b in zip(c.id1, c.id2)])
F = pd.concat([c.reset_index(drop=True), F], axis=1)
F.to_pickle(os.path.join(CACHE, "feats.pkl"))
print(F.describe().T)
